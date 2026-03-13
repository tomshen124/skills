---
name: solon
description: >
  Autonomous agent governance engine for OpenClaw. Provides a complete
  Task Engine (intake→runner→review→reflect→patrol), 4-layer memory stack,
  self-evolution pipeline, multi-agent handoff, and cron orchestration.
  Install to give your agent self-managing, self-improving capabilities.

  **Use when**:
  (1) You want your agent to automatically detect, execute, and review tasks
  (2) You need structured memory (tasks → learnings → timeline → long-term)
  (3) You run multiple agents that need to hand off work to each other
  (4) You want your agent to learn from mistakes and evolve its behavior
  (5) You need cron-driven automation with safety controls
---

# Solon — Autonomous Agent Governance Engine

> *Named after the ancient Athenian lawgiver who established democratic governance.*

## What is Solon?

Solon is a complete governance system for OpenClaw agents. It turns a reactive
chatbot into a self-managing, self-improving autonomous agent with:

- **Task Engine**: Automatic task detection, execution, review, and reflection
- **4-Layer Memory**: Structured memory from short-term tasks to long-term facts
- **Self-Evolution**: Learn from mistakes, generate improvement proposals
- **Multi-Agent Handoff**: Cross-agent task dispatch with deduplication and ack
- **Cron Orchestration**: Safe, idempotent automation with security classification

## Quick Start

### 1. Run setup

```bash
cd solon/
chmod +x setup.sh
./setup.sh /path/to/your/openclaw/workspace
```

### 2. Customize templates

Edit the generated files in your workspace:
- `AGENTS.md` — Set your agent name, channel, routing rules
- `TOOLS.md` — Configure paths, cron schedule, notification targets
- `BOOTSTRAP.md` — Set key document pointers

### 3. Configure crons

Copy `examples/openclaw-cron.json` entries into your OpenClaw cron config.
Adjust intervals and agent IDs to match your setup.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│              Agent Control Plane                     │
├─────────────────────────────────────────────────────┤
│  Task Engine                                         │
│  ├── Intake (detect tasks from sessions)             │
│  ├── Runner (select + execute AutoRun tasks)         │
│  ├── Review (validate deliverables)                  │
│  ├── Reflect (extract learnings, update timeline)    │
│  └── Patrol (detect stuck tasks, alert)              │
├─────────────────────────────────────────────────────┤
│  4-Layer Memory Stack                                │
│  ├── L1: tasks.md + artifacts/ (delivery loop)       │
│  ├── L2: .learnings/ (self-evolution input)          │
│  ├── L3: memory/YYYY-MM-DD.md (daily timeline)      │
│  └── L4: MEMORY.md (long-term facts, 80-line cap)   │
├─────────────────────────────────────────────────────┤
│  Self-Evolution                                      │
│  └── Scan errors → Extract lessons → Proposals       │
├─────────────────────────────────────────────────────┤
│  Multi-Agent Collaboration (optional)                │
│  ├── Registry (shared task ownership)                │
│  ├── Dispatcher (cross-agent task dispatch)           │
│  └── Handoff Ack (automatic status sync)             │
└─────────────────────────────────────────────────────┘
```

## File Reference

| File | Purpose |
|------|---------|
| `templates/AGENTS.md` | Agent behavior rules, routing, governance roles |
| `templates/TOOLS.md` | Environment config, script inventory, cron map |
| `templates/BOOTSTRAP.md` | Boot contract, key pointers, hot digest |
| `templates/MEMORY.md` | Long-term memory template with write gate |
| `scripts/*.py` | All Task Engine + governance scripts |
| `docs/` | Design specs and architecture docs |
| `examples/` | Sample configs and directory layouts |

## Modules

### Task Engine

The core automation loop:

1. **Intake** (`task_intake.py`): Scans session logs, detects task patterns, writes to `tasks.md`
2. **Runner** (`task_runner_plan.py` + `task_executor.py`): Selects AutoRun=true tasks, executes them
3. **Review** (`task_review_plan.py` + `task_reviewer.py`): Validates deliverables against acceptance criteria
4. **Reflect** (`task_reflect.py`): Extracts learnings from completed/failed tasks
5. **Patrol** (`task_patrol.py`): Detects stuck tasks, sends deduplicated alerts

### Memory Stack

| Layer | Source of Truth | Write Rule |
|-------|----------------|------------|
| L1 | `memory/tasks.md` | Task status, artifacts, acceptance |
| L2 | `.learnings/` | Actionable learning entries only |
| L3 | `memory/YYYY-MM-DD.md` | Decisions, conclusions, config changes |
| L4 | `MEMORY.md` | 80-line cap, 4-criteria promotion gate |

### Self-Evolution

`self_evolve_pipeline.py` scans session logs for errors, corrections, and
patterns, then generates improvement proposals for human review.

### Multi-Agent Handoff

For multi-agent setups:
- `task_registry.py`: Shared task ownership registry
- `task_dispatcher.py`: Cross-agent dispatch with deduplication
- `handoff_ack.py`: Automatic status sync between agents

## Safety

- Tasks with external side effects require `NeedUser=true`
- Only `AutoRun=true` tasks execute automatically
- Patrol is read-only (never modifies task board)
- All state writes use file locks for atomicity
- No pip dependencies (pure Python 3 stdlib)
