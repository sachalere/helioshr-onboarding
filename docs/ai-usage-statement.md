# AI Usage Statement

> Deliverable 5 (required).

## Tools used

- **Claude (via Claude Code)** — primary tool. Used as a pair-programmer to scaffold the
  service, write the connector framework, agent, governance, MCP server, and the
  containerization, and to draft these documents.
- **Claude (Anthropic API)** — used *inside the product itself* as the orchestration agent
  (planning, content generation, exception handling).

## What I applied them to

| Task | How AI was used |
|---|---|
| Architecture & design | Explored trade-offs (LLM-as-orchestrator vs. rules; pluggable connectors), then I chose the structure and locked decisions in `PROGRESS.md`. |
| Code generation | Generated the bulk of the Python (config loader, connectors, workflow engine, MCP server) against a structure I specified. |
| Documentation & diagrams | Drafted the writeup, exec summary, and Mermaid diagrams; I edited for accuracy and audience. |
| Prompt design | Iterated on the agent's system prompt and JSON output contract (the "agent not chatbot" behavior). |

## How I validated, refined, or overrode the outputs

- **I ran everything.** Each phase was smoke-tested before committing — the agent plan,
  governance gating across multiple roles, the full workflow, idempotent replay, the
  approval-and-resume path, and the Docker container serving the webhook.
- **I caught and fixed real bugs the AI introduced**, e.g.:
  - governance was falsely gating *every* Okta step because the approval-category match hit
    the bare connector name — I changed it to match granted resource names precisely;
  - the approval-resume path didn't re-execute the approved step because the provisioning
    loop resumed from a cursor — I changed it to process any not-yet-finished step.
- **I made the structural calls myself** — phased/resumable build, capability-typed
  connectors for future systems (WhatsApp), config-driven secrets-by-name, dry-run default.

## Where I chose NOT to use AI (and why)

- **Security boundaries & guardrail policy** — what counts as sensitive, what's forbidden,
  what requires human approval — I decided these deliberately rather than letting the model
  infer them, because they're the part with real risk.
- **Final access rules** (`role_templates.yaml`) — these are policy, not something to
  generate; I kept them explicit and human-owned, and the agent is constrained to them.
- **The "is this actually correct?" judgment** — I treated AI output as a draft to verify by
  running it, never as trusted-by-default, especially around governance and idempotency.

## Ownership

I understand and can explain every part of this solution — the architecture, the failure
and governance model, and the specific fixes above. AI accelerated the build; the
engineering judgment, verification, and final decisions are mine.
