"""Append-only audit trail.

Every state-changing action — by the system, the agent, or a human — is recorded as
an immutable JSONL entry. This is the backbone of auditability and governance: who did
what, to whom, when, why, and what changed. Backend is pluggable (file -> postgres/s3).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from .models import Actor


class AuditEvent:
    def __init__(
        self,
        *,
        correlation_id: str,
        actor: Actor,
        action: str,
        target: str,
        outcome: str = "success",
        rationale: str = "",
        before: Any = None,
        after: Any = None,
        metadata: dict[str, Any] | None = None,
    ):
        self.timestamp = datetime.now(timezone.utc).isoformat()
        self.correlation_id = correlation_id
        self.actor = actor.value if isinstance(actor, Actor) else str(actor)
        self.action = action
        self.target = target
        self.outcome = outcome
        self.rationale = rationale
        self.before = before
        self.after = after
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class AuditSink(Protocol):
    def write(self, event: AuditEvent) -> None: ...
    def query(self, correlation_id: str) -> list[dict[str, Any]]: ...


class FileAuditSink:
    """One append-only JSONL file per day; queryable by correlation_id."""

    def __init__(self, path: str = "./data/audit"):
        self._dir = Path(path)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _file(self) -> Path:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return self._dir / f"audit-{day}.jsonl"

    def write(self, event: AuditEvent) -> None:
        with self._file().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.to_dict()) + "\n")

    def query(self, correlation_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for f in sorted(self._dir.glob("audit-*.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("correlation_id") == correlation_id:
                    out.append(rec)
        return out


class AuditLogger:
    """Thin convenience wrapper over a sink."""

    def __init__(self, sink: AuditSink):
        self._sink = sink

    def record(self, **kwargs: Any) -> None:
        self._sink.write(AuditEvent(**kwargs))

    def history(self, correlation_id: str) -> list[dict[str, Any]]:
        return self._sink.query(correlation_id)


def build_audit_logger(audit_cfg: dict) -> AuditLogger:
    backend = (audit_cfg or {}).get("backend", "file")
    if backend == "file":
        return AuditLogger(FileAuditSink(path=(audit_cfg or {}).get("path", "./data/audit")))
    raise NotImplementedError(f"Audit backend '{backend}' not implemented yet")
