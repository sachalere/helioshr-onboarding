"""State persistence: save/load roundtrip, resume listing, factory."""
from __future__ import annotations

import pytest

from onboarding.models import StepStatus, WorkflowState, WorkflowStatus
from onboarding.state import FileStateStore, build_state_store


def _state(event, cid="wf-1"):
    return WorkflowState(correlation_id=cid, event=event)


def test_save_load_roundtrip(tmp_path, make_event):
    store = FileStateStore(str(tmp_path))
    st = _state(make_event())
    store.save(st)
    loaded = store.load("wf-1")
    assert loaded is not None
    assert loaded.correlation_id == "wf-1"
    assert loaded.event.worker.department == "Engineering"


def test_load_missing_returns_none(tmp_path):
    assert FileStateStore(str(tmp_path)).load("nope") is None


def test_exists(tmp_path, make_event):
    store = FileStateStore(str(tmp_path))
    assert store.exists("wf-1") is False
    store.save(_state(make_event()))
    assert store.exists("wf-1") is True


def test_list_incomplete_excludes_terminal(tmp_path, make_event):
    store = FileStateStore(str(tmp_path))
    open_st = _state(make_event(event_id="a"), cid="wf-open")
    done_st = _state(make_event(event_id="b"), cid="wf-done")
    done_st.status = WorkflowStatus.completed
    store.save(open_st)
    store.save(done_st)
    incomplete = [s.correlation_id for s in store.list_incomplete()]
    assert "wf-open" in incomplete
    assert "wf-done" not in incomplete


def test_save_is_overwrite(tmp_path, make_event):
    store = FileStateStore(str(tmp_path))
    st = _state(make_event())
    store.save(st)
    st.status = WorkflowStatus.provisioning
    store.save(st)
    assert store.load("wf-1").status == WorkflowStatus.provisioning


def test_build_state_store_unknown_backend():
    with pytest.raises(NotImplementedError):
        build_state_store({"backend": "cassandra"})
