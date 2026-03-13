#!/usr/bin/env python3
"""Extract a single task entry from memory/tasks.md.

Usage:
  python3 taskboard_extract.py --tasks memory/tasks.md --id TASK_ID

Outputs JSON:
  {"found": true, "id":..., "title":..., "fields": {...}}
"""

from __future__ import annotations

import argparse
import json

from taskboard import parse_tasks_md


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--id", required=True)
    args = ap.parse_args()

    text = open(args.tasks, "r", encoding="utf-8").read()
    tasks = parse_tasks_md(text)

    for t in tasks:
        if t.id == args.id:
            print(json.dumps({
                "found": True,
                "id": t.id,
                "title": t.title,
                "section": t.section,
                "fields": t.fields,
            }, ensure_ascii=False, indent=2))
            return 0

    print(json.dumps({"found": False, "id": args.id}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
