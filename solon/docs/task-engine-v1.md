# Task Engine v1（在 OpenClaw 框架内的“自动交付”机制）

目标：把“对话式协作”升级成“目标驱动交付”——默认不停下来问人，能自检/返工/自恢复，且过程可观测。

> 渠道无关：WebUI/多 bot 都不是前置条件。
> 存储可插拔：先用 Markdown/JSON 文件也能跑；后续可平滑迁移到 SQLite/Bitable。

---

## 0. 核心原则（默认行为）

1) **Deliverable-first**：用户下达任务 = 要结果。先定义交付物与验收标准，再推进执行。
2) **少打断**：除非触发 L2 高风险决策，否则不在中途打断用户；分歧用默认策略解决，结果里说明取舍。
3) **闭环**：Executor 产出 → Reviewer 判决 → 自动返工（N 轮）→ 直到通过或升级。
4) **可观测**：开始/里程碑/阻塞/完成 四类事件必须可见（通知群仅镜像“状态”）。
5) **自恢复**：Patrol 定时扫队列，回收过期锁，触发重试/降级/拆分/换模型。

---

## 1. 对象模型

### 1.1 Task / Module / SubTask

- **Task**：一个完整目标（例如“评估 Node 方案并产出模板”）
- **Module**：Task 的功能拆分（例如“调研 / 设计 / 实现 / 验证 / 文档”）
- **SubTask**：可执行最小单元（可被 Executor claim）

建议：真正调度的粒度以 **SubTask** 为准；Task/Module 用于展示与收敛交付。

### 1.2 交付契约（Delivery Contract）

每个 Task 必须具备：
- `Goal`
- `Deliverables[]`（文件/链接/PR/结论）
- `AcceptanceCriteria[]`（验收标准）
- `Constraints`（预算、禁止项、时间窗）
- `DefaultPolicy`（信息缺失/冲突/不确定时如何默认）

---

## 2. 强状态机（必须遵守）

### 2.1 SubTask 状态

```
pending → assigned → in_progress → review → (done | rework)
                      ↘
                       blocked → pending
```

- **pending**：待认领
- **assigned**：已分配（可选）
- **in_progress**：执行中（必须带心跳）
- **review**：等待审核
- **rework**：返工中（自动进入 in_progress）
- **blocked**：阻塞（Patrol 或 Reviewer/Executor 标记）
- **done**：完成

### 2.2 强制事件（可观测）

- `START`
- `MILESTONE`
- `BLOCKED`
- `DONE`

通知群仅镜像以上“状态事件”（一句话）。细节只在私聊/交付物里体现。

---

## 3. Claim/Lock（并发安全基础）

### 3.1 认领协议

- SubTask 执行前必须 `claim`：写入 `owner`, `lock_until`, `heartbeat_deadline`。
- 执行中需定期 `heartbeat`：刷新 `heartbeat_deadline`。
- 过期回收：Patrol 将其回收并回到 `pending`。

### 3.2 建议默认值（可调整）

- `lock_until`: 30 min
- `heartbeat_interval`: 5 min
- `heartbeat_deadline`: 2 × interval（10 min）

---

## 4. Review → Rework 闭环

### 4.1 Reviewer 判决类型

- `PASS`：进入 done
- `REJECT`：必须带 `patch_list`（可执行修改清单）与 `score`
- `BLOCK`：明确阻塞原因与下一步（Patrol 介入）

### 4.2 返工上限

- `max_rework_rounds`：默认 2（全自动）
- 超过上限：升级为 `NeedUser=true`，带选项求决策

---

## 5. Patrol（巡逻）与自恢复

### 5.1 卡住判定（Stuck Heuristics）

任一成立即可触发：
- 心跳过期（超过 `heartbeat_deadline`）
- 状态无进展超过阈值（例如 in_progress > 30 min 无里程碑）
- 连续失败/同类错误重复
- 工具不可用（网络/鉴权/资源缺失）

### 5.2 自恢复动作（Recovery Playbook）

按优先级依次尝试（每步有预算/次数上限）：
1) Retry（重试，≤2）
2) Switch Plan（换方案：替代工具/替代来源/替代模型）
3) Split（拆分 SubTask）
4) Degrade（降级交付：先出简版/可运行骨架）
5) Escalate（升级：NeedUser=true，给 2-3 个选项+推荐默认）

---

## 6. 决策分级（减少中途打断）

- **L0 低风险**：命名、目录结构、实现细节、信息源选择、文案风格 → 自主决定。
- **L1 中风险**：方案取舍、依赖选择、较大重构 → 先试错（有预算），失败再换。
- **L2 高风险**：改配置/对外发消息/删除数据/影响线上/成本明显增加 → 暂停询问。

---

## 7. 评分/积分（奖励模型与路由策略）

目的：长期优化“任务类型 → 模型/模板”的路由。

建议记录原始指标：
- `pass_at_attempt`
- `rework_count`
- `blocked_count`
- `time_to_done`
- `token_cost_estimate`（或调用次数/时长）
- `quality_score`（1-5）

聚合维度：`task_type × model × template`。

---

## 8. 与 OpenClaw 的映射（实现建议）

- **tg-main**：Planner（入口单一，负责收敛交付）
- **sessions_spawn workers**：Executor / Reviewer（按任务类型路由模型）
- **cron job**：Patrol（定时扫描 + 自恢复 + 升级通知）
- **message**：通知群仅镜像状态；私聊发细节
- **持久化**：先用文件（tasks.md + JSON 日志 + lockfile），后续可迁 SQLite
