## Cron 设计规范 (Control-Plane 驱动协议)

### 核心原则

cron 是 OpenClaw 的**第二驱动机制**（第一是"用户消息触发 agentTurn"），用于承载"没人催但必须持续运转"的系统职责。

**架构定位**：
- cron = **触发器 + 编排器**，不是"把复杂逻辑塞进 LLM 对话"
- 稳态模式：**cron agentTurn → 调用确定性脚本 (Python) → 解析 JSON → 决定是否发状态消息**
- 脚本负责：读文件/锁/去重/生成产物（可测试、可回放、可 diff）

### Cron 消息协议 (AgentTurn Payload 规范)

所有 cron 的 `payload.message` 必须遵循以下结构：

```text
[cron:<name>] 你是 <角色>。

TASK: <一句话职责>

STEPS:
1) 运行脚本：python3 <path> --args...
2) 解析 JSON 输出：
   - if action==silent: 回复 "<name> ok | 无变化"，不发消息
   - if action==notify: 用 message 工具发送 status-only 消息
3) 回复："<name> ok | <关键指标>"

RULES:
- 绝不重复通知 (依赖脚本的 digest/cooldown)
- 绝不自动 apply 提案 (必须走 NeedUser 审批任务)
- 绝不删除历史数据
- 通知群只发 status-only (无内部 ID/无日志)
```

**命名规范**：
- 第一行必须是 `[cron:<name>]` 标签（便于日志检索/调试）
- name 必须与 `jobs.json` 中的 `name` 字段一致

### 幂等与去重 (硬约束)

**每个 cron 脚本必须**：
1. 维护 state 文件（`memory/_state/<name>.json`），记录：
   - `last_run` / `last_digest` / `last_sent` / 其他去重键
2. 输出 JSON 包含 `action: silent|notify|error`
3. 对"写操作"（tasks.md/MEMORY.md/learnings）必须：
   - 先 acquire lock（`TASKS.lock` / `MEMORY.lock`）
   - 写 tmp + `os.replace()` 原子提交
   - release lock（即使报错也要释放）

**去重键设计**：
- `queue-watch`: digest = sha1(当前 P0/P1 任务快照)
- `task-intake`: SourceKey = `intake:<sha1(session_id+offset)>`
- `task-reflect`: reflected_tasks 列表（已反思的任务 ID）
- `memory-hourly`: processed_sessions[session_id] = line_offset

### 通知策略 (分级)

| 场景 | 通知目标 | 频率限制 | 内容规范 |
|------|----------|----------|----------|
| 静默 cron (intake/runner/review/reflect) | 无 | - | 只写文件，不发消息 |
| 状态镜像 (queue-watch/patrol) | 群 `{{NOTIFY_GROUP_ID}}` | cooldown 10min | <80 字，无 ID，emoji 开头 |
| 报警 (disk-watch≥80%) | 群 `{{NOTIFY_GROUP_ID}}` | 每次触发 | 使用率 + Top3 占用目录 |
| 私聊交付 (reflect 完成 P0/P1) | 用户 DM ({{USER_ID}}) | 每任务 1 条 | 10 行内摘要 + 产物路径 |
| 报告 (self-evolve/version-checker) | 群 `{{NOTIFY_GROUP_ID}}` | 按 cron 周期 | 结构化报告（ counts/结论/建议） |

**硬规则**：
- 禁止 delivery=announce + message tool 双发（会重复通知）
- 如需群通知：`delivery.mode=none` + 脚本/agent 手动 `message()` 控制
- 如需私聊：必须用 `message(action=send, target=<user_chat_id>)`

### 锁协议 (并发安全)

**锁文件**：`memory/_state/<resource>.lock`

**获取锁**：
```bash
python3 ./workspace/scripts/lockfile.py acquire \
  --lock <path> --timeout 60 --stale-seconds 7200
```

**释放锁**：
```bash
python3 ./workspace/scripts/lockfile.py release --lock <path>
```

**规则**：
- 所有写 `tasks.md` 的脚本必须用 `TASKS.lock`
- 所有写 `MEMORY.md` 的脚本必须用 `MEMORY.lock`
- `taskboard_patch.py` 内置 `--lock` 参数（推荐用这个）
- 超时/stale 自动释放（避免死锁）

### 脚本输出 JSON Schema

**通用**：
```json
{
  "action": "silent|notify|error",
  "time": "YYYY-MM-DD HH:MM",
  "reason": "可选，静默原因",
  "error": "可选，错误信息"
}
```

**task-intake**：
```json
{
  "action": "silent|create_tasks",
  "time": "...",
  "events_scanned": 10,
  "tasks_found": 2,
  "tasks_to_create": 1,
  "tasks": [{"id": "...", "title": "...", "priority": "P0", "source_key": "intake:abc123", ...}]
}
```

**task-reflect**：
```json
{
  "action": "silent|reflect",
  "time": "...",
  "tasks_reflected": 1,
  "artifacts_created": [".../delivery.md"],
  "private_summaries": ["- [id] title\n  状态：done | ..."],
  "results": [...]
}
```

**queue-watch**：
```json
{
  "action": "silent|notify",
  "message": "🧭 Queue：任务队列变化\n- 新 P0：...\n- 状态：...",
  "digest": "sha1..."
}
```

### 错误处理与重试

- 脚本 exit code != 0 → cron 标记为 `lastRunStatus=error`，`consecutiveErrors++`
- `consecutiveErrors >= 3` → 应触发报警（可选：推送群/私聊）
- 临时错误（锁超时/文件占用）→ 脚本应 retry 2-3 次（内部处理，不报错给 cron）

### 新增 Cron 清单 (Checklist)

新增 cron 前必须确认：
- [ ] 脚本已测试（dry-run + apply 都跑过）
- [ ] state 文件路径已定义（`memory/_state/<name>.json`）
- [ ] 锁协议已实现（如写 tasks.md/MEMORY.md）
- [ ] 去重逻辑已实现（digest/SourceKey/reflected_tasks）
- [ ] 通知策略已明确（静默/群/私聊/报告）
- [ ] `jobs.json` 备份（`jobs.json.bak.<date>`）
- [ ] AGENTS.md/TOOLS.md 已更新（如需新增规则/路径）

### 安全分级 (AutoRun 策略)

| 类型 | AutoRun | 示例 |
|------|---------|------|
| 本地读写/分析/写作 | true | 文档生成/数据分析/报告撰写 |
| 外部访问/发消息/改配置 | false (NeedUser=true) | 发通知/改 cron/调外部 API |
| 删除/重启/安装 | false (NeedUser=true + 二次确认) | rm/sudo/安装部署 |

### Cron 版图

| Cron | 频率 | 职责 | 通知策略 |
|------|------|------|----------|
| `solon-task-intake` | 5min | 扫描会话提取任务 | 静默 (只写 tasks.md) |
| `solon-task-runner` | 5min | 执行 AutoRun 任务 | 静默 (阻塞时才通知) |
| `solon-task-review` | 5min | 验收产物 | 静默 (完成/阻塞时通知) |
| `solon-task-patrol` | 5min | 检测卡住任务 | 去重后通知 (cooldown 30min) |
| `solon-task-reflect` | 10min | 完成后反思 | 静默 (写 Timeline+Learning) |
| `memory-hourly` | cron | 增量捕获会话 → Timeline | 静默 (无增量不通知) |
| `memory-daily` | cron | 提炼每日事实 → 维护滚动段 | 静默 (异常才通知) |
| `memory-weekly` | cron | 晋升长期事实 → MEMORY.md | 静默 (生成周报可选) |
| `disk-watch` | 10min | 磁盘监控 (≥80% 报警) | 报警推送 (群 {{NOTIFY_GROUP_ID}}) |
| `retention-report` | daily | 15 天保留策略报告 | 超阈值才通知 |
| `self-evolve` | daily | 吃 Learning → 生成系统改进提案 | 推送报告 (群) |

### 保留策略 (15 天全量口径)

- **Sessions JSONL**: 保留 15 天 (不自动删，超期只报告)
- **Daily logs (memory/YYYY-MM-DD.md)**: 保留 15 天 (不自动删)
- **Artifacts**: 保留 15 天 (不自动删)
- **.learnings/**: 长期保留 (除非手动清理)
- **MEMORY.md**: 长期保留 (80 行门禁)
- **磁盘≥80%**: 只报警推送 (不自动删/不自动压缩)

### 模块映射

| 模块 | 载体 | 说明 |
|------|------|------|
| openmoss (Task Engine) | `scripts/task_*.py` + cron | 自动获取任务 + 执行 + 反思 |
| 三省六部治理 | `AGENTS.md` 规则 + Review Gate | 审计/可观测/可干预 |
| 记忆 (四层) | `memory/` + `.learnings/` + `MEMORY.md` | Timeline/Long-term/Learning |
| 自我进化 | `self-improving-agent` + `solon-task-reflect` | Learning → 系统改进任务 |

---
