---
name: update-role-template
description: Safely change the role-based access policy in config/role_templates.yaml — add a department, role, group/channel/project, or change what requires human approval. Use when asked to add or modify a role, department, or access rule.
---

# Update role templates (access policy)

`config/role_templates.yaml` is the **human-owned source of truth** for access. The agent
maps a hire to it and never invents access. Treat it as security policy, not generated code.

## Structure
- `defaults:` — applied to every hire (baseline groups/channels/OU/projects).
- `departments.<dept>:` — per-department `okta_groups`, `slack_channels`,
  `google_org_unit`, `jira_projects`, optional `sensitivity` / `requires_approval`,
  and `titles:` rules (regex `match` → `add_okta_groups`, may set `sensitivity` /
  `requires_approval`).
- `unknown_department:` — minimal access + `requires_approval: true` for unmatched depts.

## How to make a change
1. Edit the relevant `departments.<dept>` block (department key is lower-snake-case of the
   Workday department, e.g. "People Ops" → `people_ops`).
2. **Mark sensitivity correctly.** Anything granting admin/finance/Salesforce-admin/
   Okta-admin access MUST set `sensitivity: high` (or `elevated`) and `requires_approval: true`
   so the governance layer gates it. When unsure, gate it.
3. Only reference groups/channels/projects that actually exist in the target systems.

## Always verify
```bash
DRY_RUN=true python -m pytest tests/test_agent.py tests/test_governance.py -q
# spot-check the resolved plan for the role:
PYTHONPATH=src python -c "from onboarding.agent import OnboardingAgent; from onboarding.config import *; \
a=OnboardingAgent(load_config().llm, load_role_templates()); \
print(a._resolve_template.__self__ and a._resolve_template(__import__('onboarding.models',fromlist=['Worker']).Worker(employee_id='E',legal_first_name='A',legal_last_name='B',department='<DEPT>',job_title='<TITLE>')))"
```
Confirm the new groups appear and `requires_approval` is set as intended.

## Guardrails
- Don't weaken an existing approval gate without a clear reason.
- Backstop: even if you forget a flag, granting a known-sensitive group name (e.g.
  `Salesforce-Admin`) is still caught by the governance approval-category check — but rely
  on explicit flags, not the backstop.
