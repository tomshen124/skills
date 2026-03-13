#!/usr/bin/env python3
"""
Task Intake - automatically extract tasks from session logs.

Scans recent session events and identifies potential tasks based on:
- Explicit task markers (TODO:, 任务:, 帮我，我要，需要)
- Action-oriented requests with clear deliverables
- User requests that match task patterns

Outputs JSON for cron agent to decide whether to create tasks.

Usage:
  python3 task_intake.py --sessions-dir ./sessions --state-file ./memory/_state/task_intake.json --max-tasks 5
"""

import argparse
import json
import os
import re
import hashlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def load_state(path: str) -> dict:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"processed_sessions": {}, "last_run": None, "created_tasks": []}


def save_state(path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    state["last_run"] = datetime.now(TZ).isoformat()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def scan_sessions(sessions_dir: str, state: dict, max_events: int = 100) -> list[dict]:
    """Scan session JSONL files for new user messages."""
    events = []
    
    # Get all JSONL files sorted by mtime
    files = []
    for f in os.listdir(sessions_dir):
        if f.endswith(".jsonl"):
            full_path = os.path.join(sessions_dir, f)
            files.append((full_path, os.path.getmtime(full_path)))
    
    files.sort(key=lambda x: x[1], reverse=True)
    
    # Process recent sessions
    for full_path, _ in files[:20]:  # Last 20 sessions
        session_id = os.path.basename(full_path).replace(".jsonl", "")
        
        # Skip if already fully processed
        if session_id in state["processed_sessions"]:
            continue
        
        processed_offset = state["processed_sessions"].get(session_id, 0)
        
        try:
            with open(full_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:
            continue
        
        # Process new lines
        for i, line in enumerate(lines[processed_offset:], start=processed_offset):
            try:
                entry = json.loads(line.strip())
            except json.JSONDecodeError:
                continue
            
            # Extract message
            role = entry.get("role", "")
            content = entry.get("content", "")
            timestamp = entry.get("timestamp", "")
            
            # Handle OpenClaw v3 envelope
            if entry.get("type") == "message" and isinstance(entry.get("message"), dict):
                msg = entry["message"]
                role = msg.get("role", role)
                content = msg.get("content", content)
            
            # Handle multi-part content
            if isinstance(content, list):
                text_parts = []
                for p in content:
                    if isinstance(p, dict) and p.get("type") == "text":
                        text_parts.append(p.get("text", ""))
                content = " ".join(text_parts)
            
            if role != "user" or not content or not content.strip():
                continue
            
            # Skip cron/system messages
            if content.strip().startswith(("[cron:", "memory-", "HEARTBEAT", "NO_REPLY")):
                continue
            
            events.append({
                "session_id": session_id,
                "line_offset": i,
                "timestamp": timestamp,
                "content": content.strip(),
            })
        
        # Update processed offset
        state["processed_sessions"][session_id] = len(lines)
    
    return events[-max_events:]  # Return most recent


def norm_text(s: str) -> str:
    s = (s or "").strip().lower()
    # collapse whitespace
    s = re.sub(r"\s+", " ", s)
    # drop common punctuation
    # Note: keep this regex in single quotes to allow both " and ' inside the char class
    s = re.sub(r'[\,\.\!\?\:;，。！？：；\(\)\[\]\{\}"\'`~@#$%^&*_=+\\/]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def short_sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def extract_tasks(events: list[dict], existing_task_ids: set, existing_source_keys: set, state: dict) -> list[dict]:
    """Extract potential tasks from events."""
    tasks = []
    
    # Task patterns (Chinese and English)
    task_markers = [
        (r"TODO[:：]\s*(.+)", "todo"),
        (r"任务[:：]\s*(.+)", "task"),
        (r"帮我\s*(.+)", "request"),
        (r"我要\s*(.+)", "request"),
        (r"需要\s*(.+)", "request"),
        (r"做一个?\s*(.+)", "request"),
        (r"创建一个?\s*(.+)", "request"),
        (r"实现\s*(.+)", "request"),
        (r"写一个?\s*(.+)", "request"),
        (r"开发\s*(.+)", "request"),
        (r"调研\s*(.+)", "research"),
        (r"分析\s*(.+)", "analysis"),
        (r"测试\s*(.+)", "testing"),
        (r"修复\s*(.+)", "bugfix"),
        (r"优化\s*(.+)", "optimization"),
    ]
    
    for event in events:
        content = event["content"]
        
        # Try to match task patterns
        matched = None
        task_type = "general"
        
        for pattern, ttype in task_markers:
            m = re.search(pattern, content, re.IGNORECASE)
            if m:
                matched = m.group(1).strip()
                task_type = ttype
                break
        
        if not matched:
            continue
        
        # Generate stable IDs & keys
        task_hash = hashlib.sha1(f"{event['session_id']}:{event['line_offset']}:{matched[:50]}".encode()).hexdigest()[:12]
        task_id = f"intake-{task_hash}"
        
        # SourceKey for dedupe: stable hash of session+offset
        src = f"{event['session_id']}:{event['line_offset']}"
        source_key = "intake:" + hashlib.sha1(src.encode()).hexdigest()[:12]
        
        # Skip if already created (by ID or SourceKey)
        if task_id in existing_task_ids or task_id in [t["id"] for t in state.get("created_tasks", [])]:
            continue
        if source_key in existing_source_keys:
            continue
        
        # Determine AutoRun safety
        # Safe for AutoRun: local file ops, analysis, research, writing
        # Need user: external calls, config changes, deletions, messages
        safe_types = {"research", "analysis", "writing", "general"}
        autorun = task_type in safe_types and not any(kw in matched.lower() for kw in [
            "删除", "delete", "rm", "配置", "config", "发送", "send", "消息", "message",
            "重启", "restart", "安装", "install", "sudo", "root",
        ])
        
        # Determine priority
        priority = "P1"
        if any(kw in matched for kw in ["紧急", "urgent", "尽快", "ASAP", "P0", "P1"]):
            priority = "P0"
        elif any(kw in matched for kw in ["重要", "important", "high"]):
            priority = "P1"
        
        # Extract deliverables hint
        deliverables = "可交付成果（文档/代码/分析报告/配置变更等）"
        if "文档" in matched or "doc" in matched.lower():
            deliverables = "文档"
        elif "代码" in matched or "code" in matched.lower() or "脚本" in matched:
            deliverables = "代码/脚本"
        elif "报告" in matched or "report" in matched.lower():
            deliverables = "分析报告"
        elif "配置" in matched or "config" in matched.lower():
            deliverables = "配置变更"
        
        tasks.append({
            "id": task_id,
            "title": matched[:80],
            "type": task_type,
            "priority": priority,
            "autorun": autorun,
            "need_user": not autorun,
            "deliverables": deliverables,
            "source": "intake",
            "source_key": source_key,
            "session_id": event["session_id"],
            "offset": event["line_offset"],
            "timestamp": event["timestamp"],
            "excerpt": content[:200],
        })
    
    return tasks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions-dir", default="./sessions")
    ap.add_argument("--state-file", default="./memory/_state/task_intake.json")
    ap.add_argument("--tasks-file", default="./memory/tasks.md")
    ap.add_argument("--max-tasks", type=int, default=5, help="Max tasks to create per run")
    ap.add_argument("--dry-run", action="store_true", help="Don't create tasks, just report")
    ap.add_argument("--agent-id", default="", help="Current agent ID (main/tg-main)")
    ap.add_argument("--shared-registry", default="./shared-state/tasks-registry.json")
    ap.add_argument("--registry-lock", default="./shared-state/_tasks-registry.lock")
    args = ap.parse_args()
    
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    
    # Load state
    state = load_state(args.state_file)
    
    # Get existing task IDs + existing SourceKeys for dedupe
    existing_ids = set()
    existing_source_keys = set()
    tasks_text = ""
    if os.path.exists(args.tasks_file):
        tasks_text = open(args.tasks_file, "r", encoding="utf-8").read()
        for line in tasks_text.splitlines():
            if line.startswith("## ["):
                m = re.match(r"^## \[([^\]]+)\]", line)
                if m:
                    existing_ids.add(m.group(1))
        for line in tasks_text.splitlines():
            if line.startswith("- **SourceKey**:"):
                existing_source_keys.add(line.split(":",1)[1].strip())
    
    # Scan sessions
    events = scan_sessions(args.sessions_dir, state)
    
    if not events:
        result = {
            "action": "silent",
            "time": now,
            "reason": "no new events",
        }
        print(json.dumps(result, ensure_ascii=False))
        save_state(args.state_file, state)
        return 0
    
    # Extract tasks
    candidate_tasks = extract_tasks(events, existing_ids, existing_source_keys, state)

    if not candidate_tasks:
        result = {
            "action": "silent",
            "time": now,
            "events_scanned": len(events),
            "reason": "no task patterns matched",
        }
        print(json.dumps(result, ensure_ascii=False))
        save_state(args.state_file, state)
        return 0

    # Dry-run should NOT mutate shared registry nor local state
    if args.dry_run:
        tasks_preview = candidate_tasks[:args.max_tasks]
        result = {
            "action": "dry_run",
            "time": now,
            "events_scanned": len(events),
            "tasks_found": len(candidate_tasks),
            "tasks_to_create": len(tasks_preview),
            "tasks_attached": 0,
            "tasks": tasks_preview,
            "attached": [],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        save_state(args.state_file, state)
        return 0

    # Register with shared registry and filter duplicates
    tasks_to_create = []
    attached_tasks = []

    for t in candidate_tasks:
        # Determine owner agent based on channel/agent-id
        owner_agent = args.agent_id or "tg-main"
        if "tg-main" in args.sessions_dir:
            owner_agent = "tg-main"
        elif "main" in args.sessions_dir or "feishu" in args.sessions_dir.lower():
            owner_agent = "main"
        
        # Call shared registry to register/dedupe
        import subprocess
        cmd = [
            "python3", os.path.join(os.path.dirname(__file__), "task_registry.py"), "register",
            "--registry", args.shared_registry,
            "--lock", args.registry_lock,
            "--title", t["title"],
            "--task-type", t.get("type", "general"),
            "--owner-agent", owner_agent,
            "--intake-agent", owner_agent,
            "--source-channel", "telegram" if "tg-main" in args.sessions_dir else "feishu",
            "--session-id", t.get("session_id", ""),
            "--offset", str(t.get("offset", 0)),
            "--timestamp", t.get("timestamp", ""),
            "--summary", t.get("excerpt", "")[:200],
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            reg_output = json.loads(result.stdout) if result.stdout.strip() else {}
        except Exception:
            reg_output = {}
        
        if reg_output.get("action") == "attach_existing":
            attached_tasks.append({
                **t,
                "shared_task_id": reg_output.get("task_id"),
                "owner_agent": reg_output.get("owner_agent"),
                "mode": "attach",
            })
        else:
            tasks_to_create.append({
                **t,
                "shared_task_id": reg_output.get("task_id"),
                "owner_agent": owner_agent,
                "mode": "create",
            })
    
    if not tasks_to_create and not attached_tasks:
        result = {
            "action": "silent",
            "time": now,
            "events_scanned": len(events),
            "reason": "all tasks were duplicates",
        }
        print(json.dumps(result, ensure_ascii=False))
        save_state(args.state_file, state)
        return 0
    
    # Limit tasks to create
    tasks_to_create = tasks_to_create[:args.max_tasks]
    
    # Build result
    result = {
        "action": "create_tasks" if not args.dry_run else "dry_run",
        "time": now,
        "events_scanned": len(events),
        "tasks_found": len(candidate_tasks),
        "tasks_to_create": len(tasks_to_create),
        "tasks_attached": len(attached_tasks),
        "tasks": tasks_to_create,
        "attached": attached_tasks,
    }
    
    print(json.dumps(result, ensure_ascii=False, indent=2))
    
    # Update state
    for t in tasks_to_create:
        state["created_tasks"].append({"id": t["id"], "created_at": now})
    
    # Keep last 100 created tasks in state
    state["created_tasks"] = state["created_tasks"][-100:]
    
    save_state(args.state_file, state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
