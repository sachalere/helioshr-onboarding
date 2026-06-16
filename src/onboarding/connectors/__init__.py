"""Pluggable connectors. Import side-effects register each adapter."""
from .base import BaseConnector, ConnectorResult, CapabilityType
from .registry import ConnectorRegistry, register_connector, build_registry

# Importing the modules triggers @register_connector decorators.
from . import okta, slack, google_workspace, jira, freshservice  # noqa: F401,E402

__all__ = [
    "BaseConnector",
    "ConnectorResult",
    "CapabilityType",
    "ConnectorRegistry",
    "register_connector",
    "build_registry",
]
