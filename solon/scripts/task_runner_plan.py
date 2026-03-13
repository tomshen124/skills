#!/usr/bin/env python3
"""Compute runnable tasks for the Task Runner.

Selects tasks from memory/tasks.md that are explicitly marked:
- **AutoRun**: true
- **State**: pending | rework
- **NeedUser**: not true

Outputs JSON:
{
  "now": "...",
  "runnable": [ {"id","title","state","attempts","priority"...} ],
  "in_progress": N,
  "max_parallel": K,
  "to_start": [ ... ]
}

This script is side-effect free.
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
    ap.add_argument("--max-parallel", type=int, default=2)
    ap.add_argument("--agent-id", default="", help="Current agent ID (main/tg-main)")
    ap.add_argument("--owner-filter", action="store_true", help="Only run tasks where OwnerAgent matches agent-id")
    args = ap.parse_args()

    now = datetime.now(TZ)
    text = open(args.tasks, "r", encoding="utf-8").read()
    tasks = parse_tasks_md(text)

    runnable = []
    in_progress = 0

    pri_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

    for t in tasks:
        if t.section != "active":
            continue
        fields = t.fields
        autorun = to_bool(fields.get("AutoRun", ""))
        if not autorun:
            continue

        # OwnerAgent filter
        if args.owner_filter and args.agent_id:
            owner = fields.get("OwnerAgent", "")
            if owner and owner != args.agent_id:
                continue

        state = norm(fields.get("State", "")).lower() or ""
        need_user = to_bool(fields.get("NeedUser", ""))

        # treat human status fallbacks
        status = norm(fields.get("Status", ""))
        if not state:
            if "🔄" in status or "进行中" in status:
                state = "in_progress"
            elif "⏸" in status or "暂停" in status:
                state = "pending"

        if state in {"in_progress", "review"}:
            in_progress += 1
            continue

        if need_user:
            continue

        if state not in {"pending", "rework"}:
            continue

        attempts = 0
        try:
            attempts = int((fields.get("Attempts", "0") or "0").strip())
        except Exception:
            attempts = 0

        pr = norm(fields.get("Priority", "")) or "P1"
        upd = fields.get("Updated", "")
        runnable.append({
            "id": t.id,
            "title": t.title,
            "state": state,
            "attempts": attempts,
            "priority": pr,
            "updated": upd,
            "_pri": pri_order.get(pr, 9),
        })

    # Sort: Priority asc (P0 first), then Updated asc (older first)
    def key(x: dict):
        # Empty Updated means "new/unknown"; treat as oldest so it can be picked sooner.
        u = x.get("updated") or "0000-00-00 00:00"
        return (x.get("_pri", 9), u)

    runnable.sort(key=key)

    slots = max(0, args.max_parallel - in_progress)
    to_start = runnable[:slots]

    out = {
        "now": now.isoformat(),
        "in_progress": in_progress,
        "max_parallel": args.max_parallel,
        "runnable": runnable,
        "to_start": to_start,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
