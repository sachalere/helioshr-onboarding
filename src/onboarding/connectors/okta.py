"""Okta connector — identity & access provisioning.

Real path uses the Okta Users + Groups API. In dry_run it simulates deterministic
results so the whole workflow is exercisable without credentials.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .base import BaseConnector, CapabilityType, ConnectorError, ConnectorResult
from .registry import register_connector


def _deterministic_id(prefix: str, *parts: str) -> str:
    h = hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]
    return f"{prefix}{h}"


@register_connector
class OktaConnector(BaseConnector):
    NAME = "okta"
    CAPABILITY = CapabilityType.identity
    SUPPORTED_ACTIONS = {"create_user", "add_to_groups", "activate_user"}

    def create_user(self, params: dict[str, Any]) -> ConnectorResult:
        email = params.get("email")
        if not email:
            raise ConnectorError("okta.create_user requires 'email'", retryable=False)
        user_id = _deterministic_id("00u", email)  # deterministic => idempotent
        if self.dry_run:
            return self._ok(
                "create_user", external_id=user_id,
                data={"email": email, "status": "STAGED",
                      "first_name": params.get("first_name"),
                      "last_name": params.get("last_name")},
                message=f"[simulated] Okta user staged for {email}",
            )
        # --- real path (requires OKTA_BASE_URL + OKTA_API_TOKEN) -------------
        return self._call_okta_create_user(params)

    def add_to_groups(self, params: dict[str, Any]) -> ConnectorResult:
        groups = params.get("groups", [])
        user_id = params.get("user_id")
        if not user_id:
            raise ConnectorError("okta.add_to_groups requires 'user_id'", retryable=False)
        if self.dry_run:
            return self._ok(
                "add_to_groups", external_id=user_id,
                data={"groups_added": groups},
                message=f"[simulated] added {user_id} to {groups}",
            )
        return self._call_okta_add_groups(params)

    def activate_user(self, params: dict[str, Any]) -> ConnectorResult:
        user_id = params.get("user_id")
        if self.dry_run:
            return self._ok("activate_user", external_id=user_id,
                            data={"status": "ACTIVE"},
                            message=f"[simulated] activated {user_id} (welcome email sent)")
        raise ConnectorError("real Okta activate not configured", retryable=False)

    # --- real API sketches (not executed in dry_run) ------------------------
    def _call_okta_create_user(self, params: dict[str, Any]) -> ConnectorResult:
        import httpx
        base, token = self.config.get("base_url"), self.secret("api_token_env")
        # POST {base}/api/v1/users?activate=false  Authorization: SSWS {token}
        body = {"profile": {"firstName": params["first_name"],
                            "lastName": params["last_name"],
                            "email": params["email"], "login": params["email"]}}
        with httpx.Client(timeout=15) as cx:
            r = cx.post(f"{base}/api/v1/users", params={"activate": "false"},
                        headers={"Authorization": f"SSWS {token}"}, json=body)
            if r.status_code == 429:
                raise ConnectorError("Okta rate limited", retryable=True)
            r.raise_for_status()
            data = r.json()
        return self._ok("create_user", external_id=data["id"], data=data)

    def _call_okta_add_groups(self, params: dict[str, Any]) -> ConnectorResult:
        import httpx
        base, token = self.config.get("base_url"), self.secret("api_token_env")
        with httpx.Client(timeout=15) as cx:
            for gid in params["groups"]:
                # PUT {base}/api/v1/groups/{gid}/users/{user_id}
                cx.put(f"{base}/api/v1/groups/{gid}/users/{params['user_id']}",
                       headers={"Authorization": f"SSWS {token}"}).raise_for_status()
        return self._ok("add_to_groups", external_id=params["user_id"],
                        data={"groups_added": params["groups"]})
