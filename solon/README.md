# Solon — Autonomous Agent Governance Engine

> *Named after the ancient Athenian lawgiver who established democratic governance.*

**Solon** is a governance system for [OpenClaw](https://github.com/openclaw/openclaw) agents. It provides a complete Task Engine, structured memory, self-evolution, and multi-agent coordination — turning a reactive chatbot into a self-managing autonomous agent.

## ✨ Features

- 🔄 **Task Engine** — Automatic task detection → execution → review → reflection → patrol
- 🧠 **4-Layer Memory** — Tasks → Learnings → Timeline → Long-term facts (with promotion gates)
- 🧬 **Self-Evolution** — Learn from errors, generate improvement proposals
- 🤝 **Multi-Agent Handoff** — Cross-agent dispatch with dedup and ack
- ⏰ **Cron Orchestration** — Safe, idempotent automation with security classification
- 🔒 **Safety First** — AutoRun gates, file locks, read-only patrol, no external deps

## 📐 Architecture

```
┌─────────────────────────────────────────────────────┐
│              Agent Control Plane                     │
├─────────────────────────────────────────────────────┤
│  Task Engine                                         │
│  ├── Intake   → detect tasks from session logs       │
│  ├── Runner   → select + execute AutoRun tasks       │
│  ├── Review   → validate deliverables                │
│  ├── Reflect  → extract learnings + update timeline  │
│  └── Patrol   → detect stuck tasks + alert           │
├─────────────────────────────────────────────────────┤
│  4-Layer Memory Stack                                │
│  ├── L1: tasks.md (delivery loop)                    │
│  ├── L2: .learnings/ (evolution input)               │
│  ├── L3: memory/YYYY-MM-DD.md (daily facts)          │
│  └── L4: MEMORY.md (long-term, 80-line cap)          │
├─────────────────────────────────────────────────────┤
│  Self-Evolution Pipeline                             │
│  └── Scan → Extract → Propose → (Human Review)      │
├─────────────────────────────────────────────────────┤
│  Multi-Agent Collaboration (optional)                │
│  ├── Registry   → shared task ownership              │
│  ├── Dispatcher → cross-agent dispatch               │
│  └── Handoff    → automatic status sync              │
└─────────────────────────────────────────────────────┘
```

## 🚀 Quick Start

### Install as OpenClaw Skill

```bash
# Clone the repo
git clone https://github.com/tomshen124/skills.git
cd skills/solon

# Run setup to initialize your workspace
chmod +x setup.sh
./setup.sh /path/to/your/openclaw/workspace
```

### Or install from ClawHub

```bash
openclaw skill install solon
```

### Setup

1. **Run `setup.sh`** — Creates directory structure and copies templates
2. **Edit templates** — Customize `AGENTS.md`, `TOOLS.md`, `BOOTSTRAP.md` for your agent
3. **Configure crons** — Add entries from `examples/openclaw-cron.json` to your cron config
4. **Start OpenClaw** — The Task Engine will begin scanning and processing

## 📁 Structure

```
solon/
├── SKILL.md              # OpenClaw skill entry point
├── README.md             # This file
├── LICENSE               # Apache 2.0
├── setup.sh              # Quick initialization script
├── templates/            # Customizable templates
│   ├── AGENTS.md         # Agent behavior & governance rules
│   ├── TOOLS.md          # Environment config & script inventory
│   ├── BOOTSTRAP.md      # Boot contract & key pointers
│   └── MEMORY.md         # Long-term memory with write gate
├── scripts/              # Task Engine & governance scripts (17 files)
│   ├── taskboard.py      # Parse tasks.md
│   ├── taskboard_patch.py # Safe atomic writes to tasks.md
│   ├── task_intake.py    # Detect tasks from sessions
│   ├── task_runner_plan.py # Select runnable tasks
│   ├── task_executor.py  # Execute AutoRun tasks
│   ├── task_reviewer.py  # Validate deliverables
│   ├── task_reflect.py   # Extract learnings
│   ├── task_patrol.py    # Detect stuck tasks
│   ├── task_registry.py  # Shared task registry
│   ├── task_dispatcher.py # Cross-agent dispatch
│   ├── handoff_ack.py    # Handoff acknowledgment
│   ├── self_evolve_pipeline.py # Self-evolution
│   ├── disk_watch.py     # Disk monitoring
│   └── ...
├── docs/                 # Design specs
│   ├── architecture.md   # Architecture overview
│   ├── cron-design-spec.md # Cron design specification
│   └── task-engine-v1.md # Task Engine design doc
└── examples/             # Sample configurations
    ├── openclaw-cron.json # Cron config template
    ├── tasks.md          # Task board example
    └── memory-layout/    # Recommended directory structure
```

## 🔧 Scripts Reference

### Core Task Engine

| Script | Purpose | Cron? |
|--------|---------|-------|
| `task_intake.py` | Scan sessions → detect tasks → write tasks.md | ✅ 5min |
| `task_runner_plan.py` | Compute runnable tasks (AutoRun=true) | Called by runner |
| `task_executor.py` | Execute selected tasks | ✅ 5min |
| `task_reviewer.py` | Validate task deliverables | ✅ 5min |
| `task_reflect.py` | Extract learnings from done/failed tasks | ✅ 10min |
| `task_patrol.py` | Detect stuck tasks, deduplicated alerts | ✅ 5min |

### Task Board Management

| Script | Purpose |
|--------|---------|
| `taskboard.py` | Parse tasks.md into structured JSON |
| `taskboard_patch.py` | Safe atomic write-back with file locking |
| `taskboard_extract.py` | Extract specific task fields |

### Multi-Agent (Optional)

| Script | Purpose |
|--------|---------|
| `task_registry.py` | Register/lookup/complete shared tasks |
| `task_dispatcher.py` | Dispatch tasks to target agent with dedup |
| `handoff_ack.py` | Ack in-progress / complete back to source |

### Auxiliary

| Script | Purpose |
|--------|---------|
| `self_evolve_pipeline.py` | Scan errors → extract lessons → generate proposals |
| `disk_watch.py` | Disk usage monitoring with threshold alerts |
| `retention_report.py` | Data retention policy reporting |
| `queue_watch.py` | Task queue change detection |

## 🧠 Memory Architecture

### 4-Layer Stack

| Layer | SoT | Write Rule | Auto? |
|-------|-----|------------|-------|
| **L1** | `memory/tasks.md` | Task status, artifacts, acceptance | ✅ Cron |
| **L2** | `.learnings/` | Actionable learnings only | ✅ Reflect |
| **L3** | `memory/YYYY-MM-DD.md` | Decisions, conclusions, config changes | ✅ Cron |
| **L4** | `MEMORY.md` | 80-line cap + 4-criteria gate | ✅ Weekly |

### L4 Promotion Gate (all must be met)

1. Agent would make a concrete mistake without it
2. Applies to many future conversations
3. Self-contained and understandable
4. Not duplicated in existing MEMORY.md

## 🔒 Safety Model

- **AutoRun gate**: Only `AutoRun=true` tasks execute automatically
- **NeedUser gate**: External side effects require `NeedUser=true` + human approval
- **File locks**: All state writes use atomic file locking (`TASKS.lock`)
- **Read-only patrol**: Patrol never modifies the task board
- **Worker contract**: Non-trivial outputs require RESULT/EVIDENCE/RISK/NEXT/ARTIFACTS
- **No dependencies**: Pure Python 3 standard library, zero pip installs

## 📖 Design Docs

- [Architecture Overview](docs/architecture.md)
- [Task Engine v1](docs/task-engine-v1.md)
- [Cron Design Specification](docs/cron-design-spec.md)
- [Task Entry Template](docs/task-entry-template.md)

## 🤝 Related Skills

- [smart-memory](../smart-memory) — Intelligent memory management (predecessor)

## 📄 License

Apache 2.0 — see [LICENSE](LICENSE).

---

*Solon: giving your agents the governance they deserve.*
