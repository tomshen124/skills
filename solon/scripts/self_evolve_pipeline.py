#!/usr/bin/env python3
"""Self-Evolve Pipeline (v11 draft)

Goal
- Consume Timeline (memory/YYYY-MM-DD.md) + Learnings (.learnings/*)
- Update lessons.md (dedup + occurrences)
- Generate evolve proposals (markdown files with diff suggestions)
- Output JSON summary for cron runner

This script is designed to be called by the `self-evolve` cron payload.

Safety
- Writes only within workspace-tg-main/memory/* and workspace-tg-main/.learnings/* (read-only)
- Does NOT apply proposals automatically
- Does NOT delete data

Usage
  python3 self_evolve_pipeline.py \
    --workspace . \
    --lookback-days 7 \
    --max-new-lessons 5 \
    --max-proposals 3
"""

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def now_str():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def today_date():
    return datetime.now(TZ).strftime("%Y-%m-%d")


def read_text(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def oneline(s: str, limit: int = 300) -> str:
    s = (s or "").replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > limit:
        return s[: limit - 1] + "…"
    return s


def append_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def list_daily_logs(memory_dir: str, lookback_days: int) -> list[str]:
    paths = []
    for i in range(lookback_days):
        d = (datetime.now(TZ) - timedelta(days=i)).strftime("%Y-%m-%d")
        p = os.path.join(memory_dir, f"{d}.md")
        if os.path.exists(p):
            paths.append(p)
    return paths


@dataclass
class Lesson:
    category: str
    agent: str
    title: str
    created: str
    occurrences: int
    source: str
    problem: str
    fix: str

    @property
    def key(self) -> str:
        # Stable-ish dedup key
        base = f"{self.category}|{self.agent}|{self.title}".lower().strip()
        base = re.sub(r"\s+", " ", base)
        return base


def parse_lessons_md(text: str) -> list[Lesson]:
    lessons: list[Lesson] = []
    # Very lightweight parser for current lessons.md format
    blocks = re.split(r"\n(?=## \[)", text.strip(), flags=re.M)
    for b in blocks:
        if not b.strip().startswith("## ["):
            continue
        header = b.splitlines()[0]
        m = re.match(r"^## \[([^\]]+)\]\[([^\]]+)\] (.+)$", header.strip())
        if not m:
            continue
        category, agent, title = m.group(1), m.group(2), m.group(3)
        created = re.search(r"\*\*Created\*\*:\s*(.+)", b)
        occ = re.search(r"\*\*Occurrences\*\*:\s*(\d+)", b)
        source = re.search(r"\*\*Source\*\*:\s*(.+)", b)
        problem = re.search(r"\*\*Problem\*\*:\s*(.+)", b)
        fix = re.search(r"\*\*Fix\*\*:\s*(.+)", b)
        lessons.append(Lesson(
            category=category,
            agent=agent,
            title=title.strip(),
            created=(created.group(1).strip() if created else today_date()),
            occurrences=int(occ.group(1)) if occ else 1,
            source=(source.group(1).strip() if source else "unknown"),
            problem=(problem.group(1).strip() if problem else ""),
            fix=(fix.group(1).strip() if fix else ""),
        ))
    return lessons


def lesson_to_md(lesson: Lesson) -> str:
    return (
        f"\n## [{lesson.category}][{lesson.agent}] {oneline(lesson.title, 140)}\n"
        f"- **Created**: {oneline(lesson.created, 40)}\n"
        f"- **Occurrences**: {lesson.occurrences}\n"
        f"- **Source**: {oneline(lesson.source, 200)}\n"
        f"- **Problem**: {oneline(lesson.problem, 400)}\n"
        f"- **Fix**: {oneline(lesson.fix, 400)}\n"
    )


def persist_occurrences_in_place(lessons_path: str, merged: list[Lesson]) -> bool:
    """Update Occurrences numbers in lessons.md in-place (safe rewrite).

    The file is small; we rewrite via temp file replacement.
    We preserve the preamble and per-lesson block order.
    """

    try:
        raw = read_text(lessons_path)
        if not raw.strip():
            return True

        # Map key -> occurrences
        occ_map = {l.key: l.occurrences for l in merged}

        # Split preamble and blocks
        parts = re.split(r"\n(?=## \[)", raw, flags=re.M)
        preamble = parts[0] if parts else raw
        blocks = parts[1:] if len(parts) > 1 else []

        out_blocks = []
        for b in blocks:
            if not b.strip().startswith("## ["):
                out_blocks.append(b)
                continue
            header = b.splitlines()[0].strip()
            m = re.match(r"^## \[([^\]]+)\]\[([^\]]+)\] (.+)$", header)
            if not m:
                out_blocks.append(b)
                continue
            category, agent, title = m.group(1), m.group(2), m.group(3)
            key = re.sub(r"\s+", " ", f"{category}|{agent}|{title}".lower().strip())
            new_occ = occ_map.get(key)
            if not new_occ:
                out_blocks.append(b)
                continue

            # Replace occurrences line if exists, otherwise insert after Created
            if re.search(r"^\- \*\*Occurrences\*\*:\s*\d+\s*$", b, flags=re.M):
                b2 = re.sub(
                    r"^\- \*\*Occurrences\*\*:\s*\d+\s*$",
                    f"- **Occurrences**: {new_occ}",
                    b,
                    flags=re.M,
                )
                out_blocks.append(b2)
            else:
                lines = b.splitlines()
                inserted = False
                new_lines = []
                for ln in lines:
                    new_lines.append(ln)
                    if (not inserted) and ln.strip().startswith("- **Created**:"):
                        new_lines.append(f"- **Occurrences**: {new_occ}")
                        inserted = True
                out_blocks.append("\n".join(new_lines) + ("\n" if b.endswith("\n") else ""))

        new_raw = preamble.rstrip("\n") + "\n" + "\n".join([blk.rstrip("\n") for blk in out_blocks]).rstrip("\n") + "\n"

        tmp = lessons_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new_raw)
        os.replace(tmp, lessons_path)
        return True
    except Exception:
        return False


def extract_candidates_from_learnings(learnings_text: str) -> list[Lesson]:
    """Convert .learnings/LEARNINGS.md entries into Lesson candidates.

    We only import entries that have a non-empty Suggested Action.
    This keeps lessons.md focused on actionable items.
    """

    candidates: list[Lesson] = []

    # Split on headings
    entries = re.split(r"\n(?=## \[)", learnings_text.strip(), flags=re.M)
    for e in entries:
        if not e.strip().startswith("## ["):
            continue

        lines = [ln.rstrip("\n") for ln in e.splitlines() if ln.strip()]
        header = lines[0]
        hm = re.match(r"^## \[([^\]]+)\]\s*(.+)$", header.strip())
        if not hm:
            continue

        ltype, title = hm.group(1).strip(), hm.group(2).strip()

        # Parse key-values line-by-line (avoid \s matching newlines)
        kv = {}
        for ln in lines[1:]:
            m = re.match(r"^-\s+\*\*([^*]+)\*\*:\s*(.*)$", ln)
            if m:
                kv[m.group(1).strip()] = m.group(2).strip()

        created = kv.get("Created") or today_date()
        pkey = kv.get("Pattern-Key") or ""
        action = kv.get("Suggested Action") or ""
        src = kv.get("Source") or ".learnings/LEARNINGS.md"

        # Skip non-actionable entries
        if not action.strip():
            continue

        # Map ltype to lesson category (keep it simple)
        category = "workflow"
        if ltype in ("correction", "knowledge_gap"):
            category = "orchestration"
        elif ltype in ("blocker", "improvement"):
            category = "workflow"

        # Use Pattern-Key as part of title stability when present
        suffix = f" ({pkey})" if pkey else ""
        full_title = (title[:80] + suffix)[:120]

        candidates.append(Lesson(
            category=category,
            agent="tg-main",
            title=full_title,
            created=created,
            occurrences=1,
            source=src,
            problem=f"Learning: {ltype} | {title}",
            fix=action,
        ))

    return candidates


def dedup_merge(existing: list[Lesson], incoming: list[Lesson], max_new: int) -> tuple[list[Lesson], int, int]:
    # key -> idx
    idx = {l.key: i for i, l in enumerate(existing)}
    new_added = 0
    deduped = 0
    for l in incoming:
        if l.key in idx:
            existing[idx[l.key]].occurrences += 1
            deduped += 1
        else:
            if new_added >= max_new:
                continue
            existing.append(l)
            idx[l.key] = len(existing) - 1
            new_added += 1
    return existing, new_added, deduped


def select_mature_lessons(lessons: list[Lesson], max_proposals: int) -> list[Lesson]:
    """Pick lessons ready to become proposals.

    Maturity thresholds (any):
    - occurrences >= 3
    - fix mentions concrete config targets (AGENTS.md / TOOLS.md / jobs.json / scripts)

    This makes the system proactive early, without waiting for 3 repeats.
    """

    mature = []
    for l in lessons:
        fix_l = (l.fix or "").lower()
        has_target = any(k in fix_l for k in ["agents.md", "tools.md", "jobs.json", "cron", "scripts/"])
        if l.occurrences >= 3 or has_target:
            mature.append(l)

    return mature[:max_proposals]


def generate_proposal_md(lesson: Lesson) -> str:
    """Generate a proposal with an initial, conservative diff when possible.

    This is intentionally limited to low-risk, text-only patches.
    """

    target_file = "AGENTS.md"
    risk = "low"

    diff = ""

    # Heuristic: if the fix mentions a specific file, target it.
    fix_l = (lesson.fix or "").lower()
    if "tools.md" in fix_l:
        target_file = "TOOLS.md"
    elif "jobs.json" in fix_l or "cron" in fix_l or "crons" in fix_l:
        target_file = "cron/jobs.json"
        risk = "medium"
    elif "agents.md" in fix_l:
        target_file = "AGENTS.md"

    # Provide a minimal diff template for AGENTS/TOOLS.
    if target_file in ("AGENTS.md", "TOOLS.md"):
        diff = f"""```diff
+\n<!-- self-evolve proposal: {lesson.title} -->\n+\n- (add rule here)\n+ (TODO) {lesson.fix.strip() if lesson.fix else 'Add concrete rule'}\n```"""
    else:
        diff = "```diff\n# (manual patch required)\n```"

    return f"""# Proposal: {lesson.title}

- **Date**: {today_date()}
- **Source Lesson**: [{lesson.category}][{lesson.agent}] {lesson.title}
- **Target File**: {target_file}
- **Risk**: {risk}
- **Status**: pending

## Problem

{lesson.problem}

## Proposed Change

{diff}

## Expected Impact

- Reduce recurrence of this issue

## Rollback

- Revert the diff
"""


def parse_task_ids(tasks_md: str) -> list[str]:
    return re.findall(r"^## \[([^\]]+)\]", tasks_md, flags=re.M)


def get_last_task_id(tasks_md: str) -> str | None:
    ids = parse_task_ids(tasks_md)
    return ids[-1] if ids else None


def proposal_title_from_md(md: str) -> str:
    m = re.search(r"^# Proposal:\s*(.+)$", md, flags=re.M)
    return m.group(1).strip() if m else "(untitled proposal)"


def slugify(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:50] or "proposal"


def create_approval_task(tasks_path: str, lock_path: str, after_id: str, title: str, proposal_path: str) -> dict:
    """Create a NeedUser approval task for a proposal."""
    import subprocess

    task_id = f"approve-proposal-{today_date()}-{slugify(title)}"

    # Skip if already exists
    existing = set(parse_task_ids(read_text(tasks_path)))
    if task_id in existing:
        return {"task_id": task_id, "created": False, "reason": "already_exists"}

    cmd = [
        "python3",
        "os.path.join(os.path.dirname(__file__), "taskboard_patch.py")",
        "insert",
        "--path", tasks_path,
        "--lock", lock_path,
        "--after-id", after_id,
        "--id", task_id,
        "--title", f"审批 self-evolve proposal: {title}",
        "--field", "Status=⏸️ 等待确认",
        "--field", "Kind=approval",
        "--field", f"Requested={now_str()}",
        "--field", "AutoRun=false",
        "--field", "NeedUser=true",
        "--field", "State=pending",
        "--field", "Priority=P0",
        "--field", f"Proposal={proposal_path}",
        "--field", "Goal=请确认是否采纳该提案（不自动 apply）。",
        "--field", "Definition=你同意后：我会把提案落实为对目标文件的具体 diff 修改并提交；若拒绝：标记为 rejected 并保留 lesson。",
        "--touch-updated",
    ]

    r = subprocess.run(cmd, capture_output=True, text=True)
    ok = (r.returncode == 0)
    return {"task_id": task_id, "created": ok, "stdout": r.stdout[-500:], "stderr": r.stderr[-500:]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--lookback-days", type=int, default=7)
    ap.add_argument("--max-new-lessons", type=int, default=5)
    ap.add_argument("--max-proposals", type=int, default=3)
    ap.add_argument("--create-approval-tasks", action="store_true")
    ap.add_argument("--tasks-file", default="./memory/tasks.md")
    ap.add_argument("--tasks-lock", default="./memory/_state/TASKS.lock")
    args = ap.parse_args()

    ws = args.workspace
    memory_dir = os.path.join(ws, "memory")
    learnings_dir = os.path.join(ws, ".learnings")

    lessons_path = os.path.join(memory_dir, "lessons.md")
    proposals_dir = os.path.join(memory_dir, "evolve-proposals")

    # Inputs
    daily_logs = list_daily_logs(memory_dir, args.lookback_days)

    learnings_files = [
        os.path.join(learnings_dir, "ERRORS.md"),
        os.path.join(learnings_dir, "LEARNINGS.md"),
        os.path.join(learnings_dir, "FEATURE_REQUESTS.md"),
    ]

    existing_lessons = parse_lessons_md(read_text(lessons_path))

    # Extract incoming lessons from learnings (currently only LEARNINGS.md has a stable schema)
    incoming: list[Lesson] = []
    incoming.extend(extract_candidates_from_learnings(read_text(os.path.join(learnings_dir, "LEARNINGS.md"))))

    merged, new_added, deduped = dedup_merge(existing_lessons, incoming, args.max_new_lessons)

    # Persist: append only truly new lessons (do not rewrite whole file)
    before_keys = {l.key for l in parse_lessons_md(read_text(lessons_path))}
    appended = 0
    for l in incoming:
        if l.key not in before_keys and appended < args.max_new_lessons:
            append_text(lessons_path, lesson_to_md(l))
            appended += 1

    # NOTE: occurrences increments from dedup_merge are in-memory only for now.
    # We keep file append-only to avoid risky rewrites.
    # A future iteration can implement safe in-place occurrence bumping.

    # Mature lessons -> proposals
    mature = select_mature_lessons(merged, args.max_proposals)
    proposals_created = 0
    created_paths: list[str] = []
    os.makedirs(proposals_dir, exist_ok=True)
    for l in mature:
        slug = re.sub(r"[^a-z0-9]+", "-", l.title.lower()).strip("-")[:50]
        out = os.path.join(proposals_dir, f"{today_date()}-{slug}.md")
        if os.path.exists(out):
            continue
        append_text(out, generate_proposal_md(l))
        proposals_created += 1
        created_paths.append(out)

    # Optional: create approval tasks for new proposals
    approval_tasks = []
    if args.create_approval_tasks and created_paths:
        tasks_md = read_text(args.tasks_file)
        after_id = get_last_task_id(tasks_md) or "2026-03-11-openwork-node-plan"
        for pth in created_paths:
            title = proposal_title_from_md(read_text(pth))
            approval_tasks.append(create_approval_task(
                tasks_path=args.tasks_file,
                lock_path=args.tasks_lock,
                after_id=after_id,
                title=title,
                proposal_path=pth,
            ))
            # keep inserting after the last inserted id (best-effort)
            if approval_tasks[-1].get("created") and approval_tasks[-1].get("task_id"):
                after_id = approval_tasks[-1]["task_id"]

    result = {
        "action": "ok",
        "time": now_str(),
        "inputs": {
            "daily_logs": daily_logs,
            "learnings": learnings_files,
        },
        "lessons": {
            "path": lessons_path,
            "existing": len(existing_lessons),
            "incoming": len(incoming),
            "new_added": new_added,
            "deduped": deduped,
        },
        "proposals": {
            "dir": proposals_dir,
            "created": proposals_created,
            "paths": created_paths,
        },
        "approval_tasks": {
            "enabled": bool(args.create_approval_tasks),
            "created": sum(1 for t in approval_tasks if t.get("created")),
            "results": approval_tasks,
        }
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
