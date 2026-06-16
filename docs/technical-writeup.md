# Technical Writeup — HeliosHR AI Onboarding Automation

> Deliverable 2. Companion to the working prototype in this repo.

## Problem

New-hire provisioning at HeliosHR is manual: IT gets a Slack ping from HR and hand-creates
accounts across Okta, Google Workspace, Slack, Jira, and FreshService. It takes 3–5 days
and is error-prone, so people start without the tools they need. The goal is an automated,
governed, AI-orchestrated workflow triggered by Workday.

## Design decisions (and why)

**1. The LLM is an orchestrator, not a chatbot.**
Claude sits *inside* the workflow. It does the judgment-heavy work that's brittle in
hard-coded rules — mapping a messy job title to the right access tier, detecting seniority,
spotting an unknown department, generating warm role-specific onboarding content, and
deciding remediation when a step fails. It emits a **structured plan** that a deterministic
engine executes. This keeps AI where it adds value (judgment, language) and keeps execution
predictable and testable. Role templates (`config/role_templates.yaml`) are the ground
truth; the agent is instructed never to invent access, only to map to what exists.

**2. Connectors are pluggable; the core is closed for modification.**
Every target system implements one `BaseConnector` interface and self-registers. The engine
and MCP server only ever talk to that interface — never a vendor SDK. Role templates target
a *capability type* (`messaging`, `identity`, …) rather than a vendor, so adding WhatsApp
later is a new adapter class + a YAML entry, with zero changes to the engine. This directly
answers the "don't be tightly coupled / think about the future" requirement.

**3. Everything is config-driven.**
`config/config.yaml` holds every tunable — model, guardrails, retry policy, which
connectors are enabled, which MCP tools are exposed, audit retention. Secrets are never in
config; config stores the *name* of the env var (`api_token_env`) and the value is resolved
at call time. This makes the same image behave differently per environment and keeps
credentials out of the repo.

**4. Dry-run by default.** Per the assignment (no live creds), connectors simulate
deterministic results when `dry_run: true`, so the entire workflow is runnable end-to-end
without any system access. Flipping `DRY_RUN=false` and supplying tokens activates the real
API paths (sketched in each adapter).

**5. Synchronous prototype, async-ready design.** The webhook processes synchronously for a
clean demo, but the engine is idempotent and state is externalizable — so production can put
a queue in front and scale workers horizontally without logic changes.

## Failures, retries, and edge cases

- **Idempotency.** The correlation id is derived from the Workday `event_id`
  (`wf-<event_id>`). Replaying the same event is a no-op if already completed; an interrupted
  run resumes from the first not-yet-finished step. Connectors are themselves idempotent
  (deterministic external ids / existence checks), so re-executing a step is safe.
- **Retries.** Per-step exponential backoff with jitter (configurable
  `max_attempts`/`backoff`). Connector errors carry a `retryable` flag so non-retryable
  failures (e.g. 400s) aren't pointlessly retried.
- **Agent-driven remediation.** On failure the agent decides `retry` / `escalate` / `skip`
  with a rationale; conservative fallback rules apply if the LLM is unavailable.
- **Human-in-the-loop fallback.** Anything that can't complete automatically — or that
  requires approval — opens a FreshService ticket, so nothing is silently dropped.
- **Edge cases handled:** unknown/unmatched department → minimal access + flagged for human
  review; low agent confidence (< threshold) → escalate; sensitive access (admin, finance,
  Salesforce/Okta admin) → approval gate; forbidden actions (delete user, modify billing) →
  hard-blocked before execution; partial success → run ends `completed_with_exceptions` with
  tickets for the gaps.

## Access governance & auditability

- **Least privilege.** Each connector documents and uses narrowly scoped tokens
  (`required_scopes` in config). The agent has *no* credentials and cannot act directly.
- **Approval gates.** Role templates mark sensitive grants `requires_approval`; the
  governance layer also enforces an approval-category backstop (e.g. any group matching
  "salesforce admin"). Gated steps wait for an explicit human approval
  (`POST /onboarding/{id}/approve`) — and an AI client driving the MCP path cannot
  self-approve.
- **Guardrails on the agent.** Forbidden-action blocklist, max-decisions volume cap,
  confidence-based escalation, and PII redaction before any record reaches the model.
- **Audit trail.** Every state-changing action — by system, agent, or human — is written to
  an append-only log with actor, action, target, before/after, rationale, timestamp, and
  correlation id. Queryable per onboarding run (also via the MCP `list_audit_events` tool).

## What I'd build next (with more time)

1. **Externalize state/audit** to Redis + Postgres (and S3 for immutable audit) for true
   horizontal scale; add a queue (SQS) in front of the webhook.
2. **Real connector implementations** + contract tests against vendor sandboxes; secrets via
   AWS Secrets Manager/Vault.
3. **Deprovisioning / lifecycle** (mover/leaver), not just joiner.
4. **Approval UX** in Slack (interactive approve/deny) instead of a ticket.
5. **Eval harness** for the agent: a labeled set of (record → expected access) cases to catch
   prompt regressions, plus drift checks between LLM and deterministic planners.
6. **Observability**: structured logs → Datadog, metrics on time-to-provision and
   exception rates, alerting on escalations.

## Assumptions (and how they'd change the design)

- **Workday can emit a webhook** (or be polled via a report). If only batch export is
  available, the trigger swaps to the `poll` mode already stubbed in config.
- **Okta is the identity source of truth**; downstream SSO apps are governed by Okta groups,
  so we provision groups rather than per-app accounts where possible.
- **Role templates are maintained by IT/People Ops.** If access policy lived in an IGA tool
  (e.g. SailPoint), the agent would read from it instead of YAML — same interface.
- **One hire per event.** Bulk hires would batch into N idempotent runs.
- **English-language content.** Multi-locale welcome content would add a locale input to the
  agent context.
