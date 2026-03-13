#!/usr/bin/env python3
"""
Task Reflection - generate learning entries after task completion.

Scans tasks.md for recently completed/failed/blocked tasks and:
1. Appends reflection to memory/YYYY-MM-DD.md (Timeline layer)
2. Creates learning entry in .learnings/LEARNINGS.md (Learning layer)
3. Optionally generates system improvement tasks

Usage:
  python3 task_reflect.py --tasks memory/tasks.md --daily-log memory/YYYY-MM-DD.md --learnings .learnings/LEARNINGS.md --state memory/_state/task_reflect.json
"""

import argparse
import json
import os
import re
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def load_state(path: str) -> dict:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"reflected_tasks": [], "last_run": None}


def save_state(path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    state["last_run"] = datetime.now(TZ).isoformat()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def parse_tasks_md(path: str) -> list[dict]:
    """Parse tasks.md into structured tasks."""
    tasks = []
    current_task = None

    if not os.path.exists(path):
        return tasks

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            # Match task header
            m = re.match(r"^## \[([^\]]+)\]\s+(.+)$", line)
            if m:
                if current_task:
                    tasks.append(current_task)
                current_task = {
                    "id": m.group(1),
                    "title": m.group(2).strip(),
                    "fields": {},
                }
                continue

            # Match field
            if current_task and line.startswith("- **"):
                fm = re.match(r"^-\s+\*\*([^*]+)\*\*:\s*(.*)$", line)
                if fm:
                    key = fm.group(1).strip()
                    val = fm.group(2).strip()
                    current_task["fields"][key] = val

    if current_task:
        tasks.append(current_task)

    return tasks


def extract_learning(task: dict) -> dict | None:
    """Extract learning from a completed/failed task."""
    fields = task.get("fields", {})
    state = fields.get("State", "").lower()
    status = fields.get("Status", "")

    # Only process completed/failed/blocked tasks
    if state not in ("done", "rework", "blocked"):
        return None

    # Skip if already reflected
    if fields.get("Reflected", "").lower() == "true":
        return None

    result = fields.get("Result", "")
    notes = fields.get("Notes", "")
    artifacts = fields.get("Artifacts", "")

    # Determine learning type
    learning_type = "best_practice"
    pattern_key = ""
    suggested_action = ""

    if state == "done":
        learning_type = "best_practice"
        pattern_key = f"execution/{task['id'][:20]}"
        # Extract what worked
        if "PASS" in result:
            suggested_action = "保持当前执行模式，可复用于类似任务"
    elif state == "rework":
        learning_type = "improvement"
        pattern_key = f"quality/{task['id'][:20]}"
        suggested_action = "加强验收标准定义或增加中期检查点"
    elif state == "blocked":
        learning_type = "blocker"
        pattern_key = f"blocker/{task['id'][:20]}"
        suggested_action = f"需要解决阻塞问题：{notes[:100]}" if notes else "需要分析阻塞原因"

    # Generate reflection summary
    reflection = {
        "task_id": task["id"],
        "task_title": task["title"],
        "state": state,
        "status": status,
        "learning_type": learning_type,
        "pattern_key": pattern_key,
        "suggested_action": suggested_action,
        "result_summary": result[:200] if result else "",
        "artifacts": artifacts,
        "reflected_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"),
    }

    return reflection


def append_to_daily_log(daily_path: str, reflection: dict) -> bool:
    """Append reflection to daily log."""
    os.makedirs(os.path.dirname(daily_path), exist_ok=True)

    now_str = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")

    section = f"""
## {now_str} Task Engine Reflection (auto)

- **任务**: [{reflection['task_id']}] {reflection['task_title']}
- **状态**: {reflection['state']} / {reflection['status']}
- **类型**: {reflection['learning_type']}
- **结果**: {reflection['result_summary'][:150]}
- **模式**: {reflection['pattern_key']}
- **建议**: {reflection['suggested_action'][:150]}
"""

    try:
        with open(daily_path, "a", encoding="utf-8") as f:
            f.write(section)
        return True
    except Exception as e:
        print(f"Error writing to daily log: {e}")
        return False


def append_to_learnings(learnings_path: str, reflection: dict) -> bool:
    """Append learning entry to LEARNINGS.md."""
    os.makedirs(os.path.dirname(learnings_path), exist_ok=True)

    entry = f"""
## [{reflection['learning_type']}] {reflection['task_title'][:60]}
- **Task ID**: {reflection['task_id']}
- **Created**: {reflection['reflected_at']}
- **Pattern-Key**: {reflection['pattern_key']}
- **Suggested Action**: {reflection['suggested_action']}
- **Acceptance**: 任务执行模式已记录，可复用于类似场景
- **Source**: memory/tasks.md + Task Engine Reflection

"""

    try:
        with open(learnings_path, "a", encoding="utf-8") as f:
            f.write(entry)
        return True
    except Exception as e:
        print(f"Error writing to learnings: {e}")
        return False


def mark_task_reflected(task_id: str, tasks_path: str, lock_path: str) -> bool:
    """Mark task as reflected in tasks.md."""
    import subprocess

    cmd = [
        "python3",
        os.path.join(os.path.dirname(__file__), "taskboard_patch.py"),
        "patch",
        "--path", tasks_path,
        "--lock", lock_path,
        "--id", task_id,
        "--set", "Reflected=true",
        "--touch-updated",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return result.returncode == 0
    except Exception as e:
        print(f"Error marking task reflected: {e}")
        return False


def generate_result_md(task: dict, reflection: dict) -> str:
    """Generate a structured result.md artifact for a completed task."""
    fields = task.get("fields", {})
    return f"""# Task Result: {task['title']}

- **Task ID**: {task['id']}
- **State**: {fields.get('State', 'unknown')}
- **Status**: {fields.get('Status', '')}
- **Priority**: {fields.get('Priority', 'P1')}
- **Reflected At**: {reflection['reflected_at']}

## Summary

{reflection['result_summary'] or '任务已完成，详细结果见下方。'}

## Key Files / Artifacts

{fields.get('Artifacts', '无') or '无'}

## Learning

- **Type**: {reflection['learning_type']}
- **Pattern-Key**: {reflection['pattern_key']}
- **Suggested Action**: {reflection['suggested_action']}

## Next Steps

{reflection['suggested_action'] or '无特定后续步骤。'}

---
*Generated by solon-task-reflect (auto)*
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="memory/tasks.md")
    ap.add_argument("--daily-log", default=None, help="Daily log path (auto-detect if not provided)")
    ap.add_argument("--learnings", default=".learnings/LEARNINGS.md")
    ap.add_argument("--artifacts-dir", default="artifacts/tasks")
    ap.add_argument("--lock", default="memory/_state/TASKS.lock")
    ap.add_argument("--state", default="memory/_state/task_reflect.json")
    ap.add_argument("--dry-run", action="store_true", help="Don't write, just report")
    args = ap.parse_args()

    now = datetime.now(TZ)
    now_str = now.strftime("%Y-%m-%d %H:%M")
    today = now.strftime("%Y-%m-%d")

    # Auto-detect daily log path
    daily_path = args.daily_log
    if not daily_path:
        daily_path = f"memory/{today}.md"

    # Load state
    state = load_state(args.state)

    # Parse tasks
    tasks = parse_tasks_md(args.tasks)

    # Find tasks needing reflection
    tasks_to_reflect = []
    for task in tasks:
        if task["id"] in state.get("reflected_tasks", []):
            continue

        reflection = extract_learning(task)
        if reflection:
            tasks_to_reflect.append(reflection)

    if not tasks_to_reflect:
        result = {
            "action": "silent",
            "time": now_str,
            "reason": "no tasks need reflection",
            "tasks_scanned": len(tasks),
        }
        print(json.dumps(result, ensure_ascii=False))
        save_state(args.state, state)
        return 0

    # Process reflections
    results = []
    artifacts_created = []
    private_summaries = []

    task_map = {t["id"]: t for t in tasks}

    for reflection in tasks_to_reflect:
        task = task_map.get(reflection["task_id"], {"id": reflection["task_id"], "title": reflection["task_title"], "fields": {}})
        if args.dry_run:
            results.append({"task_id": reflection["task_id"], "status": "dry_run"})
            continue

        # Append to daily log
        daily_ok = append_to_daily_log(daily_path, reflection)

        # Append to learnings
        learnings_ok = append_to_learnings(args.learnings, reflection)

        # Mark task as reflected
        reflected_ok = mark_task_reflected(reflection["task_id"], args.tasks, args.lock)

        # Generate delivery summary artifact (do NOT overwrite executor's result.md)
        delivery_path = os.path.join(args.artifacts_dir, f"{task['id']}/delivery.md")
        os.makedirs(os.path.dirname(delivery_path), exist_ok=True)
        result_md = generate_result_md(task, reflection)
        try:
            with open(delivery_path, "w", encoding="utf-8") as f:
                f.write(result_md)
            artifacts_created.append(delivery_path)
        except Exception as e:
            print(f"Error writing delivery.md: {e}")

        # Update shared task registry (best-effort)
        registry_ok = None
        shared_id = (task.get("fields", {}) or {}).get("SharedTaskId", "").strip()
        if shared_id:
            try:
                reg_cmd = [
                    "python3", os.path.join(os.path.dirname(__file__), "task_registry.py"), "complete",
                    "--registry", "./shared-state/tasks-registry.json",
                    "--lock", "./shared-state/_tasks-registry.lock",
                    "--task-id", shared_id,
                    "--artifacts", json.dumps([delivery_path]),
                    "--summary", (reflection.get("result_summary") or "")[:200],
                ]
                rr = subprocess.run(reg_cmd, capture_output=True, text=True, timeout=10)
                registry_ok = (rr.returncode == 0)
            except Exception:
                registry_ok = False

        # Build private summary for P0/P1 tasks
        pri = task.get("fields", {}).get("Priority", "P1")
        if pri in ("P0", "P1"):
            private_summaries.append(f"- [{task['id']}] {task['title']}\n  状态：{reflection['state']} | {reflection['result_summary'][:80]}")

        results.append({
            "task_id": reflection["task_id"],
            "daily_log": daily_ok,
            "learnings": learnings_ok,
            "marked_reflected": reflected_ok,
            "delivery_md": delivery_path if os.path.exists(delivery_path) else None,
            "shared_task_id": shared_id or None,
            "registry_completed": registry_ok,
        })

        # Update state
        state["reflected_tasks"].append(reflection["task_id"])

    # Keep last 100 reflected tasks in state
    state["reflected_tasks"] = state["reflected_tasks"][-100:]

    save_state(args.state, state)

    result = {
        "action": "reflect",
        "time": now_str,
        "daily_log": daily_path,
        "learnings": args.learnings,
        "tasks_reflected": len(results),
        "artifacts_created": artifacts_created,
        "private_summaries": private_summaries,
        "results": results,
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
