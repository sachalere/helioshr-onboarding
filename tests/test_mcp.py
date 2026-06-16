"""MCP server: builds, and exposes only governed/whitelisted tools."""
from __future__ import annotations

import pytest

from onboarding.config import load_config
from onboarding.mcp import server as mcp_server


@pytest.mark.skipif(mcp_server.FastMCP is None, reason="mcp SDK not installed")
def test_server_builds():
    assert mcp_server.build_server() is not None


def test_config_whitelists_safe_tools_and_blocks_dangerous():
    mcp = load_config().mcp
    exposed = set(mcp["exposed_tools"])
    blocked = set(mcp["blocked_tools"])
    assert "provision_user" in exposed
    assert "deprovision_user" in blocked
    assert exposed.isdisjoint(blocked)         # nothing both exposed and blocked


@pytest.mark.skipif(mcp_server.FastMCP is None, reason="mcp SDK not installed")
def test_only_exposed_tools_registered():
    server = mcp_server.build_server()
    # best-effort introspection across SDK versions
    names = None
    for attr in ("_tool_manager",):
        mgr = getattr(server, attr, None)
        if mgr is not None:
            tools = getattr(mgr, "list_tools", lambda: [])()
            names = {getattr(t, "name", None) for t in tools}
    if names is None:
        pytest.skip("cannot introspect FastMCP tool registry on this version")
    assert "provision_user" in names
    assert "deprovision_user" not in names     # blocked tool never registered
