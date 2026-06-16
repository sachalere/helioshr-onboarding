# Implementation Spec — HeliosHR AI Onboarding Automation

> Deliverable 3 (Option B). This repo is also a working prototype (Option A); this spec
> maps the design to the code and shows the API/auth/MCP shapes for going live.

## Core workflow, step by step

1. **Trigger.** Workday posts a new-hire event to
   `POST /webhooks/workday/new-hire`. The body is HMAC-SHA256 verified against
   `WORKDAY_WEBHOOK_SECRET` → [`trigger/webhook.py`](../src/onboarding/trigger/webhook.py).
2. **Ingest.** Payload validated into a typed `WorkdayEvent`/`Worker`
   ([`models.py`](../src/onboarding/models.py)). Correlation id = `wf-<event_id>` (idempotency).
3. **Plan (agent).** `OnboardingAgent.build_plan()`
   ([`agent.py`](../src/onboarding/agent.py)) resolves role templates to ground-truth access,
   asks Claude to confirm/adjust the mapping + generate content, returns a structured
   `ProvisioningPlan`. Deterministic fallback if no API key.
4. **Screen (governance).** `Governance.screen_plan()`
   ([`governance.py`](../src/onboarding/governance.py)) hard-blocks forbidden actions, sets
   approval flags, flags low-confidence runs.
5. **Provision.** `OnboardingWorkflow._provision()`
   ([`workflow.py`](../src/onboarding/workflow.py)) authorizes then executes each step via the
   connector registry, with retry/backoff; persists state and writes audit after each step.
6. **Exceptions / approvals.** Failures → agent decides retry/escalate/skip; gated steps →
   FreshService ticket + wait for `POST /onboarding/{id}/approve`.
7. **Explain.** Emits a technical trace + a plain-language summary for People Ops.

## Pseudocode (the heart of it)

```python
def run(event):
    cid = f"wf-{event.event_id}"
    if idempotency and state.exists(cid):
        st = state.load(cid)
        return st if st.is_terminal else provision(st)   # replay / resume

    st = WorkflowState(correlation_id=cid, event=event)
    plan = agent.build_plan(event.worker)                 # LLM: decide + generate
    plan = governance.screen_plan(plan)                   # block/forbid, gate, flag
    st.plan = plan; state.save(st)
    return provision(st)

def provision(st):
    for step in st.plan.steps:
        if step.done: continue
        decision = governance.authorize_step(step)
        if decision.needs_approval: open_ticket(step); continue
        execute_with_retry(step)                          # agent handles exceptions
        state.save(st); audit.record(...)
    st.status = completed if all_ok else completed_with_exceptions
    finalize_explainability(st)
```

## API endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/webhooks/workday/new-hire` | HMAC-SHA256 | trigger onboarding |
| GET | `/onboarding/{cid}` | Bearer (admin) | status + trace |
| POST | `/onboarding/{cid}/approve?step_id=&approver=` | Bearer (admin) | approve gated step |
| GET | `/healthz` | none | liveness |

### Target system calls (live mode)

- **Okta** — `POST /api/v1/users?activate=false`, then `PUT /api/v1/groups/{gid}/users/{uid}`. Auth: `SSWS <token>`. Scopes: `okta.users.manage`, `okta.groups.manage`.
- **Slack** — SCIM/admin invite, `conversations.invite`, `chat.postMessage`. Auth: `Bearer <bot token>`.
- **Google Workspace** — Admin SDK Directory `users.insert`. Auth: domain-wide-delegated service account impersonating an admin. Scope: `admin.directory.user`.
- **Jira** — `POST /rest/api/3/user`. Auth: Basic `email:api_token`.
- **FreshService** — `POST /api/v2/tickets`. Auth: API key (Basic).

## Authentication & secrets approach

- Inbound webhook: **HMAC** shared secret (replay-resistant with timestamp + signature).
- Admin API + MCP HTTP: **bearer token** (rotate via secrets manager).
- Outbound: **least-privilege scoped tokens per connector**, resolved by env-var name at
  runtime; in production sourced from AWS Secrets Manager / Vault (`security.secrets_provider`).
- The LLM never receives secrets and never executes — it only proposes.

## MCP server definition (shape)

Server name `helios-onboarding`. Tools (registered only if listed in
`config.mcp.exposed_tools`; all route through the same governance) —
see [`mcp/server.py`](../src/onboarding/mcp/server.py):

```jsonc
{
  "name": "helios-onboarding",
  "tools": [
    {"name": "get_role_template",     "input": {"department": "string"}},
    {"name": "plan_provisioning",     "input": {"worker": "object"}},      // dry plan, no execute
    {"name": "provision_user",        "input": {"event": "object"}},        // governed; cannot self-approve
    {"name": "get_onboarding_status", "input": {"correlation_id": "string"}},
    {"name": "list_audit_events",     "input": {"correlation_id": "string"}}
  ],
  "auth": "bearer (HTTP) | process isolation (stdio)",
  "blocked_tools": ["deprovision_user", "rotate_secrets"]
}
```

Launch (stdio, e.g. for Claude Desktop):
```json
{ "mcpServers": { "helios-onboarding": {
  "command": "python", "args": ["-m", "onboarding.mcp.server"],
  "env": { "PYTHONPATH": "src", "ANTHROPIC_API_KEY": "..." } } } }
```

## Run it

```bash
docker compose up --build
curl -X POST localhost:8080/webhooks/workday/new-hire -d @examples/workday_event.json
# or, no container:
PYTHONPATH=src python -m onboarding.cli run examples/workday_event.json
```
