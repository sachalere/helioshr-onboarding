"""Governance & guardrails.

Sits between the LLM agent's *proposed* plan and any real action. The agent can only
ever propose; this layer decides what is allowed to execute, what must be approved by a
human, and what is forbidden outright. It also redacts PII before anything reaches the
LLM. This is the security boundary — the agent never holds credentials or bypasses it.
"""
from __future__ import annotations

from typing import Any

from .config import GuardrailConfig
from .models import ProvisioningPlan, ProvisioningStep, Sensitivity

# Keys in a record considered PII — redacted before sending context to the LLM.
PII_KEYS = {"personal_email", "ssn", "national_id", "dob", "home_address", "phone"}


def redact_pii(record: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy with PII fields masked. Recurses into dicts."""
    clean: dict[str, Any] = {}
    for k, v in record.items():
        if k in PII_KEYS and v:
            clean[k] = "***REDACTED***"
        elif isinstance(v, dict):
            clean[k] = redact_pii(v)
        else:
            clean[k] = v
    return clean


class GovernanceDecision:
    def __init__(self, *, allowed: bool, reason: str = "", needs_approval: bool = False):
        self.allowed = allowed
        self.reason = reason
        self.needs_approval = needs_approval


class Governance:
    def __init__(self, guardrails: GuardrailConfig):
        self.g = guardrails
        self._forbidden = set(guardrails.forbidden_actions or [])
        self._approval_categories = set(guardrails.require_human_approval_for or [])

    # -- plan-level checks ----------------------------------------------------
    def screen_plan(self, plan: ProvisioningPlan) -> ProvisioningPlan:
        """Validate the whole plan, set approval flags, flag low-confidence runs."""
        # 1) hard block: any forbidden action anywhere
        for step in plan.steps:
            if self.is_forbidden(step.action):
                raise PermissionError(
                    f"Plan contains forbidden action '{step.action}' on "
                    f"'{step.connector}' — blocked by guardrails"
                )

        # 2) volume guardrail
        if len(plan.steps) > self.g.max_decisions_per_run:
            raise PermissionError(
                f"Plan has {len(plan.steps)} steps; exceeds "
                f"max_decisions_per_run={self.g.max_decisions_per_run}"
            )

        # 3) per-step approval flags (sensitivity OR template flag OR category match)
        for step in plan.steps:
            if self.requires_approval(step):
                step.requires_approval = True

        # 4) confidence escalation
        if plan.confidence < self.g.confidence_escalation_threshold:
            plan.needs_human_review = True
            plan.review_reason = (
                f"agent confidence {plan.confidence:.2f} < threshold "
                f"{self.g.confidence_escalation_threshold}"
            )
        return plan

    # -- step-level checks (called right before execution) --------------------
    def authorize_step(self, step: ProvisioningStep) -> GovernanceDecision:
        if self.is_forbidden(step.action):
            return GovernanceDecision(allowed=False,
                                      reason=f"forbidden action '{step.action}'")
        if step.requires_approval and not step.approved_by:
            return GovernanceDecision(allowed=False, needs_approval=True,
                                      reason="requires human approval (not yet approved)")
        return GovernanceDecision(allowed=True)

    # -- predicates -----------------------------------------------------------
    def is_forbidden(self, action: str) -> bool:
        return action in self._forbidden

    def requires_approval(self, step: ProvisioningStep) -> bool:
        # Primary signals: the role template already encoded policy.
        if step.requires_approval:
            return True
        if step.sensitivity in {Sensitivity.high, Sensitivity.elevated}:
            return True
        # Backstop: a category matches only if ALL its tokens appear in a single
        # granted resource name (e.g. 'salesforce_admin' -> group "Salesforce-Admin").
        # This avoids false positives like the bare connector name 'okta'.
        granted = self._granted_resources(step)
        for cat in self._approval_categories:
            tokens = cat.lower().split("_")
            if any(all(t in res for t in tokens) for res in granted):
                return True
        return False

    @staticmethod
    def _granted_resources(step: ProvisioningStep) -> list[str]:
        """Flatten string resource names from step params (groups, channels, ...)."""
        out: list[str] = []
        for value in step.params.values():
            if isinstance(value, str):
                out.append(value.lower())
            elif isinstance(value, list):
                out.extend(str(v).lower() for v in value)
        return out
