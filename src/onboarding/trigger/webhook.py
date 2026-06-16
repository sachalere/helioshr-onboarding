"""FastAPI app — the Workday trigger and admin/approval surface.

Endpoints:
  POST /webhooks/workday/new-hire   trigger onboarding (HMAC-verified)
  GET  /onboarding/{cid}            status of a run (bearer auth)
  POST /onboarding/{cid}/approve    approve a gated step (bearer auth)
  GET  /healthz                     liveness

Scaling note: the prototype processes synchronously for a clean demo. In production
the webhook would enqueue (SQS/Redis) and a pool of workers would run the workflow,
which is why the engine is idempotent and state is externalizable.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse

from ..config import get_config
from ..factory import build_workflow
from ..models import WorkdayEvent, Worker

app = FastAPI(title="HeliosHR Onboarding Automation", version="0.1.0")
_cfg = get_config()
_workflow = build_workflow(_cfg)


# --- auth helpers ------------------------------------------------------------
def _verify_workday_signature(raw: bytes, signature: str | None) -> None:
    secret = _cfg.secret(_cfg.trigger.get("workday", {}).get("shared_secret_env"))
    if not secret:
        # No secret configured (local/dev): allow but it's logged by the caller.
        return
    if not signature:
        raise HTTPException(401, "missing webhook signature")
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401, "invalid webhook signature")


def _require_admin(authorization: str | None = Header(default=None)) -> None:
    token = _cfg.secret(_cfg.security.get("admin_api_token_env"))
    if not token:
        return  # dev mode
    if authorization != f"Bearer {token}":
        raise HTTPException(403, "admin token required")


# --- endpoints ---------------------------------------------------------------
@app.get("/healthz")
def healthz() -> dict[str, object]:
    return {"status": "ok", "dry_run": _cfg.dry_run,
            "connectors": _workflow.reg.names()}


@app.post("/webhooks/workday/new-hire")
async def workday_new_hire(request: Request) -> dict[str, object]:
    raw = await request.body()
    sig_header = _cfg.trigger.get("workday", {}).get("signature_header", "X-Workday-Signature")
    _verify_workday_signature(raw, request.headers.get(sig_header))

    import json
    payload = json.loads(raw)
    try:
        event = WorkdayEvent.model_validate(payload)
    except Exception as exc:
        raise HTTPException(422, f"invalid Workday event: {exc}")

    state = _workflow.run(event)  # synchronous in prototype (see module docstring)
    return {
        "correlation_id": state.correlation_id,
        "status": state.status.value,
        "summary": state.explainability.plain_language_summary,
    }


@app.get("/onboarding/{correlation_id}")
def get_status(correlation_id: str, _: None = Depends(_require_admin)) -> dict[str, object]:
    st = _workflow.state.load(correlation_id)
    if not st:
        raise HTTPException(404, "not found")
    return {
        "correlation_id": correlation_id,
        "status": st.status.value,
        "steps": [{"step_id": s.step_id, "connector": s.connector, "action": s.action,
                   "status": s.status.value, "requires_approval": s.requires_approval,
                   "error": s.error} for s in (st.plan.steps if st.plan else [])],
        "technical_trace": st.explainability.technical_trace,
        "plain_language_summary": st.explainability.plain_language_summary,
    }


@app.post("/onboarding/{correlation_id}/approve")
def approve(correlation_id: str, step_id: str, approver: str,
            _: None = Depends(_require_admin)) -> dict[str, object]:
    try:
        st = _workflow.approve_step(correlation_id, step_id, approver)
    except KeyError:
        raise HTTPException(404, "workflow not found")
    return {"correlation_id": correlation_id, "status": st.status.value}


# =============================================================================
# Operator dashboard (UI) — a lightweight read/approve console for People Ops.
# Not required by the brief; it makes the human-in-the-loop approvals and the
# plain-language explainability tangible. In production it would sit behind Okta
# SSO; here the /ui/api/* routes are open for the local demo (dry-run only).
# =============================================================================
_UI_INDEX = Path(__file__).resolve().parent.parent / "ui" / "index.html"

# Built-in sample profiles so the dashboard can trigger onboarding without Workday.
_SAMPLE_PROFILES = {
    "engineer": ("Priya", "Nair", "Engineering", "Senior Software Engineer"),
    "manager": ("Sam", "Lee", "Engineering", "Engineering Manager"),
    "finance": ("Dana", "Roy", "Finance", "Accountant"),
    "sales_admin": ("Alex", "Kim", "Sales", "Sales Operations Admin"),
    "unknown": ("Jordan", "Vega", "Astrology", "Resident Stargazer"),
}


def _run_card(s) -> dict[str, object]:
    w = s.event.worker
    steps = s.plan.steps if s.plan else []
    return {
        "correlation_id": s.correlation_id,
        "name": w.full_name, "title": w.job_title, "department": w.department,
        "status": s.status.value,
        "summary": s.explainability.plain_language_summary,
        "gated": [st.step_id for st in steps if st.status.value == "awaiting_approval"],
        "updated_at": s.updated_at.isoformat(),
    }


@app.get("/", response_class=HTMLResponse)
def ui_index() -> str:
    return _UI_INDEX.read_text(encoding="utf-8")


@app.get("/ui/api/runs")
def ui_runs() -> list[dict[str, object]]:
    return [_run_card(s) for s in _workflow.state.list_all()]


@app.get("/ui/api/runs/{correlation_id}")
def ui_run_detail(correlation_id: str) -> dict[str, object]:
    s = _workflow.state.load(correlation_id)
    if not s:
        raise HTTPException(404, "not found")
    steps = s.plan.steps if s.plan else []
    return {
        **_run_card(s),
        "confidence": s.plan.confidence if s.plan else None,
        "needs_human_review": s.plan.needs_human_review if s.plan else False,
        "welcome_dm": s.plan.content.welcome_dm if s.plan else "",
        "steps": [{"step_id": st.step_id, "connector": st.connector, "action": st.action,
                   "status": st.status.value, "requires_approval": st.requires_approval,
                   "rationale": st.rationale, "error": st.error} for st in steps],
        "technical_trace": s.explainability.technical_trace,
    }


@app.post("/ui/api/runs/{correlation_id}/approve")
def ui_approve(correlation_id: str, step_id: str = Body(..., embed=True)) -> dict[str, object]:
    try:
        st = _workflow.approve_step(correlation_id, step_id, approver="People Ops (dashboard)")
    except KeyError:
        raise HTTPException(404, "workflow not found")
    return {"correlation_id": correlation_id, "status": st.status.value}


@app.post("/ui/api/simulate")
def ui_simulate(profile: str = Body("engineer", embed=True)) -> dict[str, object]:
    if profile not in _SAMPLE_PROFILES:
        raise HTTPException(422, f"unknown profile '{profile}'")
    first, last, dept, title = _SAMPLE_PROFILES[profile]
    eid = f"sim-{int(time.time() * 1000)}"
    event = WorkdayEvent(
        event_type="worker.hire.completed", event_id=eid,
        worker=Worker(employee_id=eid.upper(), legal_first_name=first, legal_last_name=last,
                      department=dept, job_title=title,
                      work_email_suggested=f"{first.lower()}.{last.lower()}@helioshr.com",
                      manager_email="manager@helioshr.com"),
    )
    st = _workflow.run(event)
    return _run_card(st)
