"""FastAPI trigger: health, webhook ingest, validation, HMAC, status, approval."""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

import onboarding.trigger.webhook as wh
from onboarding.factory import build_workflow


@pytest.fixture
def client(cfg, monkeypatch):
    """TestClient backed by a tmp-isolated workflow."""
    wf = build_workflow(cfg)
    monkeypatch.setattr(wh, "_workflow", wf)
    monkeypatch.setattr(wh, "_cfg", cfg)
    return TestClient(wh.app)


def _event(event_id="evt_web"):
    return {
        "event_type": "worker.hire.completed", "event_id": event_id,
        "worker": {"employee_id": "E9", "legal_first_name": "Web", "legal_last_name": "Hook",
                   "department": "Engineering", "job_title": "Senior Software Engineer",
                   "work_email_suggested": "web.hook@helioshr.com",
                   "manager_email": "mgr@helioshr.com"},
    }


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["dry_run"] is True
    assert "okta" in body["connectors"]


def test_webhook_provisions(client):
    r = client.post("/webhooks/workday/new-hire", json=_event("evt_ok"))
    assert r.status_code == 200
    assert r.json()["status"] == "completed"
    assert r.json()["correlation_id"] == "wf-evt_ok"


def test_webhook_invalid_payload_422(client):
    r = client.post("/webhooks/workday/new-hire", json={"event_type": "x"})  # no worker
    assert r.status_code == 422


def test_status_endpoint(client):
    client.post("/webhooks/workday/new-hire", json=_event("evt_status"))
    r = client.get("/onboarding/wf-evt_status")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert len(body["steps"]) >= 4
    assert body["plain_language_summary"]


def test_status_not_found(client):
    assert client.get("/onboarding/wf-missing").status_code == 404


def test_approval_endpoint(client):
    client.post("/webhooks/workday/new-hire",
                json={**_event("evt_mgr2"), "worker": {**_event()["worker"],
                      "job_title": "Engineering Manager"}})
    status = client.get("/onboarding/wf-evt_mgr2").json()
    gated = [s for s in status["steps"] if s["status"] == "awaiting_approval"]
    assert gated
    r = client.post(f"/onboarding/wf-evt_mgr2/approve",
                    params={"step_id": gated[0]["step_id"], "approver": "vp@helioshr.com"})
    assert r.status_code == 200
    assert r.json()["status"] == "completed"


# --- HMAC verification -------------------------------------------------------
def test_hmac_rejects_missing_and_bad_signature(client, monkeypatch):
    monkeypatch.setenv("WORKDAY_WEBHOOK_SECRET", "topsecret")
    body = json.dumps(_event("evt_hmac1")).encode()
    # missing signature
    assert client.post("/webhooks/workday/new-hire", content=body).status_code == 401
    # wrong signature
    r = client.post("/webhooks/workday/new-hire", content=body,
                    headers={"X-Workday-Signature": "deadbeef"})
    assert r.status_code == 401


def test_hmac_accepts_valid_signature(client, monkeypatch):
    monkeypatch.setenv("WORKDAY_WEBHOOK_SECRET", "topsecret")
    body = json.dumps(_event("evt_hmac2")).encode()
    sig = hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()
    r = client.post("/webhooks/workday/new-hire", content=body,
                    headers={"X-Workday-Signature": sig, "Content-Type": "application/json"})
    assert r.status_code == 200
    assert r.json()["status"] == "completed"


# --- operator dashboard (UI) -------------------------------------------------
def test_ui_index_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Onboarding Console" in r.text


def test_ui_simulate_and_list_and_detail(client):
    r = client.post("/ui/api/simulate", json={"profile": "engineer"})
    assert r.status_code == 200 and r.json()["status"] == "completed"
    cid = r.json()["correlation_id"]
    assert any(run["correlation_id"] == cid for run in client.get("/ui/api/runs").json())
    detail = client.get(f"/ui/api/runs/{cid}").json()
    assert len(detail["steps"]) >= 4 and detail["welcome_dm"]


def test_ui_simulate_gated_then_approve(client):
    r = client.post("/ui/api/simulate", json={"profile": "manager"})
    cid = r.json()["correlation_id"]
    assert r.json()["status"] == "completed_with_exceptions"
    gated = r.json()["gated"][0]
    ap = client.post(f"/ui/api/runs/{cid}/approve", json={"step_id": gated})
    assert ap.status_code == 200 and ap.json()["status"] == "completed"


def test_ui_simulate_unknown_profile_422(client):
    assert client.post("/ui/api/simulate", json={"profile": "wizard"}).status_code == 422
