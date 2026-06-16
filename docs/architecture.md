# Architecture — HeliosHR AI Onboarding Automation

> Deliverable 1. Diagrams are authored in HTML/SVG and rendered to **PNG** (editable
> source in [`diagrams/src/`](diagrams/src/)), so they're crisp and visible in any viewer.

## 1. System overview

![System overview](diagrams/01-system-overview.png)

**Where the LLM sits:** Claude is the **orchestrator inside the workflow**, not a
user-facing chatbot. It receives the (PII-redacted) new-hire record + role templates,
produces a *structured provisioning plan*, writes onboarding content, and decides
remediation when steps fail. It only proposes — the Governance layer screens every plan
and the Connector Registry executes. Claude never holds credentials.

**Where the MCP server lives:** alongside the service, exposing a small set of governed
tools (`plan_provisioning`, `provision_user`, `get_onboarding_status`,
`list_audit_events`, `get_role_template`). External AI clients drive onboarding through
this typed, audited surface instead of raw system credentials. MCP calls flow through the
*same* workflow + governance, so they cannot bypass guardrails or approvals.

## 2. Provisioning run — decision flow (happy path + exceptions)

![Provisioning sequence](diagrams/02-provisioning-sequence.png)

## 3. Pluggability (future-proofing)

![Pluggability](diagrams/03-pluggability.png)

Every connector implements one `BaseConnector` interface and registers itself with
`@register_connector`. Adding a system = one adapter class + one YAML entry. Role
templates target a **capability type** (e.g. `messaging`), so swapping Slack for WhatsApp
is configuration, not code.

## 4. Key integration points & data flow

| Edge | Direction | Protocol / Auth | Payload |
|------|-----------|-----------------|---------|
| Workday → Trigger | inbound | HTTPS webhook, HMAC-SHA256 | new-hire event JSON |
| Engine → Claude | outbound | Anthropic API, key by env | redacted record + templates → JSON plan |
| Engine → Targets | outbound | per-vendor REST, scoped tokens | create user / add groups / send DM |
| Engine ↔ State/Audit | internal | file now → redis/postgres | workflow state, audit entries |
| AI client ↔ MCP | bidirectional | MCP stdio/HTTP, bearer | tool calls |
| Engine → FreshService | outbound | REST | approval / failure tickets (HITL) |
