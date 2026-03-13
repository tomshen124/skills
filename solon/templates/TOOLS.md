# TOOLS.md — {{AGENT_NAME}} Local Notes

> Environment config, script inventory, path conventions.

## Python

- Use `python3` (not `python`) for all scripts.

## Path Conventions

| Type | Path | Description |
|------|------|-------------|
| Workspace | `{{WORKSPACE_PATH}}` | Agent workspace root |
| Sessions | `{{SESSIONS_PATH}}` | Session logs directory |
| Tasks | `memory/tasks.md` | Task board (L1 SoT) |
| Timeline | `memory/YYYY-MM-DD.md` | Daily timeline (L3) |
| Learning | `.learnings/` | Self-evolution input (L2) |
| Artifacts | `artifacts/tasks/` | Task deliverables |
| Scripts | `scripts/` | Task Engine scripts |
| State | `memory/_state/` | Cron state files |

## Notification

- **Target**: `{{NOTIFY_TARGET}}` (group/channel for status alerts)
- **Strategy**: Status mirror only (no content/logs)
- **Alert triggers**: disk ≥80%, task blocked, self-evolve report

## Cron Map

| Cron | Interval | Purpose | Notification |
|------|----------|---------|--------------|
| `solon-task-intake` | 5min | Scan sessions, extract tasks | Silent |
| `solon-task-runner` | 5min | Execute AutoRun tasks | Silent |
| `solon-task-review` | 5min | Validate deliverables | Silent |
| `solon-task-patrol` | 5min | Detect stuck tasks | Dedup alert (30min cooldown) |
| `solon-task-reflect` | 10min | Post-completion reflection | Silent |
| `memory-hourly` | hourly | Incremental session capture | Silent |
| `memory-daily` | daily | Distill daily facts | Silent |
| `memory-weekly` | weekly | Promote to MEMORY.md | Silent |
| `disk-watch` | 10min | Disk monitoring (≥80% alert) | Alert |
| `self-evolve` | daily | Learning → improvement proposals | Report |

## Script Inventory

| Script | Purpose | State File | Lock |
|--------|---------|------------|------|
| `taskboard.py` | Parse task board | — | — |
| `taskboard_patch.py` | Safe write-back | — | TASKS.lock |
| `taskboard_extract.py` | Extract task fields | — | — |
| `task_intake.py` | Scan sessions for tasks | `_state/task_intake.json` | TASKS.lock |
| `task_runner_plan.py` | Compute runnable tasks | — | — |
| `task_executor.py` | Execute AutoRun tasks | — | TASKS.lock |
| `task_reviewer.py` | Validate deliverables | — | TASKS.lock |
| `task_review_plan.py` | Compute reviewable tasks | — | — |
| `task_reflect.py` | Post-completion reflection | `_state/task_reflect.json` | TASKS.lock |
| `task_patrol.py` | Detect stuck tasks | `_state/task_patrol.json` | — |
| `queue_watch.py` | Queue change detection | `_state/queue_watch.json` | — |
| `disk_watch.py` | Disk monitoring | `_state/disk_watch.json` | — |
| `retention_report.py` | Retention policy report | `_state/retention.json` | — |
| `self_evolve_pipeline.py` | Self-evolution pipeline | `_state/self_evolve.json` | TASKS.lock |

## Task Board Size Management

Target: < 50 lines / 2KB (soft limit)

- Completed tasks → move to Completed section (keep recent 10)
- Completed > 3 days → compress to single-line summary
- Always backup before compression
