#!/usr/bin/env python3
"""Patch memory/tasks.md safely.

This is a pragmatic line-based patcher:
- Finds task sections by header: '## [task-id] title'
- Replaces or inserts bullet fields of the form: '- **Key**: value'
- Optionally touches Updated to now.
- Can insert a new task block after a given task id (keeps file mostly as-is).

It avoids full reformatting: keeps the file mostly as-is.

Usage:
  python3 taskboard_patch.py patch \
    --path memory/tasks.md \
    --id 2026-03-11-xxx \
    --lock memory/_state/TASKS.lock \
    --set "State=in_progress" --set "NeedUser=false" \
    --touch-updated

  python3 taskboard_patch.py insert \
    --path memory/tasks.md \
    --lock memory/_state/TASKS.lock \
    --after-id 2026-03-11-xxx \
    --id 2026-03-11-new-task \
    --title "任务标题" \
    --field "Status=🟡 待启动（AutoRun）" \
    --field "AutoRun=true" --field "State=pending"

Exit codes:
  0 ok
  1 task not found
  2 parse error
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")

HDR_RE = re.compile(r"^##\s+\[(?P<id>[^\]]+)\]\s+(?P<title>.+?)\s*$")
FIELD_RE = re.compile(r"^\s*-\s+\*\*(?P<key>[^*]+)\*\*:\s*(?P<val>.*)\s*$")


def parse_kv(s: str) -> tuple[str, str]:
    if "=" not in s:
        raise ValueError(f"invalid: {s} (expected Key=Value)")
    k, v = s.split("=", 1)
    return k.strip(), v.strip()


def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def patch_task(lines: list[str], task_id: str, updates: dict[str, str], touch_updated: bool) -> tuple[list[str], bool]:
    # Locate task header line index
    start = None
    for i, line in enumerate(lines):
        m = HDR_RE.match(line)
        if m and m.group("id") == task_id:
            start = i
            break
    if start is None:
        return lines, False

    # Determine end of task block: next '## [' header or EOF
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if HDR_RE.match(lines[j]):
            end = j
            break

    block = lines[start:end]

    # Collect existing fields and their line indices (relative to block)
    key_to_idx: dict[str, int] = {}
    for bi, bline in enumerate(block):
        fm = FIELD_RE.match(bline)
        if fm:
            key_to_idx[fm.group("key").strip()] = bi

    if touch_updated:
        updates = dict(updates)
        updates["Updated"] = now_str()

    # Insert new fields after Status if present, else after Requested, else after header.
    insert_after = 0
    if "Status" in key_to_idx:
        insert_after = key_to_idx["Status"]
    elif "Requested" in key_to_idx:
        insert_after = key_to_idx["Requested"]

    insert_pos = insert_after + 1

    # Deterministic order: keep Updated last if present
    keys = list(updates.keys())
    if "Updated" in keys:
        keys = [k for k in keys if k != "Updated"] + ["Updated"]

    for k in keys:
        v = updates[k]
        new_line = f"- **{k}**: {v}"
        if k in key_to_idx:
            bi = key_to_idx[k]
            block[bi] = new_line
        else:
            block.insert(insert_pos, new_line)
            # Shift indices after insertion
            for kk in list(key_to_idx.keys()):
                if key_to_idx[kk] >= insert_pos:
                    key_to_idx[kk] += 1
            key_to_idx[k] = insert_pos
            insert_pos += 1

    new_lines = lines[:start] + block + lines[end:]
    return new_lines, True


def insert_task(
    lines: list[str],
    after_id: str,
    new_id: str,
    new_title: str,
    fields: dict[str, str],
) -> tuple[list[str], bool]:
    # Find insertion point: end of block of after_id
    start = None
    for i, line in enumerate(lines):
        m = HDR_RE.match(line)
        if m and m.group("id") == after_id:
            start = i
            break
    if start is None:
        return lines, False

    end = len(lines)
    for j in range(start + 1, len(lines)):
        if HDR_RE.match(lines[j]):
            end = j
            break

    # Build new task block
    block: list[str] = []
    block.append(f"## [{new_id}] {new_title}")

    # Keep a stable field order if caller doesn't provide Requested/Updated
    if "Status" in fields:
        block.append(f"- **Status**: {fields.pop('Status')}")
    if "Requested" in fields:
        block.append(f"- **Requested**: {fields.pop('Requested')}")
    if "Updated" in fields:
        block.append(f"- **Updated**: {fields.pop('Updated')}")

    # Then the rest (in insertion order of dict)
    for k, v in fields.items():
        block.append(f"- **{k}**: {v}")

    # Ensure a blank line before and after inserted block
    insert_lines = []
    if end > 0 and lines[end - 1].strip() != "":
        insert_lines.append("")
    insert_lines.extend(block)
    insert_lines.append("")

    new_lines = lines[:end] + insert_lines + lines[end:]
    return new_lines, True


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("patch")
    p.add_argument("--path", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--lock", default="", help="optional lock file path")
    p.add_argument("--set", action="append", default=[])
    p.add_argument("--touch-updated", action="store_true")

    ins = sub.add_parser("insert")
    ins.add_argument("--path", required=True)
    ins.add_argument("--lock", default="", help="optional lock file path")
    ins.add_argument("--after-id", required=True)
    ins.add_argument("--id", required=True)
    ins.add_argument("--title", required=True)
    ins.add_argument("--field", action="append", default=[])
    ins.add_argument("--touch-updated", action="store_true")

    args = ap.parse_args()

    lock_path = (getattr(args, "lock", "") or "").strip()
    lock_acquired = False

    def lock_acquire():
        nonlocal lock_acquired
        if not lock_path:
            return
        import subprocess

        rc = subprocess.call(
            [
                "python3",
                os.path.join(os.path.dirname(__file__), "lockfile.py"),
                "acquire",
                "--lock",
                lock_path,
                "--timeout",
                "60",
                "--stale-seconds",
                "7200",
            ]
        )
        if rc != 0:
            raise RuntimeError(f"lock acquire failed: {lock_path}")
        lock_acquired = True

    def lock_release():
        nonlocal lock_acquired
        if not lock_path or not lock_acquired:
            return
        import subprocess

        subprocess.call(
            [
                "python3",
                os.path.join(os.path.dirname(__file__), "lockfile.py"),
                "release",
                "--lock",
                lock_path,
            ]
        )
        lock_acquired = False

    try:
        lock_acquire()
        text = open(args.path, "r", encoding="utf-8").read()
        lines = text.splitlines()

        if args.cmd == "patch":
            updates: dict[str, str] = {}
            for s in args.set:
                k, v = parse_kv(s)
                updates[k] = v
            new_lines, ok = patch_task(lines, args.id, updates, args.touch_updated)
            if not ok:
                return 1

        elif args.cmd == "insert":
            fields: dict[str, str] = {}
            for s in args.field:
                k, v = parse_kv(s)
                fields[k] = v
            if args.touch_updated and "Updated" not in fields:
                fields["Updated"] = now_str()
            new_lines, ok = insert_task(lines, args.after_id, args.id, args.title, fields)
            if not ok:
                return 1

        else:
            return 2

        out = "\n".join(new_lines) + ("\n" if text.endswith("\n") else "")
        with open(args.path, "w", encoding="utf-8") as f:
            f.write(out)
        return 0

    finally:
        lock_release()


if __name__ == "__main__":
    raise SystemExit(main())
