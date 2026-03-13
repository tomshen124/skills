# BOOTSTRAP.md — {{AGENT_NAME}} Boot Contract

> Purpose: After /new, bring critical constraints + entry pointers into context.
> Keep this file minimal — detailed specs live in docs/ and TOOLS.md.

## Key Pointers

- Architecture: `docs/architecture.md`
- Cron Design Spec: `docs/cron-design-spec.md`
- Task Entry Template: `docs/task-entry-template.md`

## Runtime Contract

- **Only `AutoRun=true` tasks run automatically**
- **Notifications are minimal**: only on DONE / BLOCKED / Patrol alerts
- **Python: use `python3`**
- **Cross-agent: handoff only**, never auto-execute another agent's tasks

## Data Locations (SoT)

- Task board: `memory/tasks.md`
- Write lock: `memory/_state/TASKS.lock`
- Artifacts: `artifacts/tasks/<TASK_ID>/`
- Cron map + script inventory: see `TOOLS.md`

## Key Scripts

- Parse task board: `scripts/taskboard.py`
- Safe write-back: `scripts/taskboard_patch.py --lock memory/_state/TASKS.lock`
- Runner selection: `scripts/task_runner_plan.py`
- Review selection: `scripts/task_review_plan.py`
- Patrol scan: `scripts/task_patrol.py`

## HOT DIGEST (auto-updated)

- Updated: {{DATE}}
- Active tasks: (none yet)
