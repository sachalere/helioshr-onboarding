---
description: Run a full onboarding demo (dry-run) for a sample or given Workday event
argument-hint: "[path/to/event.json] (defaults to examples/workday_event.json)"
allowed-tools: Bash(python -m onboarding.cli:*)
---

Run the onboarding workflow end-to-end in dry-run and explain the result.

Event file: `$ARGUMENTS` (default `examples/workday_event.json` if empty).

Steps:
1. Run: `PYTHONPATH=src DRY_RUN=true python -m onboarding.cli run <event-file>`
2. Summarize for the reader: which systems were provisioned, whether any step needed human
   approval (and why), and quote the plain-language People-Ops summary.
3. If a step is gated/awaiting approval, point out the FreshService ticket and how to
   approve+resume (see the run-onboarding skill).
