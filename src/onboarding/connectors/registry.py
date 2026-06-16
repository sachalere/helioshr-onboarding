"""Connector registry — the plug-in mechanism.

Adapters register themselves with `@register_connector`. `build_registry` instantiates
the ones enabled in config. The rest of the app looks connectors up by name or by
capability type, never by importing a concrete class.
"""
from __future__ import annotations

from typing import Type

from .base import BaseConnector, CapabilityType

_REGISTRY: dict[str, Type[BaseConnector]] = {}


def register_connector(cls: Type[BaseConnector]) -> Type[BaseConnector]:
    """Class decorator: register an adapter under its NAME."""
    if not cls.NAME or cls.NAME == "base":
        raise ValueError(f"{cls.__name__} must set a unique NAME")
    _REGISTRY[cls.NAME] = cls
    return cls


class ConnectorRegistry:
    def __init__(self, connectors: dict[str, BaseConnector]):
        self._by_name = connectors

    def get(self, name: str) -> BaseConnector:
        if name not in self._by_name:
            raise KeyError(f"Connector '{name}' is not enabled/registered")
        return self._by_name[name]

    def has(self, name: str) -> bool:
        return name in self._by_name

    def names(self) -> list[str]:
        return list(self._by_name)

    def by_capability(self, capability: CapabilityType | str) -> list[BaseConnector]:
        cap = CapabilityType(capability) if isinstance(capability, str) else capability
        return [c for c in self._by_name.values() if c.CAPABILITY == cap]

    def all(self) -> list[BaseConnector]:
        return list(self._by_name.values())


def build_registry(connectors_cfg: dict, dry_run: bool = True) -> ConnectorRegistry:
    """Instantiate every enabled connector from config."""
    enabled = connectors_cfg.get("enabled", [])
    built: dict[str, BaseConnector] = {}
    for name in enabled:
        cls = _REGISTRY.get(name)
        if cls is None:
            raise KeyError(
                f"Connector '{name}' is enabled in config but no adapter is registered. "
                f"Available: {sorted(_REGISTRY)}"
            )
        built[name] = cls(config=connectors_cfg.get(name, {}), dry_run=dry_run)
    return ConnectorRegistry(built)
