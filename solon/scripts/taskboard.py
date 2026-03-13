#!/usr/bin/env python3
"""Taskboard utilities for tg-main.

Parses memory/tasks.md into structured JSON for patrol/reports.

Design goals:
- Works with current tasks.md format (## [id] Title + bullet fields).
- Tolerant to missing fields.
- Asia/Shanghai time parsing for 'YYYY-MM-DD HH:MM'.

Usage:
  python3 taskboard.py parse --path ./memory/tasks.md
  python3 taskboard.py scan  --path ... --overdue-warn-min 15 --overdue-block-min 30

Exit codes:
  0 ok
  2 parse error
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Dict, List, Optional, Tuple

TZ = ZoneInfo("Asia/Shanghai")

TASK_HEADER_RE = re.compile(r"^##\s+\[(?P<id>[^\]]+)\]\s+(?P<title>.+?)\s*$")
FIELD_RE = re.compile(r"^-\s+\*\*(?P<key>[^*]+)\*\*:\s*(?P<value>.*)\s*$")


def parse_dt(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    if not s:
        return None
    # Common formats seen in tasks.md
    fmts = [
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
    ]
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=TZ)
        except ValueError:
            pass
    # Try ISO 8601
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(TZ)
    except Exception:
        return None


@dataclass
class Task:
    id: str
    title: str
    fields: Dict[str, str]
    section: str = "active"  # active|completed|unknown

    @property
    def status(self) -> str:
        return self.fields.get("Status", "").strip()

    @property
    def requested_at(self) -> Optional[datetime]:
        return parse_dt(self.fields.get("Requested", ""))

    @property
    def updated_at(self) -> Optional[datetime]:
        return parse_dt(self.fields.get("Updated", ""))


def parse_tasks_md(text: str) -> List[Task]:
    tasks: List[Task] = []
    cur: Optional[Task] = None
    cur_section = "unknown"

    lines = text.splitlines()
    for line in lines:
        if line.startswith("# Completed"):
            cur_section = "completed"
            continue
        if line.startswith("# Active"):
            cur_section = "active"
            continue

        m = TASK_HEADER_RE.match(line)
        if m:
            if cur:
                tasks.append(cur)
            cur = Task(id=m.group("id"), title=m.group("title"), fields={}, section=cur_section)
            continue

        if cur:
            fm = FIELD_RE.match(line)
            if fm:
                key = fm.group("key").strip()
                val = fm.group("value").strip()
                cur.fields[key] = val

    if cur:
        tasks.append(cur)
    return tasks


def scan(tasks: List[Task], now: datetime, overdue_warn_min: int, overdue_block_min: int) -> dict:
    def is_trackable(t: Task) -> bool:
        """Whether the task should be monitored for staleness."""
        state = (t.fields.get("State") or "").strip().lower()
        status = t.status

        # Prefer explicit State when present
        if state in {"done", "completed", "cancelled", "canceled"}:
            return False
        if state in {"pending", "assigned", "in_progress", "review", "rework", "blocked"}:
            return state in {"in_progress", "review", "rework", "blocked"}

        # Fallback heuristics on human Status
        if "✅" in status or "完成" in status:
            return False
        if "⏸" in status or "暂停" in status:
            return False
        if "🔄" in status or "进行中" in status:
            return True
        if "⚠" in status or "阻塞" in status:
            return True

        # Default: do not alert on unknown
        return False

    active_all = [t for t in tasks if t.section == "active"]
    active = [t for t in active_all if is_trackable(t)]
    completed = [t for t in tasks if t.section == "completed"]

    def age_min(dt: Optional[datetime]) -> Optional[int]:
        if not dt:
            return None
        return int((now - dt).total_seconds() // 60)

    overdue_warn = []
    overdue_block = []
    unknown_time = []

    for t in active:
        a = age_min(t.updated_at)
        if a is None:
            unknown_time.append(t)
            continue
        if a >= overdue_block_min:
            overdue_block.append((t, a))
        elif a >= overdue_warn_min:
            overdue_warn.append((t, a))

    payload = {
        "now": now.isoformat(),
        "counts": {
            "active": len(active),
            "completed": len(completed),
            "overdue_warn": len(overdue_warn),
            "overdue_block": len(overdue_block),
            "unknown_time": len(unknown_time),
        },
        "overdue": {
            "warn": [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "updated_at": t.fields.get("Updated", ""),
                    "age_min": a,
                }
                for t, a in sorted(overdue_warn, key=lambda x: x[1], reverse=True)
            ],
            "block": [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "updated_at": t.fields.get("Updated", ""),
                    "age_min": a,
                }
                for t, a in sorted(overdue_block, key=lambda x: x[1], reverse=True)
            ],
            "unknown_time": [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "updated_at": t.fields.get("Updated", ""),
                }
                for t in unknown_time
            ],
        },
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "section": t.section,
                "fields": t.fields,
            }
            for t in tasks
        ],
    }
    return payload


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    ap_parse = sub.add_parser("parse")
    ap_parse.add_argument("--path", required=True)

    ap_scan = sub.add_parser("scan")
    ap_scan.add_argument("--path", required=True)
    ap_scan.add_argument("--overdue-warn-min", type=int, default=15)
    ap_scan.add_argument("--overdue-block-min", type=int, default=30)

    args = ap.parse_args()

    try:
        text = open(args.path, "r", encoding="utf-8").read()
    except Exception as e:
        print(json.dumps({"error": f"read_failed: {e}"}, ensure_ascii=False))
        return 2

    try:
        tasks = parse_tasks_md(text)
    except Exception as e:
        print(json.dumps({"error": f"parse_failed: {e}"}, ensure_ascii=False))
        return 2

    now = datetime.now(TZ)

    if args.cmd == "parse":
        print(json.dumps({"now": now.isoformat(), "tasks": [asdict(t) for t in tasks]}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "scan":
        payload = scan(tasks, now, args.overdue_warn_min, args.overdue_block_min)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
