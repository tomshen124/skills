---
name: smart-memory
description: Intelligent memory management with tagged entries, priority classification, and auto-archival. Activate on every conversation turn to classify and store memories. Triggers on "remember", "记住", memory review, memory cleanup, weekly archive, or when important decisions/config changes/lessons occur during conversation.
---

# Smart Memory

Structured memory layer **on top of** OpenClaw's built-in memory system. Does NOT replace any official mechanism.

## Compatibility with OpenClaw Official

This skill strictly follows OpenClaw's memory architecture:

1. **File locations** — same as official: `MEMORY.md` + `memory/YYYY-MM-DD.md`
2. **memory_search / memory_get** — use official tools only, no custom index
3. **memoryFlush** — fully compatible, this skill's tags are plain Markdown
4. **compaction** — no interference, memories are on disk not in context
5. **Vector search** — tags are plain text, indexed automatically by OpenClaw's embedding

**Rule: never override OpenClaw's built-in memory tools or file conventions.**

## What This Skill Adds

Only two things on top of official:
1. **Tag prefixes** in headings for better semantic search
2. **Priority classification** to decide what goes where

## Memory Write Rules

After each meaningful interaction, evaluate content importance and write accordingly.

### Priority Levels

| Level | Where | When |
|-------|-------|------|
| 🔴 Critical | `MEMORY.md` + daily log | Decisions, preferences, config changes, hard-won lessons |
| 🟡 Useful | `memory/YYYY-MM-DD-{channel}.md` | Operations, troubleshooting, temporary conclusions, project progress |
| ⚪ Skip | Don't write | Chitchat, simple Q&A, already-known info, greetings |

### Tag System

Add a tag prefix in headings. Tags are just plain Markdown — no special syntax, no database:

- `[config]` — Configuration changes, environment setup
- `[decision]` — Choices made and reasoning
- `[lesson]` — Mistakes, gotchas, things learned the hard way
- `[person]` — People info, preferences, contacts
- `[project]` — Project milestones, progress, blockers
- `[todo]` — Action items, pending tasks
- `[reference]` — Useful links, docs, API details
- `[workflow]` — Processes, repeated procedures

### Entry Format

```markdown
### [tag] Brief title
- Key point 1
- Key point 2
- Context: why this matters
```

### Channel Separation (follows SOUL.md convention)

- Feishu → `memory/YYYY-MM-DD-feishu.md`
- WhatsApp → `memory/YYYY-MM-DD-whatsapp.md`
- Telegram → `memory/YYYY-MM-DD-telegram.md`
- Cross-channel → `memory/common-*.md`

## Auto-Archive (Weekly Review)

Triggered by "整理记忆", "archive memories", or heartbeat schedule:

1. Use `memory_search` + file reads (official tools) to scan recent `memory/` files
2. Extract tagged entries from the past 7 days
3. 🔴 critical items → merge into `MEMORY.md` under matching sections
4. 🟡 useful items with lasting value → promote to `MEMORY.md`
5. Deduplicate `MEMORY.md`
6. Report summary

## Quick Commands

- "记住 XXX" → immediate write to daily log + MEMORY.md if critical
- "整理记忆" / "archive" → run weekly review
- "查记忆 XXX" → `memory_search` (official tool)
- "记忆状态" → show file count, last archive date, tag distribution
