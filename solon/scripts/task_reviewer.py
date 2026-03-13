#!/usr/bin/env python3
"""Local deterministic reviewer for tg-main Task Engine.

Scope (P0):
- For tasks in State=review (AutoRun=true), verify artifact exists and is non-empty.
- PASS -> patch tasks.md State=done, Status='✅ 完成'
- REJECT -> patch tasks.md State=rework, Status='🔄 返工', Attempts+=1, Notes=reason

No messaging here; cron remains the place for minimal notifications if desired.

Usage:
  python3 scripts/task_reviewer.py run \
    --tasks memory/tasks.md \
    --lock memory/_state/TASKS.lock \
    --id 2026-... \
    [--pass-min-bytes 200]

Exit codes:
  0 ok
  1 task not found
  2 invalid state
  3 review failed
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def sh(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return p.returncode, p.stdout


def extract_task(tasks_path: str, task_id: str) -> dict:
    rc, out = sh([
        "python3",
        os.path.join(os.path.dirname(__file__), "taskboard_extract.py"),
        "--tasks",
        tasks_path,
        "--id",
        task_id,
    ])
    if rc != 0:
        return {"found": False, "raw": out}
    try:
        return json.loads(out)
    except Exception:
        return {"found": False, "raw": out}


def patch_task(tasks_path: str, lock_path: str, task_id: str, kv: dict[str, str]) -> None:
    cmd = [
        "python3",
        os.path.join(os.path.dirname(__file__), "taskboard_patch.py"),
        "patch",
        "--path",
        tasks_path,
        "--id",
        task_id,
    ]
    if lock_path:
        cmd += ["--lock", lock_path]
    for k, v in kv.items():
        cmd += ["--set", f"{k}={v}"]
    cmd += ["--touch-updated"]
    rc, out = sh(cmd)
    if rc != 0:
        raise RuntimeError(f"patch failed rc={rc}: {out}")


def boolish(v: str) -> bool:
    return (v or "").strip().lower() in {"true", "1", "yes", "y", "on"}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run")
    run.add_argument("--tasks", required=True)
    run.add_argument("--lock", default="")
    run.add_argument("--id", required=True)
    run.add_argument("--pass-min-bytes", type=int, default=200)

    args = ap.parse_args()

    task = extract_task(args.tasks, args.id)
    if not task.get("found"):
        print(json.dumps({"ok": False, "error": "task_not_found", "id": args.id}, ensure_ascii=False))
        return 1

    f = task.get("fields") or {}
    if not boolish(f.get("AutoRun", "")):
        print(json.dumps({"ok": False, "error": "not_autorun", "id": args.id}, ensure_ascii=False))
        return 2

    state = (f.get("State") or "").strip().lower()
    if state != "review":
        print(json.dumps({"ok": False, "error": "invalid_state", "state": state, "id": args.id}, ensure_ascii=False))
        return 2

    artifact = (f.get("Artifacts") or "").strip()
    if not artifact or not os.path.exists(artifact):
        # reject
        attempts = 0
        try:
            attempts = int((f.get("Attempts") or "0").strip())
        except Exception:
            attempts = 0
        attempts += 1
        patch_task(args.tasks, args.lock, args.id, {
            "State": "rework",
            "Status": "🔄 返工",
            "Attempts": str(attempts),
            "Notes": "REJECT: Artifacts 缺失或路径不存在，请 executor 先产出 artifacts 并回写 Artifacts 字段。",
        })
        print(json.dumps({"ok": True, "id": args.id, "decision": "REJECT", "attempts": attempts}, ensure_ascii=False))
        return 0

    size = os.path.getsize(artifact)
    if size < args.pass_min_bytes:
        attempts = 0
        try:
            attempts = int((f.get("Attempts") or "0").strip())
        except Exception:
            attempts = 0
        attempts += 1
        patch_task(args.tasks, args.lock, args.id, {
            "State": "rework",
            "Status": "🔄 返工",
            "Attempts": str(attempts),
            "Notes": f"REJECT: Artifacts 太小（{size} bytes < {args.pass_min_bytes}），请补充更完整的结果说明与验收项。",
        })
        print(json.dumps({"ok": True, "id": args.id, "decision": "REJECT", "attempts": attempts, "size": size}, ensure_ascii=False))
        return 0

    patch_task(args.tasks, args.lock, args.id, {
        "State": "done",
        "Status": "✅ 完成",
        "NeedUser": "false",
        "Result": f"PASS: artifacts ok ({size} bytes) @ {artifact}",
    })

    print(json.dumps({"ok": True, "id": args.id, "decision": "PASS", "artifact": artifact, "size": size}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
