# Executive Summary — Automated Onboarding

> Deliverable 4. For the Head of People Ops. Plain language, accurate.

## Slide 1 — What it is & what it does

**The problem today:** when a new hire is confirmed, IT manually sets up their accounts
across five systems (login/SSO, email, Slack, Jira, IT helpdesk). It takes **3–5 days** and
mistakes are common, so people often start without the tools to do their job.

**What we built:** an automated onboarding assistant. The moment a new hire goes active in
**Workday**, the system:

1. Reads the new hire's role and department.
2. Uses **AI (Claude)** to decide exactly what access that role should get — based on rules
   *we* control — and to write a warm, personalized welcome message and a manager summary.
3. Sets up all the accounts automatically, in the right groups and channels.
4. For anything sensitive (e.g. finance or admin access), it **pauses and asks a human to
   approve** before granting it.
5. Keeps a complete record of everything it did.

**Result:** onboarding goes from days to **minutes**, and new hires are ready on day one.

> The AI is a decision-maker working inside guardrails we set — not a chatbot, and never
> able to grant sensitive access on its own.

## Slide 2 — Impact, risks, and confidence

**What it improves & how we'd measure it**

| Outcome | Metric | Target |
|---|---|---|
| Faster onboarding | Time from "hired in Workday" → "all access ready" | 3–5 days → < 30 min |
| Fewer errors | % of hires with missing/incorrect access on day one | near zero |
| Less IT toil | IT hours spent per hire | hours → minutes (approvals only) |
| Accountability | % of access changes with a full audit record | 100% |

**Risks & limitations (and how they're handled)**

- *AI makes a wrong access decision* → it can only choose from access rules we define, never
  invent access; sensitive grants always need human approval; low-confidence or unfamiliar
  roles are flagged for review.
- *A system is down during setup* → it retries, and if it still can't finish, it
  automatically opens an IT ticket so nothing is missed.
- *Security* → the assistant uses minimal, scoped permissions; sensitive personal data is
  hidden from the AI; every action is logged and reviewable.

**What you need to feel confident**

- You (and IT) own the **access rules** — they live in a simple config, not in the AI.
- **Nothing sensitive happens without a human "yes."**
- There is a **complete, tamper-evident audit trail** for compliance.
- We start in a **safe simulation mode**, validate against real roles, then enable live
  provisioning one system at a time.
