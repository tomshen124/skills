#!/usr/bin/env python3
"""
Task Dispatcher - automatic cross-agent task handoff.

Scans local tasks.md for tasks marked with:
- NextAgent: <agent_id>
- AutoDispatch: true
- HandoffState: pending

And either:
1. Creates mirrored task in target workspace's tasks.md
2. Updates shared registry with handoff confirmation

Usage:
  python3 task_dispatcher.py --workspace ./workspace-main --agent-id main
  python3 task_dispatcher.py --workspace ./workspace-tg --agent-id tg-main
"""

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

LOCKFILE = "./workspace-main/scripts/lockfile.py"
REGISTRY_SCRIPT = os.path.join(os.path.dirname(__file__), "task_registry.py")
REGISTRY_PATH = "./shared-state/tasks-registry.json"
REGISTRY_LOCK = "./shared-state/_tasks-registry.lock"

def workspace_tasks_lock(workspace: str) -> str:
    return os.path.join(workspace, "memory", "_state", "TASKS.lock")

def acquire_lock(lock_path: str, timeout: int = 60) -> bool:
    try:
        r = subprocess.run(
            [
                "python3", LOCKFILE, "acquire",
                "--lock", lock_path,
                "--timeout", str(timeout),
                "--stale-seconds", "7200",
            ],
            capture_output=True,
            text=True,
            timeout=timeout + 5,
        )
        return r.returncode == 0
    except Exception:
        return False

def release_lock(lock_path: str) -> None:
    try:
        subprocess.run(
            ["python3", LOCKFILE, "release", "--lock", lock_path],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        pass

def parse_tasks_md(text: str) -> list:
    """Parse tasks.md into list of task dicts."""
    tasks = []
    current = None
    in_active = True
    
    for line in text.splitlines():
        if line.startswith("# Completed"):
            in_active = False
            continue
        if line.startswith("# Active"):
            in_active = True
            continue
        
        m = re.match(r"^## \[([^\]]+)\]\s+(.+?)\s*$", line)
        if m:
            if current:
                tasks.append(current)
            current = {
                "id": m.group(1),
                "title": m.group(2),
                "fields": {},
                "section": "active" if in_active else "completed",
            }
            continue
        
        if current and line.startswith("- **"):
            fm = re.match(r"^-\s+\*\*([^*]+)\*\*:\s*(.*)\s*$", line)
            if fm:
                current["fields"][fm.group(1).strip()] = fm.group(2).strip()
    
    if current:
        tasks.append(current)
    
    return tasks

def find_handoff_candidates(tasks: list, agent_id: str) -> list:
    """Find tasks ready for dispatch."""
    candidates = []
    
    for t in tasks:
        if t["section"] != "active":
            continue
        
        f = t["fields"]
        
        # Must have NextAgent
        next_agent = f.get("NextAgent", "")
        if not next_agent:
            continue
        
        # Must not be current agent
        if next_agent == agent_id:
            continue
        
        # Check AutoDispatch
        auto_dispatch = f.get("AutoDispatch", "").lower() == "true"
        if not auto_dispatch:
            continue
        
        # Check HandoffState
        handoff_state = f.get("HandoffState", "").lower()
        if handoff_state not in ("", "pending"):
            continue
        
        # Check NeedUser
        need_user = f.get("NeedUser", "").lower() == "true"
        if need_user:
            continue
        
        # Check State
        state = f.get("State", "").lower()
        if state not in ("pending", "rework"):
            continue
        
        candidates.append({
            "task": t,
            "next_agent": next_agent,
            "reason": f.get("HandoffReason", "Cross-agent handoff"),
        })
    
    return candidates

def create_mirror_task(source_task: dict, source_agent: str, target_workspace: str) -> dict:
    """Create a mirrored task in target workspace."""
    f = source_task["fields"]
    
    # Build new task entry
    new_fields = {
        "Status": f.get("Status", "🔄 待执行"),
        "Requested": f.get("Requested", datetime.now(TZ).strftime("%Y-%m-%d %H:%M")),
        "Updated": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"),
        "Kind": f.get("Kind", "handoff"),
        "Priority": f.get("Priority", "P1"),
        "AutoRun": f.get("AutoRun", "true"),
        "NeedUser": "false",
        "State": "pending",
        "Source": f.get("Source", "handoff"),
        "SourceAgent": source_agent,
        "OwnerAgent": f.get("OwnerAgent", ""),
        "SharedTaskId": f.get("SharedTaskId", ""),
        "HandoffState": "sent",
        "HandoffReason": f.get("HandoffReason", ""),
        "Deliverables": f.get("Deliverables", ""),
        "Notes": f"从 {source_agent} 派发：" + (f.get("Notes", "") or "")[:200],
    }
    
    return {
        "id": source_task["id"],
        "title": source_task["title"],
        "fields": new_fields,
    }

def task_exists_in_target(target_workspace: str, task_id: str, shared_task_id: str) -> bool:
    """Check if a task with same id or SharedTaskId already exists in target tasks.md."""
    tasks_file = os.path.join(target_workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return False
    text = open(tasks_file, "r", encoding="utf-8").read()
    # Check by task id
    if f"## [{task_id}]" in text:
        return True
    # Check by SharedTaskId if non-empty
    if shared_task_id:
        for line in text.splitlines():
            if line.strip().startswith("- **SharedTaskId**:") and shared_task_id in line:
                return True
    return False


def update_registry_local(shared_task_id: str, agent_id: str, local_task_id: str) -> bool:
    """Best-effort: write local_task_ids mapping back to shared registry."""
    if not shared_task_id:
        return False
    try:
        r = subprocess.run(
            [
                "python3", REGISTRY_SCRIPT, "update-local",
                "--registry", REGISTRY_PATH,
                "--lock", REGISTRY_LOCK,
                "--task-id", shared_task_id,
                "--agent-id", agent_id,
                "--local-task-id", local_task_id,
            ],
            capture_output=True, text=True, timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False


def append_to_tasks_md(workspace: str, task: dict) -> bool:
    """Append task to target workspace's tasks.md (with TASKS.lock)."""
    tasks_file = os.path.join(workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return False

    lock_path = workspace_tasks_lock(workspace)
    if not acquire_lock(lock_path):
        return False

    try:
        text = open(tasks_file, "r", encoding="utf-8").read()

        # Find insertion point (after "# Active Tasks")
        lines = text.splitlines()
        insert_idx = 0
        for i, line in enumerate(lines):
            if line.strip() == "# Active Tasks":
                insert_idx = i + 1
                break

        if insert_idx == 0:
            insert_idx = len(lines)

        # Build task markdown
        task_md = [
            "",
            f"## [{task['id']}] {task['title']}",
        ]
        for key, val in task["fields"].items():
            task_md.append(f"- **{key}**: {val}")
        task_md.append("")

        lines[insert_idx:insert_idx] = task_md

        tmp = tasks_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        os.replace(tmp, tasks_file)
        return True
    finally:
        release_lock(lock_path)

def update_source_handoff(workspace: str, task_id: str, new_status: str) -> None:
    """Update source task's HandoffState to 'sent' (with TASKS.lock)."""
    tasks_file = os.path.join(workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        return

    lock_path = workspace_tasks_lock(workspace)
    if not acquire_lock(lock_path):
        return

    try:
        text = open(tasks_file, "r", encoding="utf-8").read()

        # Update HandoffState for this task
        pattern_handoff = rf"(## \[{re.escape(task_id)}\].*?)(-\s+\*\*HandoffState\*\*:\s*)[^\n]*"
        new_text = re.sub(
            pattern_handoff,
            lambda m: f"{m.group(1)}{m.group(2)}sent",
            text,
            flags=re.DOTALL,
        )

        # Update Status
        pattern_status = rf"(## \[{re.escape(task_id)}\].*?-\s+\*\*Status\*\*:\s*)[^\n]*"
        new_text = re.sub(
            pattern_status,
            rf"\g<1>{new_status}",
            new_text,
            flags=re.DOTALL,
        )

        tmp = tasks_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new_text)
        os.replace(tmp, tasks_file)
    finally:
        release_lock(lock_path)

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True, help="Current workspace path")
    ap.add_argument("--agent-id", required=True, help="Current agent ID")
    ap.add_argument("--dry-run", action="store_true", help="Don't modify files")
    args = ap.parse_args()
    
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    
    # Load tasks
    tasks_file = os.path.join(args.workspace, "memory", "tasks.md")
    if not os.path.exists(tasks_file):
        print(json.dumps({"error": "tasks.md not found", "workspace": args.workspace}))
        return 1
    
    text = open(tasks_file, "r", encoding="utf-8").read()
    tasks = parse_tasks_md(text)
    
    # Find handoff candidates
    candidates = find_handoff_candidates(tasks, args.agent_id)
    
    if not candidates:
        print(json.dumps({
            "action": "silent",
            "time": now,
            "reason": "no handoff candidates",
            "scanned": len(tasks),
        }))
        return 0
    
    # Process each candidate
    dispatched = []
    errors = []
    
    for c in candidates:
        source_task = c["task"]
        next_agent = c["next_agent"]
        target_workspace = WORKSPACE_MAP.get(next_agent)
        
        if not target_workspace:
            errors.append({
                "task_id": source_task["id"],
                "error": f"Unknown target agent: {next_agent}",
            })
            continue
        
        if args.dry_run:
            dispatched.append({
                "task_id": source_task["id"],
                "target_agent": next_agent,
                "target_workspace": target_workspace,
                "dry_run": True,
            })
            continue

        # Dedupe: check if task already exists in target
        shared_task_id = source_task["fields"].get("SharedTaskId", "")
        if task_exists_in_target(target_workspace, source_task["id"], shared_task_id):
            # Already dispatched, just mark source as sent
            update_source_handoff(
                args.workspace,
                source_task["id"],
                f"↪️ 已派发至 {next_agent}（去重跳过）"
            )
            dispatched.append({
                "task_id": source_task["id"],
                "target_agent": next_agent,
                "target_workspace": target_workspace,
                "skipped_dedupe": True,
            })
            continue
        
        # Create mirror task in target workspace
        mirror = create_mirror_task(source_task, args.agent_id, target_workspace)
        
        if append_to_tasks_md(target_workspace, mirror):
            # Update source task
            update_source_handoff(
                args.workspace,
                source_task["id"],
                f"↪️ 已派发至 {next_agent}"
            )
            
            # Best-effort: write local_task_ids back to registry
            shared_id = source_task["fields"].get("SharedTaskId", "")
            reg_ok = update_registry_local(shared_id, next_agent, mirror["id"])
            
            dispatched.append({
                "task_id": source_task["id"],
                "target_agent": next_agent,
                "target_workspace": target_workspace,
                "mirror_id": mirror["id"],
                "registry_updated": reg_ok,
            })
        else:
            errors.append({
                "task_id": source_task["id"],
                "error": f"Failed to append to {target_workspace}/memory/tasks.md",
            })
    
    result = {
        "action": "dispatch" if not args.dry_run else "dry_run",
        "time": now,
        "dispatched": dispatched,
        "errors": errors,
        "dispatched_count": len(dispatched),
        "error_count": len(errors),
    }
    
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1

if __name__ == "__main__":
    raise SystemExit(main())
