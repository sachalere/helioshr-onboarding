---
description: Run the full test suite (dry-run, no network) and report results
allowed-tools: Bash(python -m pytest:*)
---

Run `DRY_RUN=true python -m pytest -q` and report the outcome.

If anything fails: show the failing test name and assertion, diagnose the root cause in the
relevant module, and propose a fix. Do not weaken a governance/security assertion to make a
test pass — fix the code or correct a genuinely wrong expectation, and explain which.
