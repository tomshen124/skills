#!/usr/bin/env python3
"""Queue Watch (status-only)

Detects significant queue changes in memory/tasks.md and emits a short message.
Focus:
- New P0 tasks added
- State changes for P0/P1 tasks (pending->in_progress->review->done/rework/blocked)

It maintains a small state file for dedupe.
It does NOT send messages itself.

Output JSON:
  {action: silent|notify, message: str, digest: str}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from taskboard import parse_tasks_md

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


def norm(s: str) -> str:
    return (s or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--cooldown-min", type=int, default=10)
    args = ap.parse_args()

    now = datetime.now(TZ)
    now_iso = now.isoformat()

    try:
        text = open(args.tasks, "r", encoding="utf-8").read()
    except Exception as e:
        print(json.dumps({"action": "error", "error": f"read_failed: {e}"}, ensure_ascii=False))
        return 2

    tasks = parse_tasks_md(text)

    # Build a compact snapshot of key tasks (P0/P1) + any new P0 in active section
    key = []
    for t in tasks:
        if t.section != "active":
            continue
        f = t.fields
        pri = norm(f.get("Priority", "")) or "P1"
        if pri not in {"P0", "P1"}:
            continue
        state = (norm(f.get("State", "")) or "").lower()
        status = norm(f.get("Status", ""))
        updated = norm(f.get("Updated", ""))
        key.append({
            "id": t.id,
            "title": t.title,
            "priority": pri,
            "state": state,
            "status": status,
            "updated": updated,
        })

    key_sorted = sorted(key, key=lambda x: (x["priority"], x["id"]))
    digest_src = json.dumps(key_sorted, ensure_ascii=False, sort_keys=True)
    digest = sha1(digest_src)

    st = load_state(args.state)
    last_digest = st.get("digest")
    last_sent = st.get("last_sent")

    # cooldown
    cooldown_ok = True
    if last_sent:
        try:
            dt = datetime.fromisoformat(last_sent)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ)
            else:
                dt = dt.astimezone(TZ)
            mins = (now - dt).total_seconds() / 60
            if mins < args.cooldown_min:
                cooldown_ok = False
        except Exception:
            pass

    if digest == last_digest and not cooldown_ok:
        print(json.dumps({"action": "silent", "reason": "dedup_cooldown", "digest": digest}, ensure_ascii=False))
        return 0

    # Detect changes vs previous snapshot if available
    prev = st.get("snapshot") or []
    prev_map = {x["id"]: x for x in prev}

    new_p0 = [x for x in key_sorted if x["priority"] == "P0" and x["id"] not in prev_map]
    state_changes = []
    for x in key_sorted:
        p = prev_map.get(x["id"])
        if not p:
            continue
        if (p.get("state"), p.get("status")) != (x.get("state"), x.get("status")):
            state_changes.append((p, x))

    if not new_p0 and not state_changes:
        st = {"digest": digest, "last_sent": now_iso, "snapshot": key_sorted}
        save_state(args.state, st)
        print(json.dumps({"action": "silent", "reason": "no_significant_changes"}, ensure_ascii=False))
        return 0

    lines = ["🧭 Queue：任务队列变化"]
    for x in new_p0[:3]:
        lines.append(f"- 新P0：{x['title']}")

    for p, x in state_changes[:3]:
        lines.append(f"- 状态：{x['title']}（{p.get('state') or p.get('status')} → {x.get('state') or x.get('status')}）")

    msg = "\n".join(lines)

    st = {"digest": digest, "last_sent": now_iso, "snapshot": key_sorted}
    save_state(args.state, st)

    print(json.dumps({"action": "notify", "message": msg, "digest": digest}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
