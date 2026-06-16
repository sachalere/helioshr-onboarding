"""The onboarding agent — Claude as orchestrator, not chatbot.

The agent's job is *decision-making and content generation*, never raw execution:

  1. `build_plan`  — maps a (possibly messy) Workday record to the correct role-based
     access using role_templates as ground truth, resolves ambiguity (seniority,
     unknown department), self-reports confidence, and writes the human-facing content
     (welcome DM, manager summary, IT ticket). Output is a structured ProvisioningPlan.
  2. `handle_exception` — when a provisioning step fails, the agent decides remediation
     (retry / escalate-to-human / skip) with a rationale.

The agent only ever *proposes*. Governance (governance.py) screens every plan and the
connectors do the actual work. The agent never holds credentials.

Runs in two modes:
  - LLM mode (ANTHROPIC_API_KEY present): Claude makes the decisions.
  - Offline fallback (no key / dry-run without key): deterministic rules from the same
    templates, so the prototype is fully runnable. Both paths emit identical structures.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from .config import LLMConfig
from .governance import redact_pii
from .models import (
    GeneratedContent,
    ProvisioningPlan,
    ProvisioningStep,
    Sensitivity,
    Worker,
)

SYSTEM_PROMPT = """\
You are the Onboarding Orchestration Agent for HeliosHR's IT team. You provision new
hires across Okta, Slack, Google Workspace, Jira and FreshService.

You are an AGENT, not a chatbot. You make decisions and produce structured output that a
deterministic workflow engine executes. You never have credentials and never call systems
directly. A governance layer screens everything you propose.

GROUND RULES
- role_templates is the single source of truth for access. Do NOT invent groups, channels,
  projects, or OUs that are not in the templates.
- Match the worker's department and job title to the correct template entry. Account for
  seniority signals in the title (senior/lead/staff/principal/manager/director/VP).
- If the department is unknown or the mapping is ambiguous, grant only the minimal default
  access, set needs_human_review=true, and explain why. Never guess elevated access.
- Anything sensitive (admin roles, finance, Salesforce admin, Okta admin) must keep its
  requires_approval flag — you may not clear it.
- Report a calibrated confidence in [0,1]. Below 0.7 means escalate to a human.

CONTENT YOU WRITE (warm, concise, specific to this hire and role)
- welcome_dm: a Slack DM to the new hire for day one.
- manager_summary: a short note to the hiring manager listing what was provisioned.
- it_ticket_body: a FreshService ticket body for anything needing manual follow-up.

Respond with ONLY a JSON object matching the provided schema. No prose outside the JSON.
"""

PLAN_SCHEMA_HINT = {
    "access": {
        "okta_groups": ["string"],
        "slack_channels": ["string"],
        "google_org_unit": "string",
        "jira_projects": ["string"],
        "sensitivity": "normal|elevated|high",
        "requires_approval": "boolean",
    },
    "confidence": "number 0..1",
    "needs_human_review": "boolean",
    "review_reason": "string|null",
    "summary_rationale": "string",
    "content": {
        "welcome_dm": "string",
        "manager_summary": "string",
        "it_ticket_body": "string",
    },
}


class OnboardingAgent:
    def __init__(self, llm_cfg: LLMConfig, role_templates: dict[str, Any]):
        self.cfg = llm_cfg
        self.templates = role_templates

    # ========================================================================
    # Planning
    # ========================================================================
    def build_plan(self, worker: Worker) -> ProvisioningPlan:
        suggestion = self._resolve_template(worker)
        if self._llm_available():
            try:
                decision = self._plan_with_llm(worker, suggestion)
            except Exception as exc:  # never fail the workflow on LLM error
                decision = self._fallback_decision(worker, suggestion,
                                                   note=f"LLM unavailable: {exc}")
        else:
            decision = self._fallback_decision(worker, suggestion)
        return self._decision_to_plan(decision)

    def _decision_to_plan(self, decision: dict[str, Any]) -> ProvisioningPlan:
        access = decision["access"]
        worker = decision["_worker"]
        sensitivity = Sensitivity(access.get("sensitivity", "normal"))
        approval = bool(access.get("requires_approval", False))
        email = worker.work_email_suggested or f"{worker.employee_id}@helioshr.com"

        steps: list[ProvisioningStep] = [
            ProvisioningStep(
                step_id="okta-create", connector="okta", action="create_user",
                params={"email": email, "first_name": worker.legal_first_name,
                        "last_name": worker.legal_last_name},
                rationale="Create identity in Okta (source of SSO).",
            ),
            ProvisioningStep(
                step_id="okta-groups", connector="okta", action="add_to_groups",
                params={"user_id": email, "groups": access["okta_groups"]},
                sensitivity=sensitivity, requires_approval=approval,
                rationale=f"Role-based Okta groups: {access['okta_groups']}",
            ),
            ProvisioningStep(
                step_id="gws-create", connector="google_workspace", action="create_user",
                params={"email": email, "org_unit": access["google_org_unit"]},
                rationale="Provision Google mailbox + OU.",
            ),
            ProvisioningStep(
                step_id="slack-invite", connector="slack", action="invite_user",
                params={"email": email},
                rationale="Invite to Slack workspace.",
            ),
            ProvisioningStep(
                step_id="slack-channels", connector="slack", action="add_to_channels",
                params={"user_id": email, "channels": access["slack_channels"]},
                rationale=f"Add to channels: {access['slack_channels']}",
            ),
            ProvisioningStep(
                step_id="jira-access", connector="jira", action="grant_project_access",
                params={"email": email, "projects": access["jira_projects"]},
                rationale=f"Grant Jira projects: {access['jira_projects']}",
            ),
            ProvisioningStep(
                step_id="slack-welcome", connector="slack", action="send_dm",
                params={"user_id": email, "text": decision["content"]["welcome_dm"]},
                rationale="Send personalized day-one welcome DM.",
            ),
        ]

        return ProvisioningPlan(
            steps=steps,
            summary_rationale=decision.get("summary_rationale", ""),
            confidence=float(decision.get("confidence", 1.0)),
            needs_human_review=bool(decision.get("needs_human_review", False)),
            review_reason=decision.get("review_reason"),
            content=GeneratedContent(**decision["content"]),
        )

    # ========================================================================
    # Template resolution (ground truth)
    # ========================================================================
    def _resolve_template(self, worker: Worker) -> dict[str, Any]:
        defaults = self.templates.get("defaults", {})
        depts = self.templates.get("departments", {})
        dept_key = worker.department.strip().lower().replace(" ", "_")

        if dept_key not in depts:
            unknown = self.templates.get("unknown_department", {})
            return {
                "okta_groups": unknown.get("okta_groups", defaults.get("okta_groups", [])),
                "slack_channels": unknown.get("slack_channels", defaults.get("slack_channels", [])),
                "google_org_unit": unknown.get("google_org_unit", defaults.get("google_org_unit", "/Employees")),
                "jira_projects": unknown.get("jira_projects", defaults.get("jira_projects", [])),
                "sensitivity": "normal",
                "requires_approval": True,
                "_unknown_dept": True,
            }

        d = depts[dept_key]
        okta = list(dict.fromkeys(defaults.get("okta_groups", []) + d.get("okta_groups", [])))
        slack = list(dict.fromkeys(defaults.get("slack_channels", []) + d.get("slack_channels", [])))
        jira = list(dict.fromkeys(defaults.get("jira_projects", []) + d.get("jira_projects", [])))
        ou = d.get("google_org_unit", defaults.get("google_org_unit", "/Employees"))
        sensitivity = d.get("sensitivity", "normal")
        requires_approval = bool(d.get("requires_approval", False))

        # title-level rules
        title = worker.job_title.lower()
        for rule in d.get("titles", []):
            if re.search(rule.get("match", ""), title):
                okta = list(dict.fromkeys(okta + rule.get("add_okta_groups", [])))
                sensitivity = rule.get("sensitivity", sensitivity)
                requires_approval = requires_approval or bool(rule.get("requires_approval", False))

        return {
            "okta_groups": okta, "slack_channels": slack,
            "google_org_unit": ou, "jira_projects": jira,
            "sensitivity": sensitivity, "requires_approval": requires_approval,
            "_unknown_dept": False,
        }

    # ========================================================================
    # LLM path
    # ========================================================================
    def _llm_available(self) -> bool:
        return bool(os.environ.get(self.cfg.api_key_env))

    def _plan_with_llm(self, worker: Worker, suggestion: dict[str, Any]) -> dict[str, Any]:
        from anthropic import Anthropic

        client = Anthropic(api_key=os.environ[self.cfg.api_key_env])
        # Context management: redact PII, send only what the model needs.
        ctx = {
            "worker": redact_pii(worker.model_dump()),
            "role_templates": self.templates,
            "deterministic_suggestion": suggestion,
            "output_schema": PLAN_SCHEMA_HINT,
        }
        msg = client.messages.create(
            model=self.cfg.model,
            max_tokens=self.cfg.max_tokens,
            temperature=self.cfg.temperature,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content":
                       "Produce the onboarding plan as JSON.\n\n" + json.dumps(ctx, indent=2)}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        decision = json.loads(self._extract_json(text))
        decision["_worker"] = worker
        decision["_source"] = "llm"
        return decision

    @staticmethod
    def _extract_json(text: str) -> str:
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(json)?|```$", "", text, flags=re.MULTILINE).strip()
        start, end = text.find("{"), text.rfind("}")
        return text[start:end + 1] if start >= 0 else text

    # ========================================================================
    # Offline fallback (deterministic, mirrors the LLM contract)
    # ========================================================================
    def _fallback_decision(self, worker: Worker, suggestion: dict[str, Any],
                           note: str = "") -> dict[str, Any]:
        unknown = suggestion.pop("_unknown_dept", False)
        confidence = 0.6 if unknown else 0.95
        review_reason = None
        if unknown:
            review_reason = (f"Department '{worker.department}' not in templates; "
                             "granted minimal access pending human confirmation.")
        if note:
            review_reason = (review_reason or "") + f" ({note})"
        return {
            "_worker": worker,
            "_source": "fallback",
            "access": suggestion,
            "confidence": confidence,
            "needs_human_review": unknown,
            "review_reason": review_reason,
            "summary_rationale": (
                f"{worker.full_name} — {worker.job_title} in {worker.department}. "
                f"Applied {'minimal (unknown dept)' if unknown else 'department + title'} "
                f"role template. Sensitivity={suggestion['sensitivity']}, "
                f"approval={'required' if suggestion['requires_approval'] else 'not required'}."
            ),
            "content": self._fallback_content(worker, suggestion),
        }

    def _fallback_content(self, worker: Worker, access: dict[str, Any]) -> dict[str, str]:
        name = worker.preferred_name or worker.legal_first_name
        return {
            "welcome_dm": (
                f"Hi {name}! 🎉 Welcome to HeliosHR. Your accounts (email, Slack, Jira) are "
                f"being set up now and you'll have access before your start date "
                f"({worker.start_date}). You've been added to {', '.join(access['slack_channels'][:4])}. "
                f"Your manager will reach out with day-one details. Glad you're here!"
            ),
            "manager_summary": (
                f"{worker.full_name} ({worker.job_title}) has been provisioned: Okta groups "
                f"{access['okta_groups']}, Google OU {access['google_org_unit']}, Slack channels "
                f"{access['slack_channels']}, Jira {access['jira_projects']}. "
                + ("Some items require your approval before activation."
                   if access['requires_approval'] else "All access auto-provisioned.")
            ),
            "it_ticket_body": (
                f"Auto-onboarding for {worker.full_name} ({worker.employee_id}). "
                f"Review needed: {'yes' if access['requires_approval'] else 'no'}. "
                f"Sensitivity: {access['sensitivity']}."
            ),
        }

    # ========================================================================
    # Exception handling (agent decides remediation)
    # ========================================================================
    def handle_exception(self, worker: Worker, step: ProvisioningStep,
                         error: str, retryable: bool, attempts: int,
                         max_attempts: int) -> dict[str, str]:
        if self._llm_available():
            try:
                return self._exception_with_llm(worker, step, error, retryable,
                                                 attempts, max_attempts)
            except Exception:
                pass
        # deterministic fallback
        if retryable and attempts < max_attempts:
            return {"action": "retry",
                    "rationale": f"Retryable error, attempt {attempts}/{max_attempts}."}
        return {"action": "escalate",
                "rationale": f"{'Exhausted retries' if retryable else 'Non-retryable'}: "
                             f"open FreshService ticket for manual completion of "
                             f"{step.connector}.{step.action}."}

    def _exception_with_llm(self, worker: Worker, step: ProvisioningStep, error: str,
                            retryable: bool, attempts: int, max_attempts: int) -> dict[str, str]:
        from anthropic import Anthropic

        client = Anthropic(api_key=os.environ[self.cfg.api_key_env])
        prompt = (
            "A provisioning step failed. Decide remediation. Respond as JSON "
            '{"action":"retry|escalate|skip","rationale":"..."}.\n\n'
            f"step={step.connector}.{step.action}, retryable={retryable}, "
            f"attempts={attempts}/{max_attempts}, error={error}"
        )
        msg = client.messages.create(
            model=self.cfg.model, max_tokens=512, temperature=0,
            system="You are an SRE-minded onboarding agent. Be conservative: never retry "
                   "non-retryable errors; escalate to a human when unsure.",
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return json.loads(self._extract_json(text))
