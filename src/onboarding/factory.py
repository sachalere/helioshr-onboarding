"""Composition root — wires the workflow engine from config.

Single place where dependencies are constructed, so call sites (API, MCP, CLI) stay
thin and the same wiring is reused everywhere.
"""
from __future__ import annotations

from .agent import OnboardingAgent
from .audit import build_audit_logger
from .config import Config, get_config, load_role_templates
from .connectors import build_registry
from .governance import Governance
from .state import build_state_store
from .workflow import OnboardingWorkflow


def build_workflow(config: Config | None = None) -> OnboardingWorkflow:
    cfg = config or get_config()
    templates = load_role_templates()
    return OnboardingWorkflow(
        config=cfg,
        agent=OnboardingAgent(cfg.llm, templates),
        governance=Governance(cfg.llm.guardrails),
        registry=build_registry(cfg.connectors, dry_run=cfg.dry_run),
        state=build_state_store(cfg.state),
        audit=build_audit_logger(cfg.audit),
    )
