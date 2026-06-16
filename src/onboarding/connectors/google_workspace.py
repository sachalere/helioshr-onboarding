"""Google Workspace connector — productivity (mailbox / directory user)."""
from __future__ import annotations

from typing import Any

from .base import BaseConnector, CapabilityType, ConnectorError, ConnectorResult
from .registry import register_connector


@register_connector
class GoogleWorkspaceConnector(BaseConnector):
    NAME = "google_workspace"
    CAPABILITY = CapabilityType.productivity
    SUPPORTED_ACTIONS = {"create_user", "add_to_org_unit", "add_to_groups"}

    def create_user(self, params: dict[str, Any]) -> ConnectorResult:
        email = params.get("email")
        if not email:
            raise ConnectorError("gws.create_user requires 'email'", retryable=False)
        if self.dry_run:
            return self._ok("create_user", external_id=email,
                            data={"primaryEmail": email,
                                  "orgUnitPath": params.get("org_unit", "/Employees"),
                                  "changePasswordAtNextLogin": True},
                            message=f"[simulated] Google mailbox created for {email}")
        return self._call_directory("insert", params)

    def add_to_org_unit(self, params: dict[str, Any]) -> ConnectorResult:
        if self.dry_run:
            return self._ok("add_to_org_unit", external_id=params.get("email"),
                            data={"orgUnitPath": params.get("org_unit")},
                            message=f"[simulated] moved to OU {params.get('org_unit')}")
        return self._call_directory("update", params)

    def add_to_groups(self, params: dict[str, Any]) -> ConnectorResult:
        if self.dry_run:
            return self._ok("add_to_groups", external_id=params.get("email"),
                            data={"groups": params.get("groups", [])},
                            message=f"[simulated] added to groups {params.get('groups')}")
        raise ConnectorError("real GWS group add not configured", retryable=False)

    def _call_directory(self, op: str, params: dict[str, Any]) -> ConnectorResult:
        # Real impl: google-api-python-client Admin SDK Directory API with a
        # domain-wide-delegated service account (GWS_SERVICE_ACCOUNT_JSON) impersonating
        # GWS_DELEGATED_ADMIN. Scopes: admin.directory.user.
        raise ConnectorError(f"GWS '{op}' requires Admin SDK service account", retryable=False)
