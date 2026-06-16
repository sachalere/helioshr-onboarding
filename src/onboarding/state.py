"""Workflow state persistence — makes onboarding runs resumable.

If the process is interrupted mid-provisioning, the workflow is reloaded and resumes
from `current_step_index`. Backend is pluggable (file now; redis/postgres later) via
the `StateStore` protocol — same pattern as connectors, so scaling out doesn't touch
call sites.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from .models import WorkflowState


class StateStore(Protocol):
    def save(self, state: WorkflowState) -> None: ...
    def load(self, correlation_id: str) -> WorkflowState | None: ...
    def list_incomplete(self) -> list[WorkflowState]: ...
    def list_all(self) -> list[WorkflowState]: ...
    def exists(self, correlation_id: str) -> bool: ...


class FileStateStore:
    """JSON-file-per-workflow store. Simple, durable, good enough for the prototype."""

    def __init__(self, path: str = "./data/state"):
        self._dir = Path(path)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _file(self, correlation_id: str) -> Path:
        return self._dir / f"{correlation_id}.json"

    def save(self, state: WorkflowState) -> None:
        state.touch()
        tmp = self._file(state.correlation_id).with_suffix(".tmp")
        tmp.write_text(state.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(self._file(state.correlation_id))  # atomic write

    def load(self, correlation_id: str) -> WorkflowState | None:
        f = self._file(correlation_id)
        if not f.exists():
            return None
        return WorkflowState.model_validate_json(f.read_text(encoding="utf-8"))

    def exists(self, correlation_id: str) -> bool:
        return self._file(correlation_id).exists()

    def list_incomplete(self) -> list[WorkflowState]:
        return [s for s in self.list_all() if not s.is_terminal]

    def list_all(self) -> list[WorkflowState]:
        out: list[WorkflowState] = []
        for f in self._dir.glob("*.json"):
            try:
                out.append(WorkflowState.model_validate_json(f.read_text(encoding="utf-8")))
            except Exception:
                continue
        return sorted(out, key=lambda s: s.updated_at, reverse=True)  # newest first


def build_state_store(state_cfg: dict) -> StateStore:
    """Factory — selects a backend from config."""
    backend = (state_cfg or {}).get("backend", "file")
    if backend == "file":
        return FileStateStore(path=(state_cfg or {}).get("path", "./data/state"))
    raise NotImplementedError(f"State backend '{backend}' not implemented yet")
