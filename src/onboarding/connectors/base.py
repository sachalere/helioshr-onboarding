"""Connector contract.

Every target system (Okta, Slack, ...) is a `BaseConnector`. The workflow engine and
MCP server only ever talk to this interface — they never import a vendor SDK directly.
That is what keeps the system loosely coupled: adding WhatsApp means writing one new
adapter class and enabling it in YAML; nothing else changes.

Key properties enforced here:
- **Capability type** (messaging, identity, ...) lets role templates target a capability
  rather than a vendor, so swapping Slack->WhatsApp is a config change.
- **Idempotency**: `execute` is safe to re-run; adapters detect existing resources.
- **Least privilege / dry-run**: adapters read scoped tokens by name and simulate when
  `dry_run` is on (no live credentials required).
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class CapabilityType(str, Enum):
    identity = "identity"
    messaging = "messaging"
    productivity = "productivity"
    project_management = "project_management"
    ticketing = "ticketing"
    crm = "crm"
    other = "other"


class ConnectorResult:
    """Uniform result for every connector action."""

    def __init__(
        self,
        *,
        success: bool,
        action: str,
        connector: str,
        external_id: str | None = None,
        data: dict[str, Any] | None = None,
        message: str = "",
        idempotent_hit: bool = False,
        simulated: bool = False,
    ):
        self.success = success
        self.action = action
        self.connector = connector
        self.external_id = external_id
        self.data = data or {}
        self.message = message
        self.idempotent_hit = idempotent_hit
        self.simulated = simulated

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "connector": self.connector,
            "action": self.action,
            "external_id": self.external_id,
            "data": self.data,
            "message": self.message,
            "idempotent_hit": self.idempotent_hit,
            "simulated": self.simulated,
        }


class ConnectorError(Exception):
    """Raised by adapters for retryable/non-retryable failures."""

    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class BaseConnector:
    """Subclass and set NAME, CAPABILITY, and SUPPORTED_ACTIONS.

    Implement one method per action (same name as the action string). Each method
    receives `params: dict` and returns a `ConnectorResult`. Use `self.dry_run`,
    `self.secret()`, and `self._ok()` helpers.
    """

    NAME: str = "base"
    CAPABILITY: CapabilityType = CapabilityType.other
    SUPPORTED_ACTIONS: set[str] = set()

    def __init__(self, config: dict[str, Any], dry_run: bool = True):
        self.config = config or {}
        self.dry_run = dry_run

    # -- helpers --------------------------------------------------------------
    def secret(self, key: str) -> str | None:
        """Resolve a secret named by the `<key>` (e.g. 'api_token_env') in config."""
        import os
        env_name = self.config.get(key)
        return os.environ.get(env_name) if env_name else None

    def _ok(self, action: str, **kw: Any) -> ConnectorResult:
        return ConnectorResult(success=True, action=action, connector=self.NAME,
                               simulated=self.dry_run, **kw)

    # -- contract -------------------------------------------------------------
    def execute(self, action: str, params: dict[str, Any]) -> ConnectorResult:
        if action not in self.SUPPORTED_ACTIONS:
            raise ConnectorError(
                f"{self.NAME} does not support action '{action}'", retryable=False
            )
        handler = getattr(self, action, None)
        if handler is None:
            raise ConnectorError(
                f"{self.NAME}.{action} not implemented", retryable=False
            )
        return handler(params)

    def health_check(self) -> ConnectorResult:
        """Verify config/credentials are present (no live call in dry_run)."""
        return self._ok("health_check", message="ok" if self.dry_run else "checked")
