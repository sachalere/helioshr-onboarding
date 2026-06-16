---
name: run-onboarding
description: Run or demo the onboarding workflow end-to-end (dry-run) — trigger a simulated Workday new-hire, inspect status/audit, and approve gated steps. Use when asked to run, demo, test manually, or simulate onboarding a new hire.
---

# Run / demo onboarding

Everything runs in `dry_run` (no live credentials). Three ways to drive it.

## 1. CLI (fastest, no server)
```bash
PYTHONPATH=src python -m onboarding.cli run examples/workday_event.json
PYTHONPATH=src python -m onboarding.cli status wf-evt_01H8X9ZK2M
```
Prints the technical trace and the plain-language People-Ops summary.

## 2. HTTP API
```bash
PYTHONPATH=src uvicorn onboarding.trigger.webhook:app --port 8080   # or: docker compose up --build
curl -s localhost:8080/healthz
curl -s -X POST localhost:8080/webhooks/workday/new-hire -d @examples/workday_event.json
curl -s localhost:8080/onboarding/wf-evt_01H8X9ZK2M          # status + trace
```

## 3. Demonstrate the governance / approval path
Use a sensitive role so a step is gated (e.g. `job_title: "Engineering Manager"` or
`department: "Finance"`). The run ends `completed_with_exceptions` with a FreshService
approval ticket. Approve and resume:
```bash
curl -s -X POST "localhost:8080/onboarding/<cid>/approve?step_id=okta-groups&approver=vp@helioshr.com"
```
(CLI/programmatic equivalent: `workflow.approve_step(cid, step_id, approver)`.)

## Things to show
- Idempotency: re-POST the same event → no-op replay.
- Unknown department (e.g. "Astrology") → minimal access + `needs_human_review`.
- Audit trail: every action with actor/rationale (`data/audit/*.jsonl` or the
  `list_audit_events` MCP tool / status endpoint).

## Notes
- To use the real Claude agent instead of the deterministic fallback, set `ANTHROPIC_API_KEY`.
- State + audit are written under `data/` (gitignored).
