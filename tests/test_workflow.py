"""Workflow engine: happy path, idempotency, resume, approval, retries, escalation."""
from __future__ import annotations

import pytest

from onboarding.connectors.base import ConnectorError
from onboarding.factory import build_workflow
from onboarding.models import ProvisioningPlan, ProvisioningStep, StepStatus, WorkflowStatus


@pytest.fixture
def wf(cfg):
    return build_workflow(cfg)


# --- happy path --------------------------------------------------------------
def test_happy_path_all_succeed(wf, make_event):
    st = wf.run(make_event())
    assert st.status == WorkflowStatus.completed
    assert all(s.status == StepStatus.succeeded for s in st.plan.steps)
    assert st.explainability.plain_language_summary
    assert st.explainability.technical_trace


def test_audit_trail_written(wf, make_event):
    st = wf.run(make_event(event_id="evt_audit"))
    actions = {e["action"] for e in wf.audit.history(st.correlation_id)}
    assert "workflow_started" in actions
    assert "workflow_finished" in actions
    assert "plan_created" in actions


# --- idempotency / resume ----------------------------------------------------
def test_idempotent_replay_is_noop(wf, make_event):
    ev = make_event(event_id="evt_replay")
    wf.run(ev)
    st2 = wf.run(ev)
    assert st2.status == WorkflowStatus.completed
    assert "Idempotent replay" in st2.explainability.technical_trace[-1]


def test_resume_skips_completed_steps(wf, make_event):
    ev = make_event(event_id="evt_resume")
    st = wf.run(ev)
    done_before = [s.step_id for s in st.plan.steps if s.status == StepStatus.succeeded]
    # second run resumes; already-terminal => no-op, steps stay succeeded
    st2 = wf.run(ev)
    done_after = [s.step_id for s in st2.plan.steps if s.status == StepStatus.succeeded]
    assert done_before == done_after


# --- edge cases --------------------------------------------------------------
def test_unknown_department_still_provisions_minimal(wf, make_event):
    st = wf.run(make_event(event_id="evt_unknown", department="Astrology", title="Seer"))
    assert st.plan.needs_human_review is True
    # minimal access still provisioned (not blocked)
    assert any(s.status == StepStatus.succeeded for s in st.plan.steps)


def test_sensitive_role_gates_and_opens_ticket(wf, make_event):
    st = wf.run(make_event(event_id="evt_mgr", title="Engineering Manager"))
    assert st.status == WorkflowStatus.completed_with_exceptions
    gated = [s for s in st.plan.steps if s.status == StepStatus.awaiting_approval]
    assert gated
    actions = {e["action"] for e in wf.audit.history(st.correlation_id)}
    assert "approval_required" in actions
    assert "ticket_opened" in actions


def test_approval_then_resume_completes(wf, make_event):
    st = wf.run(make_event(event_id="evt_appr", title="Engineering Manager"))
    gated = [s for s in st.plan.steps if s.status == StepStatus.awaiting_approval][0]
    st2 = wf.approve_step(st.correlation_id, gated.step_id, approver="vp@helioshr.com")
    assert st2.status == WorkflowStatus.completed
    approved = [s for s in st2.plan.steps if s.step_id == gated.step_id][0]
    assert approved.status == StepStatus.succeeded
    assert approved.approved_by == "vp@helioshr.com"


# --- forbidden plan is blocked (agent monkeypatched to misbehave) ------------
def test_forbidden_plan_is_blocked(wf, make_event, monkeypatch):
    bad = ProvisioningPlan(steps=[
        ProvisioningStep(step_id="x", connector="okta", action="delete_user")])
    monkeypatch.setattr(wf.agent, "build_plan", lambda worker: bad)
    st = wf.run(make_event(event_id="evt_bad"))
    assert st.status == WorkflowStatus.failed
    assert any("blocked" in e["action"] for e in wf.audit.history(st.correlation_id))


# --- retry then succeed ------------------------------------------------------
def test_retryable_error_is_retried_then_succeeds(wf, make_event, monkeypatch):
    okta = wf.reg.get("okta")
    calls = {"n": 0}
    real_execute = okta.execute

    def flaky(action, params):
        if action == "create_user":
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectorError("rate limited", retryable=True)
        return real_execute(action, params)

    monkeypatch.setattr(okta, "execute", flaky)
    monkeypatch.setattr(wf, "_backoff", lambda *a, **k: None)  # no sleep in test
    st = wf.run(make_event(event_id="evt_retry"))
    assert calls["n"] == 2                              # failed once, retried, succeeded
    assert st.status == WorkflowStatus.completed


# --- non-retryable -> escalate ----------------------------------------------
def test_non_retryable_error_escalates(wf, make_event, monkeypatch):
    okta = wf.reg.get("okta")
    real_execute = okta.execute

    def always_fail(action, params):
        if action == "create_user":
            raise ConnectorError("bad request", retryable=False)
        return real_execute(action, params)

    monkeypatch.setattr(okta, "execute", always_fail)
    st = wf.run(make_event(event_id="evt_escalate"))
    failed_step = [s for s in st.plan.steps if s.step_id == "okta-create"][0]
    assert failed_step.status == StepStatus.escalated
    assert st.status == WorkflowStatus.completed_with_exceptions
