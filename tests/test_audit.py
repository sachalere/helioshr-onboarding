"""Audit trail: write/query, filtering, append-only, factory."""
from __future__ import annotations

import pytest

from onboarding.audit import build_audit_logger
from onboarding.models import Actor


def test_record_and_history(tmp_path):
    log = build_audit_logger({"backend": "file", "path": str(tmp_path)})
    log.record(correlation_id="c1", actor=Actor.agent, action="plan_created",
               target="E1", rationale="why")
    hist = log.history("c1")
    assert len(hist) == 1
    assert hist[0]["actor"] == "agent"
    assert hist[0]["action"] == "plan_created"
    assert "timestamp" in hist[0]


def test_history_filters_by_correlation_id(tmp_path):
    log = build_audit_logger({"backend": "file", "path": str(tmp_path)})
    log.record(correlation_id="c1", actor=Actor.system, action="a", target="t")
    log.record(correlation_id="c2", actor=Actor.system, action="b", target="t")
    log.record(correlation_id="c1", actor=Actor.system, action="c", target="t")
    assert len(log.history("c1")) == 2
    assert len(log.history("c2")) == 1


def test_records_before_after(tmp_path):
    log = build_audit_logger({"backend": "file", "path": str(tmp_path)})
    log.record(correlation_id="c1", actor=Actor.system, action="update", target="t",
               before={"x": 1}, after={"x": 2})
    rec = log.history("c1")[0]
    assert rec["before"] == {"x": 1} and rec["after"] == {"x": 2}


def test_unknown_backend_raises():
    with pytest.raises(NotImplementedError):
        build_audit_logger({"backend": "kafka"})
