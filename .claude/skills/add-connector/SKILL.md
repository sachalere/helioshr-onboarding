---
name: add-connector
description: Scaffold and register a new target-system connector (e.g. WhatsApp, NetSuite, GitHub) for the HeliosHR onboarding automation. Use when adding a new system to provision, or a new messaging/identity/etc. integration.
---

# Add a connector

Connectors are the plug-in points. Adding one must NOT require changes to the workflow
engine, agent, or MCP server — only a new adapter file, a registry import, and YAML.

## Steps

1. **Create the adapter** `src/onboarding/connectors/<name>.py`:
   - Subclass `BaseConnector`; set `NAME`, `CAPABILITY` (reuse an existing
     `CapabilityType` when possible — e.g. WhatsApp = `messaging`), and `SUPPORTED_ACTIONS`.
   - Implement one method per action (named exactly as the action string), each returning
     a `ConnectorResult`. Branch on `self.dry_run`: simulate deterministically when true,
     real API call when false. Resolve secrets via `self.secret("<key>_env")`.
   - Raise `ConnectorError(msg, retryable=...)` so the engine/agent can decide remediation.
   - Make actions **idempotent** (deterministic external ids or existence checks).
   - Decorate the class with `@register_connector`.

2. **Register the import** in `src/onboarding/connectors/__init__.py` (add to the
   side-effect import line so the decorator runs).

3. **Configure** in `config/config.yaml` under `connectors:`:
   - Add a block with `type`, `*_env` secret names, and `required_scopes` (least privilege).
   - Add the name to `connectors.enabled`.

4. **Wire into access policy** (optional) in `config/role_templates.yaml` if the connector
   grants role-based access.

5. **Test**: add a case to `tests/test_onboarding.py` (registry build + a dry-run action +
   idempotency). Run `DRY_RUN=true python -m pytest -q`.

## Guardrails
- Never put secrets in YAML — only the env-var NAME.
- Mark sensitive actions so governance gates them (sensitivity/requires_approval, or a
  forbidden-action entry in `config.yaml`).
- Keep the adapter dependency-light; import vendor SDKs lazily inside the real-path methods.

## Reference
Mirror `src/onboarding/connectors/slack.py` (messaging) or `okta.py` (identity with
real httpx call sketch).
