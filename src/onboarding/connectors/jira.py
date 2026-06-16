"""Jira connector — project management access."""
from __future__ import annotations

from typing import Any

from .base import BaseConnector, CapabilityType, ConnectorError, ConnectorResult
from .registry import register_connector


@register_connector
class JiraConnector(BaseConnector):
    NAME = "jira"
    CAPABILITY = CapabilityType.project_management
    SUPPORTED_ACTIONS = {"create_user", "grant_project_access"}

    def create_user(self, params: dict[str, Any]) -> ConnectorResult:
        email = params.get("email")
        if not email:
            raise ConnectorError("jira.create_user requires 'email'", retryable=False)
        if self.dry_run:
            return self._ok("create_user", external_id=email,
                            data={"emailAddress": email, "products": ["jira-software"]},
                            message=f"[simulated] Jira account invited for {email}")
        return self._call_jira(params)

    def grant_project_access(self, params: dict[str, Any]) -> ConnectorResult:
        projects = params.get("projects", [])
        if self.dry_run:
            return self._ok("grant_project_access", external_id=params.get("email"),
                            data={"projects": projects},
                            message=f"[simulated] granted access to projects {projects}")
        raise ConnectorError("real Jira role grant not configured", retryable=False)

    def _call_jira(self, params: dict[str, Any]) -> ConnectorResult:
        import base64
        import httpx
        base = self.config.get("base_url")
        email, token = self.secret("email_env"), self.secret("api_token_env")
        auth = base64.b64encode(f"{email}:{token}".encode()).decode()
        with httpx.Client(timeout=15) as cx:
            # POST {base}/rest/api/3/user  (Basic auth: email:api_token)
            r = cx.post(f"{base}/rest/api/3/user",
                        headers={"Authorization": f"Basic {auth}"},
                        json={"emailAddress": params["email"], "products": ["jira-software"]})
            if r.status_code == 429:
                raise ConnectorError("Jira rate limited", retryable=True)
            r.raise_for_status()
            data = r.json()
        return self._ok("create_user", external_id=data.get("accountId"), data=data)
