"""MCP server — secure, governed access to the onboarding workflow for AI tooling.

Why an MCP server: other AI clients (a Claude desktop agent, an internal copilot, an
IT chatops bot) can drive onboarding through a *typed, audited, least-privilege* tool
surface instead of being handed raw Okta/Slack/Google credentials.

Security model:
- Every tool routes through the SAME workflow + governance as the automated path, so the
  MCP layer cannot bypass guardrails, approval gates, or the audit log.
- Only tools in `config.mcp.exposed_tools` are registered; `blocked_tools` never are.
- HTTP transport requires a bearer token (config.mcp.auth); stdio relies on process
  isolation (the client launches the server as a subprocess).
- Mutating tools (provision_user) still produce approval tickets for sensitive access —
  the AI client cannot self-approve.

Run:  python -m onboarding.mcp.server         # stdio (default)
"""
from __future__ import annotations

import json
from typing import Any

from ..audit import build_audit_logger
from ..config import get_config, load_role_templates
from ..factory import build_workflow
from ..models import WorkdayEvent, Worker

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # allow import without the SDK installed (docs/tests)
    FastMCP = None  # type: ignore


def build_server():
    if FastMCP is None:
        raise RuntimeError("Install the 'mcp' package to run the MCP server")

    cfg = get_config()
    templates = load_role_templates()
    workflow = build_workflow(cfg)
    audit = build_audit_logger(cfg.audit)
    exposed = set(cfg.mcp.get("exposed_tools", []))
    blocked = set(cfg.mcp.get("blocked_tools", []))

    mcp = FastMCP("helios-onboarding")

    def _exposed(name: str) -> bool:
        return name in exposed and name not in blocked

    if _exposed("get_role_template"):
        @mcp.tool()
        def get_role_template(department: str) -> dict[str, Any]:
            """Return the role-based access template for a department (read-only)."""
            depts = templates.get("departments", {})
            key = department.strip().lower().replace(" ", "_")
            return {"department": department,
                    "template": depts.get(key, templates.get("unknown_department")),
                    "found": key in depts}

    if _exposed("plan_provisioning"):
        @mcp.tool()
        def plan_provisioning(worker: dict[str, Any]) -> dict[str, Any]:
            """Dry-plan onboarding for a worker WITHOUT executing. Returns the agent's
            proposed access, rationale, confidence, and whether human review is needed."""
            w = Worker.model_validate(worker)
            plan = workflow.gov.screen_plan(workflow.agent.build_plan(w))
            return json.loads(plan.model_dump_json())

    if _exposed("provision_user"):
        @mcp.tool()
        def provision_user(event: dict[str, Any]) -> dict[str, Any]:
            """Run the full onboarding workflow for a Workday new-hire event. Governed:
            sensitive access still requires human approval (cannot be self-approved)."""
            ev = WorkdayEvent.model_validate(event)
            state = workflow.run(ev)
            return {"correlation_id": state.correlation_id, "status": state.status.value,
                    "summary": state.explainability.plain_language_summary}

    if _exposed("get_onboarding_status"):
        @mcp.tool()
        def get_onboarding_status(correlation_id: str) -> dict[str, Any]:
            """Get the current status and step results of an onboarding run."""
            st = workflow.state.load(correlation_id)
            if not st:
                return {"found": False, "correlation_id": correlation_id}
            return {"found": True, "status": st.status.value,
                    "steps": [{"step_id": s.step_id, "status": s.status.value,
                               "connector": s.connector, "action": s.action}
                              for s in (st.plan.steps if st.plan else [])],
                    "plain_language_summary": st.explainability.plain_language_summary}

    if _exposed("list_audit_events"):
        @mcp.tool()
        def list_audit_events(correlation_id: str) -> list[dict[str, Any]]:
            """Return the immutable audit trail for an onboarding run."""
            return audit.history(correlation_id)

    return mcp


def main() -> None:
    transport = get_config().mcp.get("transport", "stdio")
    build_server().run(transport=transport)


if __name__ == "__main__":
    main()
