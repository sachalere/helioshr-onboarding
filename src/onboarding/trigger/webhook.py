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
import os

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from ..config import get_config
from ..factory import build_workflow
from ..models import WorkdayEvent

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
