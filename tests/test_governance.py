"""Governance: PII redaction, plan screening, approval gating, forbidden blocks."""
from __future__ import annotations

import pytest

from onboarding.config import load_config
from onboarding.governance import Governance, redact_pii
from onboarding.models import ProvisioningPlan, ProvisioningStep, Sensitivity


@pytest.fixture
def gov():
    return Governance(load_config().llm.guardrails)


def _step(**kw):
    base = dict(step_id="s", connector="okta", action="create_user")
    base.update(kw)
    return ProvisioningStep(**base)


# --- PII ---------------------------------------------------------------------
def test_redact_pii_top_level():
    out = redact_pii({"work_email_suggested": "a@h.com", "personal_email": "p@x.com"})
    assert out["personal_email"] == "***REDACTED***"
    assert out["work_email_suggested"] == "a@h.com"


def test_redact_pii_nested():
    out = redact_pii({"profile": {"home_address": "1 St", "city": "BLR"}})
    assert out["profile"]["home_address"] == "***REDACTED***"
    assert out["profile"]["city"] == "BLR"


# --- plan screening ----------------------------------------------------------
def test_forbidden_action_blocks_plan(gov):
    plan = ProvisioningPlan(steps=[_step(action="delete_user")])
    with pytest.raises(PermissionError):
        gov.screen_plan(plan)


def test_volume_cap_blocks_plan(gov):
    plan = ProvisioningPlan(steps=[_step(step_id=str(i)) for i in range(100)])
    with pytest.raises(PermissionError):
        gov.screen_plan(plan)


def test_screen_sets_approval_for_high_sensitivity(gov):
    plan = ProvisioningPlan(steps=[_step(action="add_to_groups",
                                          sensitivity=Sensitivity.high)])
    screened = gov.screen_plan(plan)
    assert screened.steps[0].requires_approval is True


def test_low_confidence_flags_review(gov):
    plan = ProvisioningPlan(steps=[_step()], confidence=0.4)
    screened = gov.screen_plan(plan)
    assert screened.needs_human_review is True
    assert "confidence" in (screened.review_reason or "")


# --- per-step authorization --------------------------------------------------
def test_authorize_allowed(gov):
    assert gov.authorize_step(_step()).allowed is True


def test_authorize_blocks_forbidden(gov):
    d = gov.authorize_step(_step(action="modify_billing"))
    assert d.allowed is False and d.needs_approval is False


def test_authorize_needs_approval_when_unapproved(gov):
    d = gov.authorize_step(_step(requires_approval=True))
    assert d.allowed is False and d.needs_approval is True


def test_authorize_passes_once_approved(gov):
    # once a human has approved (approved_by set), the gated step is authorized
    d = gov.authorize_step(_step(requires_approval=True, approved_by="vp@helioshr.com"))
    assert d.allowed is True and d.needs_approval is False


# --- approval predicate regressions ------------------------------------------
def test_normal_okta_step_not_gated(gov):
    assert gov.requires_approval(_step(action="create_user")) is False


def test_salesforce_admin_group_gated(gov):
    step = _step(connector="okta", action="add_to_groups",
                 params={"groups": ["Salesforce-Admin"]})
    assert gov.requires_approval(step) is True


def test_elevated_sensitivity_gated(gov):
    assert gov.requires_approval(_step(sensitivity=Sensitivity.elevated)) is True


def test_is_forbidden(gov):
    assert gov.is_forbidden("delete_user") is True
    assert gov.is_forbidden("create_user") is False
