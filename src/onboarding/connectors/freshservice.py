"""FreshService connector — ticketing.

Doubles as the human-in-the-loop fallback: when a step fails or needs manual action,
the workflow opens a FreshService ticket so nothing is silently dropped.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .base import BaseConnector, CapabilityType, ConnectorError, ConnectorResult
from .registry import register_connector


@register_connector
class FreshServiceConnector(BaseConnector):
    NAME = "freshservice"
    CAPABILITY = CapabilityType.ticketing
    SUPPORTED_ACTIONS = {"create_ticket", "add_note"}

    def create_ticket(self, params: dict[str, Any]) -> ConnectorResult:
        subject = params.get("subject")
        if not subject:
            raise ConnectorError("freshservice.create_ticket requires 'subject'",
                                 retryable=False)
        tid = "FS-" + hashlib.sha1(subject.encode()).hexdigest()[:8].upper()
        if self.dry_run:
            return self._ok("create_ticket", external_id=tid,
                            data={"subject": subject,
                                  "priority": params.get("priority", "medium"),
                                  "group": params.get("group", "IT")},
                            message=f"[simulated] FreshService ticket {tid} created")
        return self._call_freshservice(params)

    def add_note(self, params: dict[str, Any]) -> ConnectorResult:
        if self.dry_run:
            return self._ok("add_note", external_id=params.get("ticket_id"),
                            message="[simulated] note added to ticket")
        raise ConnectorError("real FreshService note not configured", retryable=False)

    def _call_freshservice(self, params: dict[str, Any]) -> ConnectorResult:
        import httpx
        domain, key = self.config.get("domain"), self.secret("api_key_env")
        with httpx.Client(timeout=15) as cx:
            r = cx.post(f"https://{domain}/api/v2/tickets", auth=(key, "X"),
                        json={"subject": params["subject"],
                              "description": params.get("description", ""),
                              "priority": 2, "status": 2,
                              "email": params.get("requester_email")})
            if r.status_code == 429:
                raise ConnectorError("FreshService rate limited", retryable=True)
            r.raise_for_status()
            data = r.json()
        return self._ok("create_ticket", external_id=str(data["ticket"]["id"]), data=data)
