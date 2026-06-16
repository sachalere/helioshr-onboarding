"""Domain models: derived properties and state helpers."""
from __future__ import annotations

import time

from onboarding.models import (
    WorkflowState, WorkflowStatus, WorkdayEvent, Worker,
)


def _worker(**kw):
    base = dict(employee_id="E1", legal_first_name="Jane", legal_last_name="Doe",
                department="Engineering", job_title="Engineer")
    base.update(kw)
    return Worker(**base)


def test_full_name_prefers_preferred():
    assert _worker(preferred_name="JD").full_name == "JD Doe"
    assert _worker().full_name == "Jane Doe"


def test_workflow_is_terminal():
    ev = WorkdayEvent(event_type="x", event_id="e1", worker=_worker())
    st = WorkflowState(correlation_id="c", event=ev)
    assert st.is_terminal is False
    for s in (WorkflowStatus.completed, WorkflowStatus.completed_with_exceptions,
              WorkflowStatus.failed):
        st.status = s
        assert st.is_terminal is True


def test_touch_updates_timestamp():
    ev = WorkdayEvent(event_type="x", event_id="e1", worker=_worker())
    st = WorkflowState(correlation_id="c", event=ev)
    before = st.updated_at
    time.sleep(0.01)
    st.touch()
    assert st.updated_at > before
