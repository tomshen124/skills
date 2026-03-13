#!/usr/bin/env python3
"""
Shared Task Registry - Cross-agent task deduplication and ownership.

This is the source of truth for task identity across all agents.
Local tasks.md files are execution views; this registry prevents duplicates
and manages handoffs.

Data stored per task:
- task_id: stable unique ID (e.g., "shared-<sha1>")
- task_key: normalized semantic key for dedupe
- title: human-readable title
- task_type: research/analysis/delivery/governance/etc
- owner_agent: who owns final delivery (main/tg-main/xxx)
- intake_agent: who first received this task
- delivery_agent: who will deliver to user
- state: pending/in_progress/review/done/blocked/attached
- source_channels: list of channels where this task appeared
- source_messages: list of {channel, session_id, offset, timestamp}
- created_at: ISO timestamp
- updated_at: ISO timestamp
- dedupe_until: timestamp until which similar tasks should attach
- reopen_until: timestamp until which done tasks can be reopened
- lease_until: if claimed by executor, lease expiry
- local_task_ids: map of agent_id -> local task ID in their tasks.md
- artifacts: list of artifact paths
- summary_200: short summary for token efficiency

Usage:
  python3 task_registry.py register --registry ./shared-state/tasks-registry.json --task-key "example-task-key" --title "Example Task Title" --task-type analysis --owner-agent main --intake-agent main
  python3 task_registry.py lookup --registry ... --task-key "..."
  python3 task_registry.py attach --registry ... --task-key "..." --source-channel telegram --session-id xxx
  python3 task_registry.py complete --registry ... --task-id "..." --artifacts "[...]"
  python3 task_registry.py gc --registry ... --retention-days 15
"""

import argparse
import json
import os
import hashlib
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Optional

TZ = ZoneInfo("Asia/Shanghai")

REGISTRY_PATH = "./shared-state/tasks-registry.json"
LOCK_PATH = "./shared-state/_tasks-registry.lock"

def now_iso() -> str:
    return datetime.now(TZ).isoformat()

def load_registry(path: str) -> dict:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"version": 1, "tasks": [], "last_gc": None}

def save_registry(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

def acquire_lock(lock_path: str, timeout_sec: int = 60) -> bool:
    if not lock_path:
        return True
    import subprocess, time
    start = time.time()
    while True:
        try:
            if os.path.exists(lock_path):
                # Check stale (older than 2h)
                if time.time() - os.path.getmtime(lock_path) > 7200:
                    os.remove(lock_path)
                else:
                    time.sleep(0.5)
                    continue
            with open(lock_path, "w") as f:
                f.write(str(os.getpid()))
            return True
        except Exception:
            pass
        if time.time() - start > timeout_sec:
            return False

def release_lock(lock_path: str) -> None:
    try:
        if os.path.exists(lock_path):
            os.remove(lock_path)
    except Exception:
        pass

def norm_text(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r'[\,\.\!\?\:;，。！？：；\(\)\[\]\{\}"\'`~@#$%^&*_=+\\/]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def make_task_key(title: str, task_type: str, deliverable_hint: str = "") -> str:
    """Create a normalized semantic key for dedupe."""
    base = f"{norm_text(title)[:80]}|{task_type}|{norm_text(deliverable_hint)[:40]}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]

def find_similar_task(registry: dict, task_key: str, owner_agent: Optional[str] = None) -> Optional[dict]:
    """Find an existing open task with same key."""
    now = datetime.now(TZ)
    for t in registry.get("tasks", []):
        if t.get("task_key") != task_key:
            continue
        state = t.get("state", "")
        if state in ("done", "cancelled", "archived"):
            # Check reopen window
            reopen_until = t.get("reopen_until")
            if reopen_until:
                try:
                    if datetime.fromisoformat(reopen_until).replace(tzinfo=TZ) < now:
                        continue
                except Exception:
                    pass
            else:
                continue
        # Found open or reopenable task
        if owner_agent and t.get("owner_agent") != owner_agent:
            # Different owner, but still return for potential handoff
            pass
        return t
    return None

def cmd_register(args):
    lock_path = args.lock or LOCK_PATH
    if not acquire_lock(lock_path):
        print(json.dumps({"error": "lock acquire failed"}, ensure_ascii=False))
        return 1
    try:
        registry = load_registry(args.registry)
        task_key = args.task_key or make_task_key(args.title, args.task_type, args.deliverable_hint or "")

        # Check for existing similar task
        existing = find_similar_task(registry, task_key, args.owner_agent)
        if existing:
            # Attach source info to existing (so we track multi-channel duplicates)
            if args.source_channel or args.session_id:
                existing.setdefault("source_channels", []).append(args.source_channel or "unknown")
                existing.setdefault("source_messages", []).append({
                    "channel": args.source_channel or "unknown",
                    "session_id": args.session_id or "",
                    "offset": args.offset or 0,
                    "timestamp": args.timestamp or now_iso(),
                })
                existing["updated_at"] = now_iso()
                save_registry(args.registry, registry)

            result = {
                "action": "attach_existing",
                "task_id": existing["task_id"],
                "task_key": task_key,
                "owner_agent": existing.get("owner_agent"),
                "state": existing.get("state"),
                "message": f"Attached to existing task {existing['task_id']}"
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        # Create new task
        task_id = f"shared-{hashlib.sha1(f'{task_key}:{now_iso()}'.encode()).hexdigest()[:12]}"
        dedupe_hours = int(args.dedupe_hours or 24)
        reopen_days = int(args.reopen_days or 7)

        task = {
            "task_id": task_id,
            "task_key": task_key,
            "title": args.title,
            "task_type": args.task_type or "general",
            "owner_agent": args.owner_agent,
            "intake_agent": args.intake_agent or args.owner_agent,
            "delivery_agent": args.delivery_agent or args.owner_agent,
            "state": "pending",
            "source_channels": [args.source_channel or "unknown"],
            "source_messages": [{
                "channel": args.source_channel or "unknown",
                "session_id": args.session_id or "",
                "offset": args.offset or 0,
                "timestamp": args.timestamp or now_iso()
            }],
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "dedupe_until": (datetime.now(TZ) + timedelta(hours=dedupe_hours)).isoformat(),
            "reopen_until": (datetime.now(TZ) + timedelta(days=reopen_days)).isoformat(),
            "lease_until": None,
            "local_task_ids": {},
            "artifacts": [],
            "summary_200": (args.summary or args.title)[:200],
            "next_agent": None,
            "handoff_state": None,
            "auto_dispatch": args.auto_dispatch == "true" if args.auto_dispatch else False,
        }

        registry["tasks"].append(task)
        save_registry(args.registry, registry)

        result = {
            "action": "created_new",
            "task_id": task_id,
            "task_key": task_key,
            "owner_agent": args.owner_agent,
            "message": f"Created new shared task {task_id}"
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        release_lock(lock_path)

def cmd_lookup(args):
    registry = load_registry(args.registry)
    for t in registry.get("tasks", []):
        if t.get("task_id") == args.task_id or t.get("task_key") == args.task_key:
            print(json.dumps(t, ensure_ascii=False, indent=2))
            return 0
    print(json.dumps({"error": "task not found"}))
    return 1

def cmd_attach(args):
    if not args.lock:
        args.lock = LOCK_PATH
    if not acquire_lock(args.lock):
        print(json.dumps({"error": "lock acquire failed"}))
        return 1
    try:
        registry = load_registry(args.registry)
        task_key = args.task_key or make_task_key(args.title, args.task_type or "general")
        existing = find_similar_task(registry, task_key)
        if not existing:
            print(json.dumps({"error": "no existing task to attach", "action": "create_new_recommended"}))
            return 1
        
        # Add source message
        existing["source_channels"].append(args.source_channel or "unknown")
        existing["source_messages"].append({
            "channel": args.source_channel or "unknown",
            "session_id": args.session_id or "",
            "offset": args.offset or 0,
            "timestamp": args.timestamp or now_iso()
        })
        existing["updated_at"] = now_iso()
        save_registry(args.registry, registry)
        
        print(json.dumps({
            "action": "attached",
            "task_id": existing["task_id"],
            "owner_agent": existing.get("owner_agent"),
            "message": f"Attached new source to task {existing['task_id']}"
        }, ensure_ascii=False, indent=2))
        return 0
    finally:
        release_lock(args.lock)

def cmd_complete(args):
    if not args.lock:
        args.lock = LOCK_PATH
    if not acquire_lock(args.lock):
        print(json.dumps({"error": "lock acquire failed"}))
        return 1
    try:
        registry = load_registry(args.registry)
        found = None
        for t in registry.get("tasks", []):
            if t.get("task_id") == args.task_id:
                found = t
                break
        if not found:
            print(json.dumps({"error": "task not found"}))
            return 1
        
        found["state"] = "done"
        found["updated_at"] = now_iso()
        if args.artifacts:
            found["artifacts"] = json.loads(args.artifacts)
        if args.summary:
            found["summary_200"] = args.summary[:200]
        
        save_registry(args.registry, registry)
        print(json.dumps({"action": "completed", "task_id": args.task_id}))
        return 0
    finally:
        release_lock(args.lock)

def cmd_gc(args):
    registry = load_registry(args.registry)
    retention_days = int(args.retention_days or 15)
    cutoff = datetime.now(TZ) - timedelta(days=retention_days)
    
    initial_count = len(registry.get("tasks", []))
    registry["tasks"] = [
        t for t in registry.get("tasks", [])
        if t.get("state") not in ("done", "cancelled", "archived")
        or (t.get("updated_at") and datetime.fromisoformat(t["updated_at"]).replace(tzinfo=TZ) > cutoff)
    ]
    registry["last_gc"] = now_iso()
    final_count = len(registry["tasks"])
    
    save_registry(args.registry, registry)
    print(json.dumps({
        "action": "gc_completed",
        "initial_count": initial_count,
        "final_count": final_count,
        "archived_count": initial_count - final_count,
        "retention_days": retention_days
    }))
    return 0

def cmd_update_local(args):
    """Update local_task_ids mapping for a shared task."""
    if not args.lock:
        args.lock = LOCK_PATH
    if not acquire_lock(args.lock):
        print(json.dumps({"error": "lock acquire failed"}))
        return 1
    try:
        registry = load_registry(args.registry)
        found = None
        for t in registry.get("tasks", []):
            if t.get("task_id") == args.task_id:
                found = t
                break
        if not found:
            print(json.dumps({"error": "task not found", "task_id": args.task_id}))
            return 1

        if "local_task_ids" not in found:
            found["local_task_ids"] = {}
        found["local_task_ids"][args.agent_id] = args.local_task_id
        found["updated_at"] = now_iso()

        save_registry(args.registry, registry)
        print(json.dumps({
            "action": "updated_local",
            "task_id": args.task_id,
            "agent_id": args.agent_id,
            "local_task_id": args.local_task_id,
        }, ensure_ascii=False))
        return 0
    finally:
        release_lock(args.lock)


def cmd_list(args):
    registry = load_registry(args.registry)
    tasks = registry.get("tasks", [])
    if args.state:
        tasks = [t for t in tasks if t.get("state") == args.state]
    if args.owner:
        tasks = [t for t in tasks if t.get("owner_agent") == args.owner]
    
    summary = [
        {
            "task_id": t.get("task_id"),
            "task_key": t.get("task_key"),
            "title": t.get("title"),
            "state": t.get("state"),
            "owner_agent": t.get("owner_agent"),
            "created_at": t.get("created_at"),
        }
        for t in tasks[-50:]  # Last 50
    ]
    print(json.dumps({"count": len(summary), "tasks": summary}, ensure_ascii=False, indent=2))
    return 0

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    
    p_reg = sub.add_parser("register")
    p_reg.add_argument("--registry", default=REGISTRY_PATH)
    p_reg.add_argument("--lock", default=LOCK_PATH)
    p_reg.add_argument("--task-key", default="")
    p_reg.add_argument("--title", required=True)
    p_reg.add_argument("--task-type", default="general")
    p_reg.add_argument("--deliverable-hint", default="")
    p_reg.add_argument("--owner-agent", required=True)
    p_reg.add_argument("--intake-agent", default="")
    p_reg.add_argument("--delivery-agent", default="")
    p_reg.add_argument("--source-channel", default="")
    p_reg.add_argument("--session-id", default="")
    p_reg.add_argument("--offset", type=int, default=0)
    p_reg.add_argument("--timestamp", default="")
    p_reg.add_argument("--summary", default="")
    p_reg.add_argument("--dedupe-hours", default="24")
    p_reg.add_argument("--reopen-days", default="7")
    p_reg.add_argument("--auto-dispatch", default="")
    
    p_lookup = sub.add_parser("lookup")
    p_lookup.add_argument("--registry", default=REGISTRY_PATH)
    p_lookup.add_argument("--task-id", default="")
    p_lookup.add_argument("--task-key", default="")
    
    p_attach = sub.add_parser("attach")
    p_attach.add_argument("--registry", default=REGISTRY_PATH)
    p_attach.add_argument("--lock", default="")
    p_attach.add_argument("--task-key", default="")
    p_attach.add_argument("--title", default="")
    p_attach.add_argument("--task-type", default="")
    p_attach.add_argument("--source-channel", required=True)
    p_attach.add_argument("--session-id", default="")
    p_attach.add_argument("--offset", type=int, default=0)
    p_attach.add_argument("--timestamp", default="")
    
    p_complete = sub.add_parser("complete")
    p_complete.add_argument("--registry", default=REGISTRY_PATH)
    p_complete.add_argument("--lock", default="")
    p_complete.add_argument("--task-id", required=True)
    p_complete.add_argument("--artifacts", default="[]")
    p_complete.add_argument("--summary", default="")
    
    p_gc = sub.add_parser("gc")
    p_gc.add_argument("--registry", default=REGISTRY_PATH)
    p_gc.add_argument("--retention-days", default="15")
    
    p_upd = sub.add_parser("update-local")
    p_upd.add_argument("--registry", default=REGISTRY_PATH)
    p_upd.add_argument("--lock", default="")
    p_upd.add_argument("--task-id", required=True)
    p_upd.add_argument("--agent-id", required=True)
    p_upd.add_argument("--local-task-id", required=True)

    p_list = sub.add_parser("list")
    p_list.add_argument("--registry", default=REGISTRY_PATH)
    p_list.add_argument("--state", default="")
    p_list.add_argument("--owner", default="")
    
    args = ap.parse_args()
    
    if args.cmd == "register":
        return cmd_register(args)
    elif args.cmd == "lookup":
        return cmd_lookup(args)
    elif args.cmd == "attach":
        return cmd_attach(args)
    elif args.cmd == "complete":
        return cmd_complete(args)
    elif args.cmd == "update-local":
        return cmd_update_local(args)
    elif args.cmd == "gc":
        return cmd_gc(args)
    elif args.cmd == "list":
        return cmd_list(args)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
