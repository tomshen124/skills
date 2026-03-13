# Architecture Overview

## Design Principles

### 1. Single Entry + On-Demand Spawn
- Keep persistent agents minimal (one per channel/surface)
- Complex tasks spawn workers via `sessions_spawn`
- Don't create permanent agents unless: high-frequency + bounded + needs own context

### 2. 4-Layer Memory Stack (SoT Separation)

| Layer | Source of Truth | Purpose | Write Rule |
|-------|----------------|---------|------------|
| L1 | `memory/tasks.md` + `artifacts/` | Delivery loop | Task status, artifacts, acceptance |
| L2 | `.learnings/` | Self-evolution input | Actionable learning entries only |
| L3 | `memory/YYYY-MM-DD.md` | Daily timeline | Decisions, conclusions, config changes |
| L4 | `MEMORY.md` | Long-term facts | 80-line cap + 4-criteria promotion gate |

### 3. Cron = Trigger + Orchestrator
- Steady state: `cron agentTurn → python3 script → JSON → decide notification`
- Scripts handle: file I/O, locks, dedup, artifact generation (testable, replayable, diffable)
- Safety: local read/write = AutoRun; external/messaging = NeedUser

### 4. Cross-Agent Handoff (Optional)
- Single task, single owner (`OwnerAgent` unique)
- Cross-agent dispatch via registry + dispatcher
- Target agent auto-acks back to source

## Task Engine Flow

```
Session Logs
    │
    ▼
[Intake] ──── detect task patterns ──── write tasks.md
    │
    ▼
[Runner Plan] ── filter AutoRun=true ── select next task
    │
    ▼
[Executor] ──── execute task ──── write artifacts/
    │
    ▼
[Reviewer] ──── validate deliverables ──── PASS/REWORK
    │
    ▼
[Reflect] ──── extract learnings ──── write timeline + .learnings/
    │
    ▼
[Patrol] ──── detect stuck ──── alert (read-only, never modifies tasks)
```

## Multi-Agent Collaboration Flow

```
Source Agent tasks.md       Shared Registry          Target Agent tasks.md
     │                          │                        │
     │ NextAgent=target         │                        │
     │ AutoDispatch=true        │                        │
     ▼                          │                        │
  [Dispatcher cron]             │                        │
     │                          │                        │
     ├─── dispatch ────────────►│ create mirror task     │
     │                          │ (with dedup check)     │
     │                          │                        │
     │ HandoffState=sent ◄──────┤ write local_task_ids   │
     │                          │                        │
     ▼                          │                        │
  [Target runner starts]        │                        │
     │                          │                        │
     │◄── handoff_ack.py sync ──────────────────────────┤
     │   (ack: in_progress)                             │
     │   (complete: done)                               │
     ▼                                                  ▼
  Status synced                                     Task executed
```

## Worker Contract

Every non-trivial worker output must include:

- **RESULT**: What was accomplished
- **EVIDENCE**: How we know it's correct
- **RISK**: What could go wrong
- **NEXT**: Recommended follow-up
- **ARTIFACTS**: File paths or references

## Safety Classification

| Action Type | Gate | Example |
|-------------|------|---------|
| Local read/write | AutoRun=true | Parse tasks, write artifacts |
| External access | NeedUser=true | API calls, send messages |
| Destructive | Manual confirm | Delete files, restart services |

## Governance Roles

Functional roles (can be direct, template, or spawned worker):

- **Planner**: Break down task, choose pattern, estimate risk
- **Reviewer**: Check contract completeness, verify evidence
- **State Manager**: Decide what enters durable state, enforce update style
- **Executor**: Research, implement, write, analyze, test
