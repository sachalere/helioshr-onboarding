"""Slack connector — messaging capability.

Note: WhatsApp (future) would be the SAME CapabilityType.messaging, so role templates
that say "notify via messaging" work for either without code changes downstream.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .base import BaseConnector, CapabilityType, ConnectorError, ConnectorResult
from .registry import register_connector


@register_connector
class SlackConnector(BaseConnector):
    NAME = "slack"
    CAPABILITY = CapabilityType.messaging
    SUPPORTED_ACTIONS = {"invite_user", "add_to_channels", "send_dm"}

    def invite_user(self, params: dict[str, Any]) -> ConnectorResult:
        email = params.get("email")
        if not email:
            raise ConnectorError("slack.invite_user requires 'email'", retryable=False)
        uid = "U" + hashlib.sha1(email.encode()).hexdigest()[:9].upper()
        if self.dry_run:
            return self._ok("invite_user", external_id=uid,
                            data={"email": email},
                            message=f"[simulated] Slack invite sent to {email}")
        raise ConnectorError("real Slack invite requires SCIM/admin API + SLACK_BOT_TOKEN",
                             retryable=False)

    def add_to_channels(self, params: dict[str, Any]) -> ConnectorResult:
        channels = params.get("channels", [])
        if self.dry_run:
            return self._ok("add_to_channels", external_id=params.get("user_id"),
                            data={"channels": channels},
                            message=f"[simulated] added to channels {channels}")
        return self._call_slack("conversations.invite", params)

    def send_dm(self, params: dict[str, Any]) -> ConnectorResult:
        if self.dry_run:
            preview = (params.get("text", "")[:60] + "…") if params.get("text") else ""
            return self._ok("send_dm", external_id=params.get("user_id"),
                            data={"text": params.get("text")},
                            message=f"[simulated] welcome DM sent: {preview}")
        return self._call_slack("chat.postMessage", params)

    def _call_slack(self, method: str, params: dict[str, Any]) -> ConnectorResult:
        import httpx
        token = self.secret("bot_token_env")
        with httpx.Client(timeout=15) as cx:
            r = cx.post(f"https://slack.com/api/{method}",
                        headers={"Authorization": f"Bearer {token}"}, json=params)
            data = r.json()
            if not data.get("ok"):
                retryable = data.get("error") in {"ratelimited", "internal_error"}
                raise ConnectorError(f"Slack {method}: {data.get('error')}", retryable=retryable)
        return self._ok(method, data=data)
