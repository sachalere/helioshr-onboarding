"""Configuration loader.

Loads YAML, interpolates ${VAR:-default} from the environment, and exposes a typed
view of the main sections. Connector blocks stay as dicts so new connectors need no
code change here — they're just new YAML entries (Open/Closed principle).

Secrets are never in YAML: config holds the *name* of the env var (e.g. `api_token_env`),
and `Config.secret(name)` resolves the actual value at call time.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

_ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)(?::-(.*?))?\}")


def _interpolate(value: Any) -> Any:
    """Recursively replace ${VAR:-default} with env values."""
    if isinstance(value, str):
        def repl(m: re.Match[str]) -> str:
            var, default = m.group(1), m.group(2)
            return os.environ.get(var, default if default is not None else "")
        return _ENV_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value


def _coerce_bool(value: Any) -> Any:
    """YAML interpolation yields strings; normalise common booleans."""
    if isinstance(value, str) and value.lower() in {"true", "false"}:
        return value.lower() == "true"
    return value


# --- Typed views over the key sections (rest stays as dicts) -----------------
class GuardrailConfig(BaseModel):
    max_tool_calls_per_run: int = 25
    max_decisions_per_run: int = 50
    require_human_approval_for: list[str] = []
    forbidden_actions: list[str] = []
    confidence_escalation_threshold: float = 0.7


class LLMConfig(BaseModel):
    provider: str = "anthropic"
    model: str = "claude-opus-4-8"
    api_key_env: str = "ANTHROPIC_API_KEY"
    max_tokens: int = 4096
    temperature: float = 0.2
    timeout_seconds: int = 60
    max_retries: int = 2
    context: dict[str, Any] = {}
    guardrails: GuardrailConfig = GuardrailConfig()


class RetryConfig(BaseModel):
    max_attempts: int = 3
    backoff_base_seconds: float = 2
    backoff_max_seconds: float = 60
    jitter: bool = True


class WorkflowConfig(BaseModel):
    idempotency: bool = True
    timeout_seconds: int = 900
    retries: RetryConfig = RetryConfig()
    on_failure: str = "open_ticket"
    dual_explainability: bool = True


class Config:
    """Top-level config accessor."""

    def __init__(self, raw: dict[str, Any]):
        self._raw = raw
        self.app: dict[str, Any] = raw.get("app", {})
        self.server: dict[str, Any] = raw.get("server", {})
        self.trigger: dict[str, Any] = raw.get("trigger", {})
        self.llm = LLMConfig(**raw.get("llm", {}))
        self.workflow = WorkflowConfig(**raw.get("workflow", {}))
        self.state: dict[str, Any] = raw.get("state", {})
        self.audit: dict[str, Any] = raw.get("audit", {})
        self.security: dict[str, Any] = raw.get("security", {})
        self.mcp: dict[str, Any] = raw.get("mcp", {})
        self.connectors: dict[str, Any] = raw.get("connectors", {})

    @property
    def dry_run(self) -> bool:
        return bool(_coerce_bool(self.app.get("dry_run", True)))

    def connector_config(self, name: str) -> dict[str, Any]:
        return self.connectors.get(name, {})

    def enabled_connectors(self) -> list[str]:
        return list(self.connectors.get("enabled", []))

    @staticmethod
    def secret(env_name: str | None) -> str | None:
        """Resolve a secret by the env-var name stored in config."""
        if not env_name:
            return None
        return os.environ.get(env_name)

    @property
    def raw(self) -> dict[str, Any]:
        return self._raw


def load_config(path: str | Path | None = None) -> Config:
    cfg_path = Path(path or os.environ.get("CONFIG_PATH", "config/config.yaml"))
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    raw = _interpolate(raw)
    # normalise top-level booleans that came from interpolation
    if "app" in raw and "dry_run" in raw["app"]:
        raw["app"]["dry_run"] = _coerce_bool(raw["app"]["dry_run"])
    return Config(raw)


def load_role_templates(path: str | Path | None = None) -> dict[str, Any]:
    tpl_path = Path(path or os.environ.get("ROLE_TEMPLATES_PATH", "config/role_templates.yaml"))
    return yaml.safe_load(tpl_path.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def get_config() -> Config:
    return load_config()
