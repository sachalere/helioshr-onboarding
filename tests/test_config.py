"""Config loader: YAML parsing, env interpolation, secret resolution."""
from __future__ import annotations

from onboarding.config import load_config, load_role_templates


def test_loads_main_sections():
    c = load_config()
    assert c.app["name"] == "helios-onboarding"
    assert c.llm.model
    assert c.llm.guardrails.forbidden_actions
    assert "okta" in c.enabled_connectors()


def test_dry_run_default_true():
    assert load_config().dry_run is True


def test_env_interpolation(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    c = load_config()
    assert c.app["log_level"] == "DEBUG"


def test_dry_run_env_override_coerced_to_bool(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    assert load_config().dry_run is False


def test_secret_resolves_by_env_name(monkeypatch):
    monkeypatch.setenv("OKTA_API_TOKEN", "secret-123")
    c = load_config()
    assert c.secret("OKTA_API_TOKEN") == "secret-123"
    assert c.secret(None) is None
    assert c.secret("DOES_NOT_EXIST") is None


def test_connector_config_lookup():
    c = load_config()
    assert c.connector_config("slack")["type"] == "messaging"
    assert c.connector_config("nonexistent") == {}


def test_role_templates_structure():
    t = load_role_templates()
    assert "defaults" in t and "departments" in t
    assert "engineering" in t["departments"]
    assert "unknown_department" in t
