# HeliosHR — AI-Powered Employee Onboarding Automation

Automates new-hire provisioning across Okta, Slack, Google Workspace, Jira, and
FreshService. A new-hire record going active in Workday triggers the workflow;
**Claude acts as the orchestration agent** — deciding role-based access, generating
onboarding content, and handling exceptions — while a **governance layer** enforces
least-privilege, approvals, and a full audit trail. The same capabilities are
exposed through an **MCP server** for secure use by other AI tooling.

> Take-home submission for the **AI Automation & Integration Engineer** role.
> Built to run fully in `dry_run` mode (no live credentials required).

## Why this design

| Requirement | How it's met |
|---|---|
| Auto-trigger on Workday new hire | FastAPI webhook (`/webhooks/workday/new-hire`) + simulated event |
| Provision ≥3 systems | Pluggable connectors: Okta, Slack, Google Workspace, Jira, FreshService |
| LLM as active agent | Claude builds the provisioning *plan*, generates content, resolves exceptions |
| MCP server | Exposes governed provisioning tools to external AI clients |
| Error handling / governance / audit | Retries + idempotency, approval gates + least-privilege, append-only audit log |
| Dual explainability | Every run emits a technical trace **and** a plain-language People-Ops summary |
| Future-proof / not tightly coupled | Connector registry — new systems (e.g. WhatsApp) are drop-in adapters |

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full diagram and data flow.

```
Workday ─▶ Trigger (FastAPI) ─▶ Workflow Engine ─▶ Claude Agent (plan/content/exceptions)
                                       │                     │
                                       ▼                     ▼
                              Governance + Audit ◀── Connector Registry ──▶ Okta / Slack / GWS / Jira / FreshService
                                       ▲
                              MCP Server (external AI tooling)
```

## Quick start (dry run)

```bash
cp .env.example .env          # fill in keys later; dry_run works without live creds
docker compose up --build     # starts API + MCP server
# simulate a Workday new-hire event:
curl -X POST localhost:8080/webhooks/workday/new-hire \
     -H "Content-Type: application/json" \
     -d @examples/workday_event.json
```

## Repo layout

```
config/        YAML configuration (everything is tunable here)
src/onboarding/  application code (core, connectors, agent, mcp, trigger)
docs/          deliverables: architecture, writeup, spec, exec summary, AI usage
examples/      sample Workday events
.claude/       skills, agents, instructions for future maintenance
PROGRESS.md    resumable build-state tracker
```

## Status

Build is phased and resumable — see [PROGRESS.md](PROGRESS.md).
