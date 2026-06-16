"""Behavioral tests for the onboarding automation (all run in dry_run, no network)."""
from __future__ import annotations

import pytest

from onboarding.config import load_config
from onboarding.connectors import build_registry, CapabilityType
from onboarding.factory import build_workflow
from onboarding.governance import Governance, redact_pii
from onboarding.models import (
    ProvisioningPlan, ProvisioningStep, Sensitivity, StepStatus,
    WorkdayEvent, Worker, WorkflowStatus,
)


def _cfg(tmp_path):
    c = load_config()
    c.state["path"] = str(tmp_path / "state")
    c.audit["path"] = str(tmp_path / "audit")
    return c


def _event(event_id="evt_test", department="Engineering",
           title="Senior Software Engineer"):
    return WorkdayEvent(
        event_type="worker.hire.completed", event_id=event_id,
        worker=Worker(employee_id="E1", legal_first_name="Test", legal_last_name="User",
                      department=department, job_title=title,
                      work_email_suggested="test.user@helioshr.com",
                      manager_email="mgr@helioshr.com"),
    )


# --- connectors --------------------------------------------------------------
def test_registry_builds_and_capability_lookup():
    c = load_config()
    reg = build_registry(c.connectors, dry_run=True)
    assert set(reg.names()) == {"okta", "slack", "google_workspace", "jira", "freshservice"}
    assert [x.NAME for x in reg.by_capability(CapabilityType.messaging)] == ["slack"]


def test_connector_idempotent_external_id():
    reg = build_registry(load_config().connectors, dry_run=True)
    a = reg.get("okta").execute("create_user", {"email": "a@h.com", "first_name": "A", "last_name": "B"})
    b = reg.get("okta").execute("create_user", {"email": "a@h.com", "first_name": "A", "last_name": "B"})
    assert a.external_id == b.external_id  # deterministic => idempotent


# --- governance --------------------------------------------------------------
def test_forbidden_action_blocked():
    gov = Governance(load_config().llm.guardrails)
    bad = ProvisioningPlan(steps=[ProvisioningStep(step_id="x", connector="okta", action="delete_user")])
    with pytest.raises(PermissionError):
        gov.screen_plan(bad)


def test_high_sensitivity_requires_approval():
    gov = Governance(load_config().llm.guardrails)
    step = ProvisioningStep(step_id="s", connector="okta", action="add_to_groups",
                            sensitivity=Sensitivity.high)
    assert gov.requires_approval(step) is True


def test_normal_okta_step_not_gated():
    gov = Governance(load_config().llm.guardrails)
    step = ProvisioningStep(step_id="s", connector="okta", action="create_user")
    assert gov.requires_approval(step) is False  # regression: bare 'okta' must not gate


def test_pii_redaction():
    out = redact_pii({"work_email_suggested": "a@h.com", "personal_email": "p@x.com"})
    assert out["personal_email"] == "***REDACTED***"
    assert out["work_email_suggested"] == "a@h.com"


# --- workflow ----------------------------------------------------------------
def test_happy_path_provisions_all(tmp_path):
    wf = build_workflow(_cfg(tmp_path))
    st = wf.run(_event())
    assert st.status == WorkflowStatus.completed
    assert all(s.status == StepStatus.succeeded for s in st.plan.steps)
    assert st.explainability.plain_language_summary


def test_idempotent_replay(tmp_path):
    wf = build_workflow(_cfg(tmp_path))
    ev = _event(event_id="evt_replay")
    wf.run(ev)
    st2 = wf.run(ev)
    assert st2.status == WorkflowStatus.completed
    assert "Idempotent replay" in st2.explainability.technical_trace[-1]


def test_unknown_department_flags_review(tmp_path):
    wf = build_workflow(_cfg(tmp_path))
    st = wf.run(_event(event_id="evt_unknown", department="Astrology", title="Stargazer"))
    assert st.plan.needs_human_review is True


def test_sensitive_role_gates_then_resumes(tmp_path):
    wf = build_workflow(_cfg(tmp_path))
    ev = _event(event_id="evt_mgr", title="Engineering Manager")
    st = wf.run(ev)
    assert st.status == WorkflowStatus.completed_with_exceptions
    gated = [s for s in st.plan.steps if s.status == StepStatus.awaiting_approval]
    assert gated
    st2 = wf.approve_step(st.correlation_id, gated[0].step_id, approver="vp@helioshr.com")
    assert st2.status == WorkflowStatus.completed
