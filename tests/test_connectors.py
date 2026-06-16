"""Connector framework: registry, capability lookup, adapters, contract."""
from __future__ import annotations

import pytest

from onboarding.config import load_config
from onboarding.connectors import build_registry, CapabilityType
from onboarding.connectors.base import BaseConnector, ConnectorError
from onboarding.connectors.registry import register_connector


@pytest.fixture
def registry():
    return build_registry(load_config().connectors, dry_run=True)


def test_registry_builds_enabled(registry):
    assert set(registry.names()) == {
        "okta", "slack", "google_workspace", "jira", "freshservice"}


def test_get_has_names(registry):
    assert registry.has("okta") is True
    assert registry.has("teams") is False
    assert registry.get("okta").NAME == "okta"
    with pytest.raises(KeyError):
        registry.get("teams")


def test_capability_lookup(registry):
    assert [c.NAME for c in registry.by_capability(CapabilityType.messaging)] == ["slack"]
    assert [c.NAME for c in registry.by_capability("identity")] == ["okta"]


def test_build_registry_unknown_connector_raises():
    cfg = {"enabled": ["ghost"], "ghost": {}}
    with pytest.raises(KeyError):
        build_registry(cfg, dry_run=True)


def test_okta_create_user_simulated_and_idempotent(registry):
    params = {"email": "a@h.com", "first_name": "A", "last_name": "B"}
    r1 = registry.get("okta").execute("create_user", params)
    r2 = registry.get("okta").execute("create_user", params)
    assert r1.success and r1.simulated
    assert r1.external_id == r2.external_id          # deterministic => idempotent


def test_slack_and_freshservice_dry_run(registry):
    s = registry.get("slack").execute("send_dm", {"user_id": "U1", "text": "hi"})
    assert s.success and "simulated" in s.message
    fs = registry.get("freshservice").execute("create_ticket", {"subject": "x"})
    assert fs.success and fs.external_id.startswith("FS-")


def test_unsupported_action_raises_non_retryable(registry):
    with pytest.raises(ConnectorError) as ei:
        registry.get("okta").execute("nuke", {})
    assert ei.value.retryable is False


def test_missing_required_param_raises(registry):
    with pytest.raises(ConnectorError):
        registry.get("okta").execute("create_user", {})  # no email


def test_health_check(registry):
    assert registry.get("jira").health_check().success is True


def test_register_connector_rejects_base_name():
    with pytest.raises(ValueError):
        @register_connector
        class Bad(BaseConnector):
            NAME = "base"
