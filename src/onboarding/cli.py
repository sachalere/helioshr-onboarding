"""CLI for demos and testing without HTTP.

  python -m onboarding.cli run examples/workday_event.json
  python -m onboarding.cli status wf-evt_01H8X9ZK2M
"""
from __future__ import annotations

import json
import sys

from .config import get_config
from .factory import build_workflow
from .models import WorkdayEvent


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print(__doc__)
        return 1

    wf = build_workflow(get_config())
    cmd = argv[0]

    if cmd == "run":
        event = WorkdayEvent.model_validate(json.load(open(argv[1], encoding="utf-8")))
        st = wf.run(event)
        print(f"\n=== Onboarding {st.correlation_id} -> {st.status.value} ===\n")
        print("Technical trace:")
        for line in st.explainability.technical_trace:
            print("  -", line)
        print("\nFor the Head of People Ops:")
        print(" ", st.explainability.plain_language_summary)
        return 0

    if cmd == "status":
        st = wf.state.load(argv[1])
        if not st:
            print("not found")
            return 1
        print(json.dumps(json.loads(st.model_dump_json()), indent=2))
        return 0

    print(f"unknown command: {cmd}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
