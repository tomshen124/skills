#!/usr/bin/env python3
"""Compute patrol notifications for tg-main taskboard.

This script is intentionally side-effect-light:
- Reads tasks.md
- Computes overdue tasks
- Maintains a small state file for notification dedupe
- Prints JSON describing whether to notify and what to say

It does NOT send messages itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from taskboard import parse_tasks_md, scan

TZ = ZoneInfo("Asia/Shanghai")


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def load_state(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception:
        return {}


def save_state(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--warn-min", type=int, default=15)
    ap.add_argument("--block-min", type=int, default=30)
    ap.add_argument("--cooldown-min", type=int, default=30, help="dedupe window")
    args = ap.parse_args()

    now = datetime.now(TZ)

    try:
        text = open(args.tasks, "r", encoding="utf-8").read()
    except Exception as e:
        print(json.dumps({"action": "error", "error": f"read_failed: {e}"}, ensure_ascii=False))
        return 2

    tasks = parse_tasks_md(text)
    report = scan(tasks, now, args.warn_min, args.block_min)

    block = report["overdue"]["block"]
    warn = report["overdue"]["warn"]

    if not block and not warn:
        print(json.dumps({"action": "silent", "reason": "no_overdue", "report": report["counts"]}, ensure_ascii=False))
        return 0

    # digest based on overdue IDs (stable)
    digest_src = json.dumps({
        "block": [t["id"] for t in block],
        "warn": [t["id"] for t in warn],
    }, ensure_ascii=False, sort_keys=True)
    digest = sha1(digest_src)

    st = load_state(args.state)
    last_digest = st.get("digest")
    last_sent_iso = st.get("last_sent")
    last_sent = None
    if last_sent_iso:
        try:
            last_sent = datetime.fromisoformat(last_sent_iso)
            if last_sent.tzinfo is None:
                last_sent = last_sent.replace(tzinfo=TZ)
            else:
                last_sent = last_sent.astimezone(TZ)
        except Exception:
            last_sent = None

    cooldown_ok = True
    if last_sent is not None:
        mins = (now - last_sent).total_seconds() / 60
        if mins < args.cooldown_min:
            cooldown_ok = False

    if digest == last_digest and not cooldown_ok:
        print(json.dumps({"action": "silent", "reason": "dedup_cooldown", "digest": digest}, ensure_ascii=False))
        return 0

    # Build a short, status-only message (no internal ids)
    top = (block or warn)[:3]
    lines = []
    if block:
        lines.append(f"🛡️ Patrol：发现 {len(block)} 个可能卡住任务（>{args.block_min}min 无更新）")
    else:
        lines.append(f"🛡️ Patrol：发现 {len(warn)} 个需要关注任务（>{args.warn_min}min 无更新）")

    for t in top:
        age = t.get("age_min")
        age_s = f"{age}m" if age is not None else "?"
        lines.append(f"- {t.get('title','(untitled)')}（{age_s}）")

    msg = "\n".join(lines)

    st = {"digest": digest, "last_sent": now.isoformat()}
    save_state(args.state, st)

    print(json.dumps({
        "action": "notify",
        "digest": digest,
        "message": msg,
        "counts": report["counts"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
