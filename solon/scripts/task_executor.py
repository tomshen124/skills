#!/usr/bin/env python3
"""Local deterministic task executor for tg-main Task Engine.

Why this exists:
- Cron agentTurn + sessions_spawn proved unstable (gateway timeouts / cross-session visibility).
- This script executes *without* spawning subagents.

Current scope (P0):
- Produce a minimal artifact markdown file under artifacts/tasks/<TASK_ID>/
- Patch tasks.md -> State=review, Status='🔎 待审核', Artifacts=<artifact_path>

It is intentionally conservative: no external calls, no messaging, no config changes.

Usage:
  python3 scripts/task_executor.py run \
    --tasks memory/tasks.md \
    --lock memory/_state/TASKS.lock \
    --id 2026-... \
    [--artifact-name result.md]

Exit codes:
  0 ok
  1 task not found
  2 invalid task state
  3 execution error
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


def choose_artifacts_dir(task: dict) -> str:
    fields = (task.get("fields") or {})
    # Preferred explicit field
    ad = (fields.get("ArtifactsDir") or "").strip()
    if ad:
        return ad
    # Default convention
    return f"./artifacts/tasks/{task['id']}/"


def render_markdown(task: dict) -> str:
    title = task.get("title") or task.get("id")
    f = task.get("fields") or {}

    notes = (f.get("Notes") or "").strip()
    goal = (f.get("Goal") or "").strip()
    definition = (f.get("Definition") or "").strip()

    def pick(key: str) -> str:
        return (f.get(key) or "").strip()

    body_lines: list[str] = []
    body_lines.append(f"# {title}")
    body_lines.append("")
    body_lines.append(f"**生成时间**: {now_str()}")
    body_lines.append(f"**任务 ID**: {task.get('id')}")
    body_lines.append("**Executor**: scripts/task_executor.py (deterministic)")
    body_lines.append("")

    if goal:
        body_lines.append("## Goal")
        body_lines.append(goal)
        body_lines.append("")

    if definition:
        body_lines.append("## Definition")
        body_lines.append(definition)
        body_lines.append("")

    if notes:
        body_lines.append("## Notes")
        body_lines.append(notes)
        body_lines.append("")

    hint = (title + "\n" + notes + "\n" + goal).lower()

    # Specialized deterministic handler: acceptance PPT refine
    if any(k in hint for k in ["验收", "汇报", "ppt", "逐页"]):
        inp = pick("Inputs")
        # Extract local file path from 'Inputs'
        local_path = ""
        if "LocalFile:" in inp:
            local_path = inp.split("LocalFile:", 1)[1].strip()
        elif inp and os.path.exists(inp):
            local_path = inp
        elif inp and "memory/_inputs/" in inp:
            # allow relative mention
            candidate = inp.strip()
            if not candidate.startswith("/"):
                candidate =  os.path.join(os.environ.get("SOLON_WORKSPACE", "."), candidate.lstrip("./"))
            if os.path.exists(candidate):
                local_path = candidate

        src = ""
        if local_path and os.path.exists(local_path):
            with open(local_path, "r", encoding="utf-8") as rf:
                src = rf.read()

        body_lines.append("## 输出：7页逐页细化（验收汇报型）")
        body_lines.append("")
        body_lines.append("说明：每页按【目的 / 建议讲述要点 / 需要的证据素材 / 风险提示】组织。")
        body_lines.append("")

        pages = [
            ("项目建设范围与目标", "范围框死：我们建了什么、覆盖哪些业务链路、与哪些中台协同"),
            ("项目整体建设进展", "证明过程闭环：立项→设计→开发→上线→稳定运行"),
            ("当前完成情况总览", "管理视角汇总：完成/测试中/外部协同/待补录口径"),
            ("分模块完成情况", "按业务域归纳能力，不逐条念功能清单"),
            ("上线运行及应用成效", "用数据证明“已跑起来且有效”"),
            ("当前待收口事项", "风险前置：把未收口点列清楚、给Owner/计划"),
            ("结论与下一步工作", "形成统一口径：已完成主体建设，进入收口完善"),
        ]

        # Pull useful facts from source if present
        facts: list[str] = []
        for line in (src.splitlines() if src else []):
            if any(x in line for x in ["2023", "2024", "2025", "母课", "课程发布", "学生", "教师", "毕业", "选课"]):
                facts.append(line.strip())
        facts = [x for x in facts if x][:30]

        for i, (name, purpose) in enumerate(pages, 1):
            body_lines.append(f"### {i}. {name}")
            body_lines.append(f"- 目的：{purpose}")
            body_lines.append("- 建议讲述要点：")
            if i == 1:
                body_lines.append("  - 覆盖招、录、教、学、测、考、评；打通招生/学籍/教学计划/选课/学习/考试/成绩/毕业链路")
                body_lines.append("  - 与统一门户、课程中台、考试中台协同（点到即可）")
            elif i == 2:
                body_lines.append("  - 时间线：2023.11招标→2023.12启动→2024.03.15首版上线→2024.08稳定版→2024.09培训投用")
            elif i == 3:
                body_lines.append("  - 口径建议：已完成21项；测试中1项（学期开考业务控制）；外部协同1项（学费设置/对接财务）")
                body_lines.append("  - 其余统一表述：已完成开发，处于联调确认/口径核验/验收资料补充阶段")
            elif i == 4:
                body_lines.append("  - 教务基础能力 / 学生与学籍 / 教学运行与考核协同 / 业务管控与工作台 / 学生服务端")
                body_lines.append("  - 每个模块用1句总结 + 1张代表性截图（拼图）")
            elif i == 5:
                body_lines.append("  - 强调已支撑多个学期真实业务运行（2024春/2024秋/2025春）")
                body_lines.append("  - 用你们系统后台统计/报表截图背书（给来源）")
            elif i == 6:
                body_lines.append("  - 学期开考业务控制：测试验证中，待最终确认")
                body_lines.append("  - 学费设置：待财务条线对接确认业务规则")
                body_lines.append("  - 状态补录：空白状态项统一补录口径，避免被解读为未完成")
            elif i == 7:
                body_lines.append("  - 主体建设完成、核心链路上线运行")
                body_lines.append("  - 下一步：测试验证/跨系统联调/状态补录/验收材料整理")

            body_lines.append("- 需要的证据素材：")
            body_lines.append("  - 关键截图/报表/里程碑记录/功能进度汇总表（不要贴原始大表）")
            body_lines.append("- 风险提示：")
            body_lines.append("  - 若原始功能进度表状态空白较多，务必先补录再出最终口径")
            body_lines.append("")

        body_lines.append("## 可选：扩展到12-15页（终验版）建议增补页")
        body_lines.append("- 交付物清单对照（合同/里程碑/版本/链接）")
        body_lines.append("- 缺陷与关闭率（P0/P1/P2）")
        body_lines.append("- 非功能：性能/安全/稳定性/审计（按要求选）")
        body_lines.append("- 上线与回滚/运维交接（SOP/监控/告警）")
        body_lines.append("- 风险与Next（含Owner与日期）")
        body_lines.append("")

        if facts:
            body_lines.append("## 从输入源提取的可用事实线索（供填充PPT）")
            for x in facts[:20]:
                body_lines.append(f"- {x}")
            body_lines.append("")

    # If it looks like an optimization checklist request, output a simple scaffold
    elif any(k in hint for k in ["优化", "checklist", "p0", "p1", "p2"]):
        body_lines.append("## 输出（Scaffold）")
        body_lines.append("")
        body_lines.append("### P0")
        body_lines.append("- [ ] （待补充）")
        body_lines.append("")
        body_lines.append("### P1")
        body_lines.append("- [ ] （待补充）")
        body_lines.append("")
        body_lines.append("### P2")
        body_lines.append("- [ ] （待补充）")
        body_lines.append("")

    # Always include a machine-friendly footer for reviewer
    body_lines.append("---")
    body_lines.append("## Meta")
    body_lines.append(f"- Updated: {now_str()}")
    if pick("ExecutorSpec"):
        body_lines.append(f"- ExecutorSpec: {pick('ExecutorSpec')}")

    return "\n".join(body_lines).rstrip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run")
    run.add_argument("--tasks", required=True)
    run.add_argument("--lock", default="")
    run.add_argument("--id", required=True)
    run.add_argument("--artifact-name", default="result.md")

    args = ap.parse_args()

    task = extract_task(args.tasks, args.id)
    if not task.get("found"):
        print(json.dumps({"ok": False, "error": "task_not_found", "id": args.id}, ensure_ascii=False))
        return 1

    fields = task.get("fields") or {}
    if not boolish(fields.get("AutoRun", "")):
        print(json.dumps({"ok": False, "error": "not_autorun", "id": args.id}, ensure_ascii=False))
        return 2

    state = (fields.get("State") or "").strip().lower()
    if state not in {"in_progress", "pending", "rework"}:
        print(json.dumps({"ok": False, "error": "invalid_state", "state": state, "id": args.id}, ensure_ascii=False))
        return 2

    artifacts_dir = choose_artifacts_dir(task)
    os.makedirs(artifacts_dir, exist_ok=True)

    artifact_path = os.path.join(artifacts_dir, args.artifact_name)
    md = render_markdown(task)
    with open(artifact_path, "w", encoding="utf-8") as f:
        f.write(md)

    patch_task(
        args.tasks,
        args.lock,
        args.id,
        {
            "State": "review",
            "Status": "🔎 待审核",
            "Artifacts": artifact_path,
            "ArtifactsDir": artifacts_dir.rstrip("/") + "/",
        },
    )

    print(json.dumps({
        "ok": True,
        "id": args.id,
        "state": "review",
        "artifact": artifact_path,
        "message": f"executor ok | {args.id} -> review",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
