"""Shared fixtures. All tests run in dry_run with the LLM disabled, so they are
deterministic and never touch the network."""
from __future__ import annotations

import pytest

from onboarding.config import load_config
from onboarding.models import WorkdayEvent, Worker


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """Force the deterministic offline planner (no Anthropic API key)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def cfg(tmp_path):
    """Config with state + audit redirected to a temp dir (isolated per test)."""
    c = load_config()
    c.state["path"] = str(tmp_path / "state")
    c.audit["path"] = str(tmp_path / "audit")
    return c


@pytest.fixture
def make_worker():
    def _make(department="Engineering", title="Senior Software Engineer",
              employee_id="E1", **kw):
        return Worker(
            employee_id=employee_id, legal_first_name="Test", legal_last_name="User",
            department=department, job_title=title,
            work_email_suggested="test.user@helioshr.com",
            manager_email="mgr@helioshr.com", **kw,
        )
    return _make


@pytest.fixture
def make_event(make_worker):
    def _make(event_id="evt_test", **kw):
        return WorkdayEvent(event_type="worker.hire.completed", event_id=event_id,
                            worker=make_worker(**kw))
    return _make
