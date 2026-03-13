#!/usr/bin/env python3
"""Compute tasks ready for review.

Selects tasks from memory/tasks.md that are explicitly marked:
- **AutoRun**: true
- **State**: review

Outputs JSON with 'to_review'.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from taskboard import parse_tasks_md

TZ = ZoneInfo("Asia/Shanghai")


def to_bool(v: str) -> bool:
    v = (v or "").strip().lower()
    return v in {"true", "1", "yes", "y", "on"}


def norm(s: str) -> str:
    return (s or "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--max", type=int, default=1)
    args = ap.parse_args()

    now = datetime.now(TZ)
    text = open(args.tasks, "r", encoding="utf-8").read()
    tasks = parse_tasks_md(text)

    to_review = []
    for t in tasks:
        if t.section != "active":
            continue
        f = t.fields
        if not to_bool(f.get("AutoRun", "")):
            continue
        state = norm(f.get("State", "")).lower()
        if state != "review":
            continue
        to_review.append({
            "id": t.id,
            "title": t.title,
            "priority": norm(f.get("Priority", "")) or "P1",
            "artifacts": norm(f.get("Artifacts", "")),
        })

    out = {
        "now": now.isoformat(),
        "to_review": to_review[: args.max],
        "count": len(to_review),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
