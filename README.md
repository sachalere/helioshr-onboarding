# HeliosHR — AI-Powered Employee Onboarding Automation

When a new hire goes active in **Workday**, this service automatically provisions their
accounts across **Okta, Google Workspace, Slack, Jira, and FreshService** — turning a
manual, error-prone 3–5 day process into minutes. **Claude acts as the orchestration
agent** (deciding role-based access, generating onboarding content, and handling
exceptions), a **governance layer** enforces least-privilege, approvals, and a full audit
trail, and the same capabilities are exposed to other AI tooling through an **MCP server**.

> Take-home submission for the **AI Automation & Integration Engineer** role.
> Runs fully in `dry_run` mode — **no live credentials required**.

---

## Table of contents

- [Why this design](#why-this-design)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Repository layout](#repository-layout)
- [Configuration](#configuration)
- [How it works (request lifecycle)](#how-it-works-request-lifecycle)
- [HTTP API](#http-api)
- [MCP server](#mcp-server)
- [Security, governance & auditability](#security-governance--auditability)
- [Reliability & error handling](#reliability--error-handling)
- [Extending it (add a system)](#extending-it-add-a-system)
- [Testing](#testing)
- [Going to production](#going-to-production)
- [Deliverables](#deliverables)
- [Assumptions & limitations](#assumptions--limitations)

---

## Why this design

| Requirement (from the brief) | How it's met |
|---|---|
| Auto-trigger on Workday new hire | FastAPI webhook `POST /webhooks/workday/new-hire` (HMAC-verified) + simulated event |
| Provision **≥3** systems | 5 pluggable connectors: Okta, Google Workspace, Slack, Jira, FreshService |
| **LLM as an active agent**, not a chatbot | Claude builds the provisioning *plan*, writes content, and decides retry/escalate/skip on failures |
| **MCP server** exposing the workflow securely | Governed tool surface for external AI clients — routes through the same guardrails |
| Error handling, governance, auditability | Retries + idempotency, approval gates + least-privilege, append-only audit log |
| Dual explainability | Every run emits a **technical trace** and a **plain-language** People-Ops summary |
| Future-proof / not tightly coupled | Connector registry — new systems (e.g. WhatsApp) are drop-in adapters, config only |
| Config-driven & containerized | Everything tunable in `config/*.yaml`; Docker + compose, horizontally scalable |

---

## Architecture

![System overview](docs/diagrams/01-system-overview.png)

Claude is the **orchestrator inside the workflow**, not a user-facing chatbot: it receives
the (PII-redacted) new-hire record + role templates, returns a *structured plan*, and only
proposes — governance screens every plan and connectors do the actual work. The agent never
holds credentials. Full diagrams (provisioning decision flow, pluggability) and the
integration/data-flow table are in **[docs/architecture.md](docs/architecture.md)**.

---

## Quick start

### Simplest — one command (auto-builds if needed)

```bash
./run.sh            # Linux / macOS / WSL / Git-Bash
```
```powershell
.\run.ps1           # Windows PowerShell
```
The script creates `.env` if missing, **builds the image only if it doesn't exist**, starts
the stack, and waits for the container to be healthy. Subcommands:
`up` (default) · `rebuild` · `down` · `logs` · `status` · `demo`.

### Option A — Docker (manual)

```bash
cp .env.example .env            # dry_run works without real creds
docker compose up --build       # starts the API on :8080

# simulate a Workday new-hire event:
curl -X POST localhost:8080/webhooks/workday/new-hire \
     -H "Content-Type: application/json" \
     -d @examples/workday_event.json
```

### Option B — Local Python

```bash
pip install -r requirements.txt
# run the full workflow from the CLI (no server needed):
PYTHONPATH=src python -m onboarding.cli run examples/workday_event.json
# or start the API:
PYTHONPATH=src uvicorn onboarding.trigger.webhook:app --port 8080
```

Expected output (dry-run): a 7-step plan provisioned across 5 systems, plus a plain-language
summary. Switch to live mode with `DRY_RUN=false` and real tokens in `.env`.

### Operator dashboard (UI)

Open **http://localhost:8080/** for a lightweight People-Ops console — list of onboarding
runs, the plain-language summary + agent confidence, the step-by-step status, the
agent-generated welcome message, the technical trace, and one-click **Approve** for steps
awaiting human sign-off. Use the *Simulate a new hire* buttons to trigger runs (incl.
sensitive roles that get gated).

> Note: a UI wasn't required by the brief — this is a value-add that makes the
> human-in-the-loop approvals and dual-explainability tangible for a non-technical owner.
> In production it would sit behind Okta SSO; the `/ui/api/*` routes are open for the local demo.

![Operator dashboard](docs/diagrams/ui-dashboard.png)

---

## Repository layout

```
config/
  config.yaml             # master config — every tunable lives here
  role_templates.yaml     # role-based access policy (human-owned, not generated)
src/onboarding/
  config.py               # YAML loader + env interpolation; secrets by env-var name
  models.py               # connector-agnostic domain models (Worker, Plan, WorkflowState)
  state.py                # resumable workflow state (pluggable backend)
  audit.py                # append-only audit trail (pluggable sink)
  governance.py           # guardrails, approval gates, PII redaction
  agent.py                # Claude orchestrator (+ deterministic offline fallback)
  workflow.py             # idempotent/resumable engine (retries, escalation, HITL)
  factory.py              # composition root — wires everything from config
  connectors/             # pluggable adapters
    base.py registry.py okta.py slack.py google_workspace.py jira.py freshservice.py
  trigger/webhook.py      # FastAPI Workday webhook + status/approve + UI endpoints
  ui/index.html           # operator dashboard (served at /)
  mcp/server.py           # MCP server exposing governed tools
  cli.py                  # run/status from the terminal
docs/                     # the 5 deliverables (architecture, writeup, spec, exec, AI usage)
tests/                    # 76 tests across 10 modules
examples/workday_event.json
Dockerfile  docker-compose.yml  pyproject.toml
PROGRESS.md               # resumable build-state tracker
```

---

## Configuration

Everything is driven by **`config/config.yaml`**. Secrets are **never** stored there — the
config holds the *name* of the environment variable (e.g. `api_token_env: OKTA_API_TOKEN`)
and the value is resolved at runtime. Values support `${VAR:-default}` interpolation.

Key sections:

| Section | Controls |
|---|---|
| `app.dry_run` | Simulate connectors (default `true`) vs. live API calls |
| `trigger.workday` | Webhook path, HMAC secret name, signature header, poll fallback |
| `llm` | Model, temperature, timeout, **guardrails** (forbidden actions, approval categories, confidence threshold, PII redaction) |
| `workflow` | Idempotency, retries (attempts/backoff/jitter), failure policy, dual explainability |
| `state` / `audit` | Backend + path (file now; redis/postgres/s3 later) |
| `security` | Least-privilege toggle, secrets provider, admin token name |
| `mcp` | Transport, auth, **exposed_tools** whitelist, **blocked_tools** |
| `connectors` | Which systems are enabled + per-connector scopes (least privilege) |

**`config/role_templates.yaml`** is the access policy (RBAC source of truth): defaults +
per-department groups/channels/projects, with title-level rules and `sensitivity` /
`requires_approval` flags. The agent maps a hire to this — it never invents access.

---

## How it works (request lifecycle)

1. **Trigger** — Workday posts a new-hire event; the webhook verifies its HMAC signature.
2. **Plan (agent)** — Claude maps the record to role-based access (ground truth =
   `role_templates.yaml`), resolves seniority/unknown-department, self-reports confidence,
   and writes the welcome DM, manager summary, and IT-ticket text.
3. **Screen (governance)** — forbidden actions are blocked; sensitive grants are flagged for
   approval; low-confidence runs are escalated.
4. **Provision** — each step is authorized, then executed via its connector, with retry +
   backoff. State is persisted and audited after **every** step (so runs are resumable).
5. **Exceptions / approvals** — failures → the agent decides retry/escalate/skip; sensitive
   steps → a FreshService approval ticket and the run pauses until a human approves.
6. **Explain** — the run emits a technical trace and a plain-language summary.

See the decision-flow diagram in [docs/architecture.md](docs/architecture.md#2-provisioning-run--decision-flow).

---

## HTTP API

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `POST` | `/webhooks/workday/new-hire` | HMAC-SHA256 | trigger onboarding |
| `GET`  | `/onboarding/{correlation_id}` | Bearer (admin) | status + technical trace |
| `POST` | `/onboarding/{correlation_id}/approve?step_id=&approver=` | Bearer (admin) | approve a gated step |
| `GET`  | `/healthz` | none | liveness |
| `GET`  | `/` | none (demo) | operator dashboard (UI) |
| `GET`/`POST` | `/ui/api/*` | none (demo) | dashboard data: runs, detail, simulate, approve |

---

## MCP server

Exposes a small, **governed** tool surface so other AI clients can drive onboarding without
ever touching raw system credentials. Tools route through the *same* workflow + governance,
so they cannot bypass guardrails, approval gates, or the audit log.

Tools: `get_role_template`, `plan_provisioning` (dry plan, no execute), `provision_user`,
`get_onboarding_status`, `list_audit_events`. Only tools in `mcp.exposed_tools` are
registered; `mcp.blocked_tools` (e.g. `deprovision_user`) never are.

Launch over stdio (e.g. for Claude Desktop):
```json
{ "mcpServers": { "helios-onboarding": {
  "command": "python", "args": ["-m", "onboarding.mcp.server"],
  "env": { "PYTHONPATH": "src", "ANTHROPIC_API_KEY": "..." } } } }
```

---

## Security, governance & auditability

- **Least privilege** — each connector uses a narrowly-scoped token (`required_scopes` in
  config); the agent has no credentials and cannot act directly.
- **Approval gates** — sensitive access (admin, finance, Salesforce/Okta admin) requires an
  explicit human approval; an AI client on the MCP path **cannot self-approve**.
- **LLM guardrails** — forbidden-action blocklist, max-decisions cap, confidence-based
  escalation, and PII redaction before any record reaches the model.
- **Audit trail** — every action (system / agent / human) is written append-only with
  actor, action, target, before/after, rationale, timestamp, and correlation id.

---

## Reliability & error handling

- **Idempotent** — correlation id = `wf-<event_id>`; replays are no-ops, interrupted runs
  resume from the first unfinished step (connectors are idempotent too).
- **Retries** — per-step exponential backoff + jitter; errors carry a `retryable` flag so
  4xx-style failures aren't retried pointlessly.
- **Agent-driven remediation** — on failure the agent chooses retry / escalate / skip.
- **Human-in-the-loop fallback** — anything that can't complete automatically opens a
  FreshService ticket; the run ends `completed_with_exceptions` rather than failing silently.

---

## Extending it (add a system)

Adding e.g. WhatsApp is **config + one file**, no core changes:

1. Create `src/onboarding/connectors/whatsapp.py` — subclass `BaseConnector`, set
   `NAME`/`CAPABILITY` (reuse `messaging`)/`SUPPORTED_ACTIONS`, implement the actions,
   decorate with `@register_connector`.
2. Add it to the side-effect import in `connectors/__init__.py`.
3. Add a `whatsapp:` block + enable it in `config/config.yaml`.

See the step-by-step guide in [`.claude/skills/add-connector`](.claude/skills/add-connector/SKILL.md).

---

## Testing

**80 tests** across 10 modules, all run in `dry_run` with the LLM disabled — deterministic,
no network.

```bash
DRY_RUN=true python -m pytest -q
```

| Module | Count | Covers |
|---|---|---|
| `test_config.py` | 7 | YAML load, env interpolation, secret resolution, dry-run coercion |
| `test_models.py` | 3 | derived properties, terminal-state logic |
| `test_state.py` | 6 | save/load roundtrip, resume listing, factory |
| `test_connectors.py` | 10 | registry, capability lookup, adapters, idempotency, contract errors |
| `test_governance.py` | 14 | PII redaction, forbidden blocks, volume cap, approval gating (+ regressions) |
| `test_audit.py` | 4 | write/query, filtering, before/after, factory |
| `test_agent.py` | 11 | template resolution, plan/content generation, fallback, exception logic, LLM dispatch |
| `test_workflow.py` | 10 | happy path, idempotency, resume, approval+resume, forbidden block, retry, escalation, audit |
| `test_mcp.py` | 3 | server builds, exposed-vs-blocked tool gating |
| `test_webhook.py` | 12 | health, ingest, validation, **HMAC accept/reject**, status, approval |

---

## Going to production

The prototype processes synchronously and persists to local files. The design is built to
scale without logic changes (the engine is idempotent and stateless once state is
externalized):

- `state.backend: redis`, `audit.backend: postgres`/`s3`
- a queue (SQS) in front of the webhook + a worker pool (`docker compose up --scale api=N`)
- secrets via AWS Secrets Manager / Vault (`security.secrets_provider`)
- real connector implementations (call paths are already sketched in each adapter)

---

## Deliverables

| # | Deliverable | Location |
|---|---|---|
| 1 | Architecture diagram | [docs/architecture.md](docs/architecture.md) + [docs/diagrams/](docs/diagrams/) |
| 2 | Technical writeup | [docs/technical-writeup.md](docs/technical-writeup.md) |
| 3 | Prototype + implementation spec | this repo + [docs/implementation-spec.md](docs/implementation-spec.md) |
| 4 | Executive summary | [docs/executive-summary.md](docs/executive-summary.md) |
| 5 | AI Usage Statement | [docs/ai-usage-statement.md](docs/ai-usage-statement.md) |

---

## Assumptions & limitations

- **Workday webhook.** Workday can emit a webhook (or be polled — `poll` mode is stubbed in
  config). If only batch export is available, the trigger swaps to polling with no engine
  changes.
- **n8n not used.** The brief notes HeliosHR uses n8n as its primary automation platform. I
  chose a dedicated Python service instead: it gives tighter control over the governance and
  LLM orchestration layer, ships as a single container, and is trivially callable *from* an
  n8n HTTP node if the team wants to keep n8n as the outer orchestrator. If n8n is a hard
  requirement, the agent + connectors can be ported as custom n8n nodes.
- **Okta as identity source of truth.** Downstream SSO apps (Salesforce, etc.) are governed
  via Okta groups rather than per-app provisioning, so individual Salesforce/Confluence
  connectors are out of scope for the initial provisioning pass.
- **Confluence and Salesforce not provisioned.** Both are in the HeliosHR stack; access is
  expected to flow through Okta SSO groups rather than direct provisioning. Adding dedicated
  connectors is a drop-in (see *Extending it* above).
- **Role templates are human-owned.** If access policy lived in an IGA tool (e.g. SailPoint)
  the agent would read from it instead of YAML — same interface.
- **One hire per event.** Bulk hires fan out into N idempotent runs (one `event_id` each).
- **Dry-run by default.** Connector responses are simulated; live API paths are sketched in
  each adapter but untested without sandbox credentials. Full assumptions in
  [docs/technical-writeup.md](docs/technical-writeup.md#assumptions-and-how-they-might-change-the-design).
