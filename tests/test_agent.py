"""Agent: template resolution, plan generation, fallback, exception remediation."""
from __future__ import annotations

import os

import pytest

from onboarding.agent import OnboardingAgent
from onboarding.config import load_config, load_role_templates


@pytest.fixture
def agent():
    return OnboardingAgent(load_config().llm, load_role_templates())


# --- template resolution -----------------------------------------------------
def test_resolve_engineering_senior_no_approval(agent, make_worker):
    res = agent._resolve_template(make_worker(title="Senior Software Engineer"))
    assert "Engineering" in res["okta_groups"]
    assert res["requires_approval"] is False


def test_resolve_manager_is_elevated_and_gated(agent, make_worker):
    res = agent._resolve_template(make_worker(title="Engineering Manager"))
    assert res["requires_approval"] is True
    assert res["sensitivity"] == "elevated"


def test_resolve_sales_admin_adds_salesforce_admin(agent, make_worker):
    res = agent._resolve_template(make_worker(department="Sales",
                                              title="Sales Operations Admin"))
    assert "Salesforce-Admin" in res["okta_groups"]
    assert res["requires_approval"] is True


def test_resolve_unknown_department_minimal(agent, make_worker):
    res = agent._resolve_template(make_worker(department="Astrology", title="Seer"))
    assert res["_unknown_dept"] is True
    assert res["requires_approval"] is True


# --- planning (offline fallback) ---------------------------------------------
def test_build_plan_produces_steps_and_content(agent, make_worker):
    plan = agent.build_plan(make_worker())
    connectors = {s.connector for s in plan.steps}
    assert {"okta", "google_workspace", "slack", "jira"} <= connectors
    assert plan.content.welcome_dm and plan.content.manager_summary
    assert plan.confidence == pytest.approx(0.95)


def test_build_plan_unknown_dept_flags_review(agent, make_worker):
    plan = agent.build_plan(make_worker(department="Astrology", title="Seer"))
    assert plan.needs_human_review is True
    assert plan.confidence < 0.95


def test_welcome_dm_personalized(agent, make_worker):
    plan = agent.build_plan(make_worker(preferred_name="Sam"))
    assert "Sam" in plan.content.welcome_dm


# --- exception remediation ---------------------------------------------------
def test_handle_exception_retry_then_escalate(agent, make_worker):
    step = agent.build_plan(make_worker()).steps[0]
    w = make_worker()
    assert agent.handle_exception(w, step, "rate limited", True, 1, 3)["action"] == "retry"
    assert agent.handle_exception(w, step, "rate limited", True, 3, 3)["action"] == "escalate"
    assert agent.handle_exception(w, step, "bad request", False, 1, 3)["action"] == "escalate"


# --- LLM dispatch + json parsing ---------------------------------------------
def test_llm_available_reflects_env(agent, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert agent._llm_available() is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert agent._llm_available() is True


def test_build_plan_uses_llm_when_available(agent, make_worker, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = {}

    def fake_llm(worker, suggestion):
        captured["called"] = True
        return {"_worker": worker, "access": suggestion, "confidence": 0.88,
                "needs_human_review": False, "review_reason": None,
                "summary_rationale": "llm", "content": {"welcome_dm": "hi",
                "manager_summary": "m", "it_ticket_body": "t"}}

    monkeypatch.setattr(agent, "_plan_with_llm", fake_llm)
    plan = agent.build_plan(make_worker())
    assert captured.get("called") is True
    assert plan.confidence == pytest.approx(0.88)


def test_extract_json_strips_code_fence(agent):
    assert agent._extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert agent._extract_json('text {"a": 1} trailing') == '{"a": 1}'
