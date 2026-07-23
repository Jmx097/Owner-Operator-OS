#!/usr/bin/env python3
"""Render a local, read-only Founder Cockpit briefing."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COCKPIT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COCKPIT_ROOT))

from src.snapshot import build_snapshot  # noqa: E402


def render_text(snapshot: dict) -> str:
    lines = [f"Founder Cockpit brief — asOf {snapshot['asOf']}", "", "Top founder actions:"]
    actions = snapshot["topFounderActions"]
    if actions:
        for action in actions:
            freshness = action["sourceFreshness"]
            lines.append(f"{action['rank']}. [{action['state']}] {action['title']} — {action['summary']} (source: {freshness['source']}; {freshness['state']})")
    else:
        lines.append("No action is asserted from the available evidence.")
    lines.extend(["", "Station health:"])
    for health in snapshot["stationHealth"]:
        lines.append(f"- {health['name']}: {health['state']} — {health['summary']}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a deterministic, local Founder Cockpit snapshot.")
    parser.add_argument("--root", required=True, type=Path, help="Plinko AI OS root; read only")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args()
    snapshot = build_snapshot(args.root)
    if args.format == "json":
        print(json.dumps(snapshot, sort_keys=True, separators=(",", ":")))
    else:
        print(render_text(snapshot))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
