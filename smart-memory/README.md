# Smart Memory

Intelligent memory management skill for [OpenClaw](https://github.com/openclaw/openclaw).

Adds a structured memory layer on top of OpenClaw's built-in memory system — without replacing any official mechanism.

## Features

- **Tag System** — `[config]`, `[decision]`, `[lesson]`, `[project]`, `[person]`, `[todo]`, `[reference]`, `[workflow]` for better semantic search
- **Priority Classification** — 🔴 Critical → MEMORY.md, 🟡 Useful → daily logs, ⚪ Skip
- **Auto-Archival** — Weekly review to distill daily logs into long-term memory
- **Channel Separation** — Feishu, Telegram, etc. logged separately
- **100% Compatible** — Uses official `memory_search`/`memory_get` tools and file conventions

## Installation

```bash
# Copy to your OpenClaw skills directory
cp -r smart-memory /path/to/openclaw/skills/

# Or install from this repo
openclaw skill install ./smart-memory
```

## Usage

The skill activates automatically during conversations. You can also use these commands:

| Command | Action |
|---------|--------|
| `记住 XXX` / `remember XXX` | Write to daily log + MEMORY.md if critical |
| `整理记忆` / `archive` | Run weekly review and archival |
| `查记忆 XXX` | Search memories via vector search |
| `记忆状态` | Show file count, last archive date, tag stats |

## Tag Reference

| Tag | When to use |
|-----|-------------|
| `[config]` | Configuration changes, environment setup |
| `[decision]` | Choices made and reasoning |
| `[lesson]` | Mistakes, gotchas, hard-won knowledge |
| `[person]` | People info, preferences, contacts |
| `[project]` | Project milestones, progress, blockers |
| `[todo]` | Action items, pending tasks |
| `[reference]` | Useful links, docs, API details |
| `[workflow]` | Processes, repeated procedures |

## How It Works

```
Conversation → Evaluate importance → Classify priority
                                          │
                              ┌───────────┼───────────┐
                              ▼           ▼           ▼
                          🔴 Critical  🟡 Useful   ⚪ Skip
                              │           │
                              ▼           ▼
                         MEMORY.md    memory/
                         + daily log  YYYY-MM-DD.md
```

## Compatibility

- Works with OpenClaw's official memory system (`memory_search`, `memory_get`)
- Tags are plain Markdown headings — indexed automatically by vector search
- No interference with `memoryFlush`, `compaction`, or `contextPruning`
- No custom database or index — just well-structured Markdown files

## License

Apache 2.0
