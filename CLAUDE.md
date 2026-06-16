# CLAUDE.md — project guide for AI assistants

HeliosHR AI onboarding automation. Read `PROGRESS.md` for build state and
`docs/architecture.md` for the design.

## What this is
Config-driven, containerized service that provisions new hires across Okta, Slack,
Google Workspace, Jira, FreshService when a Workday event fires. Claude is the
orchestration **agent** (plans access, writes content, handles exceptions); a governance
layer enforces guardrails/approvals/audit; an MCP server exposes governed tools.

## Architecture (one screen)
- `src/onboarding/config.py` — YAML loader, secrets resolved by env-var name.
- `src/onboarding/models.py` — connector-agnostic domain models.
- `src/onboarding/connectors/` — pluggable adapters; `base.py` contract, `registry.py`
  plug-in mechanism. **New systems go here** (see the add-connector skill).
- `src/onboarding/agent.py` — Claude orchestrator (+ deterministic offline fallback).
- `src/onboarding/governance.py` — guardrails, approval gates, PII redaction.
- `src/onboarding/workflow.py` — idempotent/resumable engine (retries, escalation, HITL).
- `src/onboarding/mcp/server.py` — MCP tools (route through the same governance).
- `src/onboarding/trigger/webhook.py` — FastAPI Workday webhook + admin/approval API +
  operator dashboard (`/` serves `src/onboarding/ui/index.html`; `/ui/api/*` data routes).
- `config/*.yaml` — all tunables; `config/role_templates.yaml` is access policy (human-owned).

## Conventions (do not break)
- **Everything configurable** lives in YAML; never hardcode tunables or secrets.
- **Connectors target a capability type** (messaging, identity, …) so vendors are swappable.
- **The agent only proposes**; governance screens; connectors execute. The agent never
  holds credentials and cannot bypass approval gates (this includes the MCP path).
- **dry_run defaults true** — keep the whole flow runnable without live creds.
- Keep the engine **idempotent and resumable**; persist state after each step.
- Commit per logical change; update `PROGRESS.md`.

## Run / test
```bash
docker compose up --build
PYTHONPATH=src python -m onboarding.cli run examples/workday_event.json
DRY_RUN=true python -m pytest -q
```

## Claude Code assets (use these)
- **Skills** (`.claude/skills/`):
  - `add-connector` — add a new target system (adapter + YAML, no core change)
  - `run-onboarding` — run/demo the workflow, inspect status/audit, approve gated steps
  - `update-role-template` — safely change access policy (governance-aware)
  - `regenerate-diagrams` — edit + re-render the architecture diagrams
- **Agent** (`.claude/agents/`): `onboarding-maintainer` — for any change to this codebase
- **Commands** (`.claude/commands/`): `/demo [event.json]`, `/test`
- **Settings** (`.claude/settings.json`): sets `PYTHONPATH=src`, `DRY_RUN=true` for all runs

When extending the project, prefer the matching skill/agent over ad-hoc steps.
