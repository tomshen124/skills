#!/usr/bin/env python3
"""
Handoff Ack - automatically acknowledge cross-agent task handoffs.

When a target agent starts executing a task received via handoff (Source=handoff),
this script:
1. Updates the shared registry: handoff_state → acked, state → in_progress
2. Updates the source agent's tasks.md: HandoffState → acked, Status → 🔄 对方已开始

When a handoff task completes (State=done/review):
1. Updates the shared registry: handoff_state → done, state → done
2. Updates the source agent's tasks.md: HandoffState → done, Status → ✅ 对方已完成

Usage:
  # Ack newly started handoff tasks
  python3 handoff_ack.py ack \
    --workspace ./workspace \
    --agent-id tg-main

  # Mark completed handoff tasks as done in source
  python3 handoff_ack.py complete \
    --workspace ./workspace \
    --agent-id tg-main

  # Do both in one call
  python3 handoff_ack.py sync \
    --workspace ./workspace \
    --agent-id tg-main

  # Dry run
  python3 handoff_ack.py sync --workspace ... --agent-id ... --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")

WORKSPACE_MAP = {
    "main": "./workspace-main",
    "tg-main": "./workspace-tg",
}

LOCKFILE = os.path.join(os.path.dirname(__file__), "lockfile.py")
REGISTRY_SCRIPT = os.path.join(os.path.dirname(__file__), "task_registry.py")
REGISTRY_PATH = "./shared-state/tasks-registry.json"
REGISTRY_LOCK = "./shared-state/_tasks-registry.lock"


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def norm(s: str) -> str:
    return (s or "").strip()


def to_lower(s: str) -> str:
    return norm(s).lower()


def acquire_lock(lock_path: str, timeout: int = 60) -> bool:
    try:
        r = subprocess.run(
            ["python3", LOCKFILE, "acquire",
             "--lock", lock_path, "--timeout", str(timeout),
             "--stale-seconds", "7200"],
            capture_output=True, text=True, timeout=timeout + 5,
        )
        return r.returncode == 0
    except Exception:
        return False


def release_lock(lock_path: str) -> None:
    try:
        subprocess.run(
            ["python3", LOCKFILE, "release", "--lock", lock_path],
            capture_output=True, text=True, timeout=10,
        )
    except Exception:
        pass


def tasks_lock(workspace: str) -> str:
    return os.path.join(workspace, "memory", "_state", "TASKS.lock")


def parse_tasks(text: str) -> list[dict]:
    """Parse tasks.md into list of {id, title, fields, raw_lines, start_line}."""
    tasks = []
    current = None
    in_active = True

    for i, line in enumerate(text.splitlines()):
        if line.strip().startswith("# Completed"):
            in_active = False
        if line.strip().startswith("# Active"):
            in_active = True

        m = re.match(r"^##\s+\[([^\]]+)\]\s+(.+?)\s*$", line)
        if m:
            if current:
                tasks.append(current)
            current = {
                "id": m.group(1),
                "title": m.group(2),
                "fields": {},
                "section": "active" if in_active else "completed",
                "start_line": i,
            }
            continue

        if current:
            fm = re.match(r"^\s*-\s+\*\*([^*]+)\*\*:\s*(.*)\s*$", line)
            if fm:
                current["fields"][fm.group(1).strip()] = fm.group(2).strip()

    if current:
        tasks.append(current)
    return tasks


def find_handoff_tasks(tasks: list[dict]) -> dict:
    """Find handoff tasks grouped by state for ack processing.
    
    Returns:
      {
        "needs_ack": [tasks with Source=handoff, State=in_progress, HandoffState != acked],
        "needs_complete": [tasks with Source=handoff, State in (done, review), HandoffState != done],
      }
    """
    needs_ack = []
    needs_complete = []

    for t in tasks:
        if t["section"] != "active":
            continue
        f = t["fields"]
        source = to_lower(f.get("Source", ""))
        if source != "handoff":
            continue

        state = to_lower(f.get("State", ""))
        handoff_state = to_lower(f.get("HandoffState", ""))
        source_agent = norm(f.get("SourceAgent", ""))

        if not source_agent:
            continue

        if state == "in_progress" and handoff_state not in ("acked", "done"):
            needs_ack.append(t)
        elif state in ("done", "review") and handoff_state != "done":
            needs_complete.append(t)

    return {"needs_ack": needs_ack, "needs_complete": needs_complete}


def update_registry_state(shared_task_id: str, new_state: str, new_handoff: str) -> bool:
    """Update shared registry task state + handoff_state."""
    if not shared_task_id:
        return False
    try:
        reg = _load_registry()
        for t in reg.get("tasks", []):
            if t.get("task_id") == shared_task_id:
                t["state"] = new_state
                t["handoff_state"] = new_handoff
                t["updated_at"] = datetime.now(TZ).isoformat()
                _save_registry(reg)
                return True
        return False
    except Exception:
        return False


def _load_registry() -> dict:
    if os.path.exists(REGISTRY_PATH):
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"version": 1, "tasks": [], "last_gc": None}


def _save_registry(data: dict) -> None:
    os.makedirs(os.path.dirname(REGISTRY_PATH), exist_ok=True)
    tmp = REGISTRY_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, REGISTRY_PATH)


def patch_source_task(source_agent: str, task_id: str, updates: dict[str, str]) -> bool:
    """Update fields on the source agent's copy of this task."""
    source_ws = WORKSPACE_MAP.get(source_agent)
    if not source_ws:
        return False

    source_tasks_file = os.path.join(source_ws, "memory", "tasks.md")
    if not os.path.exists(source_tasks_file):
        return False

    lock_path = tasks_lock(source_ws)
    if not acquire_lock(lock_path):
        return False

    try:
        text = open(source_tasks_file, "r", encoding="utf-8").read()
        lines = text.splitlines()

        # Find the task section
        task_start = None
        task_end = None
        for i, line in enumerate(lines):
            m = re.match(r"^##\s+\[([^\]]+)\]", line)
            if m:
                if m.group(1) == task_id:
                    task_start = i
                elif task_start is not None:
                    task_end = i
                    break

        if task_start is None:
            return False
        if task_end is None:
            task_end = len(lines)

        # Apply updates to fields within the task section
        for key, val in updates.items():
            field_pattern = re.compile(
                r"^(\s*-\s+\*\*" + re.escape(key) + r"\*\*:\s*)(.*)$"
            )
            found = False
            for i in range(task_start, task_end):
                m = field_pattern.match(lines[i])
                if m:
                    lines[i] = f"{m.group(1)}{val}"
                    found = True
                    break
            if not found:
                # Insert the field after the last field line in this task
                insert_at = task_start + 1
                for i in range(task_start + 1, task_end):
                    if lines[i].startswith("- **"):
                        insert_at = i + 1
                    elif lines[i].startswith("## ") or lines[i].startswith("# "):
                        break
                lines.insert(insert_at, f"- **{key}**: {val}")
                task_end += 1

        tmp = source_tasks_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        os.replace(tmp, source_tasks_file)
        return True
    except Exception as e:
        return False
    finally:
        release_lock(lock_path)


def patch_local_task(workspace: str, task_id: str, updates: dict[str, str]) -> bool:
    """Update fields on local tasks.md for this task."""
    tasks_file = os.path.join(workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return False

    lock_path = tasks_lock(workspace)
    if not acquire_lock(lock_path):
        return False

    try:
        text = open(tasks_file, "r", encoding="utf-8").read()
        lines = text.splitlines()

        task_start = None
        task_end = None
        for i, line in enumerate(lines):
            m = re.match(r"^##\s+\[([^\]]+)\]", line)
            if m:
                if m.group(1) == task_id:
                    task_start = i
                elif task_start is not None:
                    task_end = i
                    break

        if task_start is None:
            return False
        if task_end is None:
            task_end = len(lines)

        for key, val in updates.items():
            field_pattern = re.compile(
                r"^(\s*-\s+\*\*" + re.escape(key) + r"\*\*:\s*)(.*)$"
            )
            found = False
            for i in range(task_start, task_end):
                m = field_pattern.match(lines[i])
                if m:
                    lines[i] = f"{m.group(1)}{val}"
                    found = True
                    break
            if not found:
                insert_at = task_start + 1
                for i in range(task_start + 1, task_end):
                    if lines[i].startswith("- **"):
                        insert_at = i + 1
                    elif lines[i].startswith("## ") or lines[i].startswith("# "):
                        break
                lines.insert(insert_at, f"- **{key}**: {val}")
                task_end += 1

        tmp = tasks_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        os.replace(tmp, tasks_file)
        return True
    except Exception:
        return False
    finally:
        release_lock(lock_path)


def cmd_ack(args) -> dict:
    """Ack newly started handoff tasks."""
    workspace = args.workspace
    agent_id = args.agent_id
    dry_run = args.dry_run

    tasks_file = os.path.join(workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return {"action": "silent", "error": "tasks.md not found"}

    text = open(tasks_file, "r", encoding="utf-8").read()
    tasks = parse_tasks(text)
    groups = find_handoff_tasks(tasks)

    acked = []
    for t in groups["needs_ack"]:
        f = t["fields"]
        source_agent = norm(f.get("SourceAgent", ""))
        shared_task_id = norm(f.get("SharedTaskId", ""))

        if dry_run:
            acked.append({"task_id": t["id"], "source_agent": source_agent, "dry_run": True})
            continue

        # 1. Update shared registry
        reg_ok = update_registry_state(shared_task_id, "in_progress", "acked")

        # 2. Ack back to source agent's tasks.md
        src_ok = patch_source_task(source_agent, t["id"], {
            "HandoffState": "acked",
            "Status": f"🔄 {agent_id} 已开始执行",
            "Updated": now_str(),
        })

        # 3. Update local HandoffState
        local_ok = patch_local_task(workspace, t["id"], {
            "HandoffState": "acked",
            "Updated": now_str(),
        })

        acked.append({
            "task_id": t["id"],
            "source_agent": source_agent,
            "shared_task_id": shared_task_id,
            "registry_updated": reg_ok,
            "source_updated": src_ok,
            "local_updated": local_ok,
        })

    return {
        "action": "ack" if acked else "silent",
        "time": now_str(),
        "acked_count": len(acked),
        "acked": acked,
    }


def cmd_complete(args) -> dict:
    """Mark completed handoff tasks as done in source."""
    workspace = args.workspace
    agent_id = args.agent_id
    dry_run = args.dry_run

    tasks_file = os.path.join(workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return {"action": "silent", "error": "tasks.md not found"}

    text = open(tasks_file, "r", encoding="utf-8").read()
    tasks = parse_tasks(text)
    groups = find_handoff_tasks(tasks)

    completed = []
    for t in groups["needs_complete"]:
        f = t["fields"]
        source_agent = norm(f.get("SourceAgent", ""))
        shared_task_id = norm(f.get("SharedTaskId", ""))
        state = to_lower(f.get("State", ""))
        result = norm(f.get("Result", ""))

        if dry_run:
            completed.append({"task_id": t["id"], "source_agent": source_agent, "dry_run": True})
            continue

        # Map local state to display
        if state == "done":
            status_text = f"✅ {agent_id} 已完成"
            reg_state = "done"
            reg_handoff = "done"
        else:  # review
            status_text = f"🔎 {agent_id} 已提交待审核"
            reg_state = "review"
            reg_handoff = "review"

        # 1. Update shared registry
        reg_ok = update_registry_state(shared_task_id, reg_state, reg_handoff)

        # 2. Update source agent's tasks.md
        source_updates = {
            "HandoffState": reg_handoff,
            "Status": status_text,
            "Updated": now_str(),
        }
        if result:
            source_updates["Result"] = result[:300]
        src_ok = patch_source_task(source_agent, t["id"], source_updates)

        # 3. Update local HandoffState
        local_ok = patch_local_task(workspace, t["id"], {
            "HandoffState": "done",
            "Updated": now_str(),
        })

        completed.append({
            "task_id": t["id"],
            "source_agent": source_agent,
            "shared_task_id": shared_task_id,
            "state": state,
            "registry_updated": reg_ok,
            "source_updated": src_ok,
            "local_updated": local_ok,
        })

    return {
        "action": "complete" if completed else "silent",
        "time": now_str(),
        "completed_count": len(completed),
        "completed": completed,
    }


def cmd_sync(args) -> dict:
    """Run both ack and complete."""
    ack_result = cmd_ack(args)
    complete_result = cmd_complete(args)

    total = ack_result.get("acked_count", 0) + complete_result.get("completed_count", 0)
    return {
        "action": "sync" if total > 0 else "silent",
        "time": now_str(),
        "ack": ack_result,
        "complete": complete_result,
        "total_updates": total,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Handoff Ack - cross-agent task acknowledgment")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name in ("ack", "complete", "sync"):
        p = sub.add_parser(name)
        p.add_argument("--workspace", required=True)
        p.add_argument("--agent-id", required=True)
        p.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()

    if args.cmd == "ack":
        result = cmd_ack(args)
    elif args.cmd == "complete":
        result = cmd_complete(args)
    elif args.cmd == "sync":
        result = cmd_sync(args)
    else:
        result = {"error": f"unknown command: {args.cmd}"}

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
