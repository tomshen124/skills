# Tag Examples

Real examples for each tag to guide classification.

## [config] 配置变更

```markdown
### [config] anyrouter 协议修复
- anthropic-messages → openai-completions
- 原因：/v1/v1/messages 404
- 日期：2026-02-13
```

```markdown
### [config] contextPruning 启用
- mode: cache-ttl, ttl: 4h
- keepLastAssistants: 3
- 替代频繁 /new
```

## [decision] 决策记录

```markdown
### [decision] 暂不升级 OpenClaw 2026.2.12
- GitHub 有 bug 报告
- 当前 2026.2.9 已通过协议切换修复主要问题
```

```markdown
### [decision] WhatsApp 独立 session
- 避免 WhatsApp 卡住时阻塞飞书/Telegram
- 用 bindings 分离
```

## [lesson] 踩坑教训

```markdown
### [lesson] anthropic-messages 拼接 bug
- OpenClaw 2026.2.9 的 anthropic-messages 在 compaction/image 调用时拼出 /v1/v1/messages
- 解决：切 openai-completions
- 适用：所有 OpenAI 兼容的第三方 API 站
```

## [person] 人物信息

```markdown
### [person] Nomad (沈刚/Tom Shen)
- 称呼：Nomad
- 时区：Asia/Shanghai
- 偏好：中文优先，简洁风格
- GitHub: tomshen124
```

## [project] 项目进展

```markdown
### [project] FusionAPI P1 完成
- 10 个 commit，补测试 + bug 修复 + 可观测性
- PR: github.com/tomshen124/FusionAPI/pull/2
- 下一步：P2 规划（Prometheus、成本、缓存）
```

## [todo] 待办事项

```markdown
### [todo] 创建剩余 Telegram bots
- market / presale / ops 待创建
- 当前限流中，稍后重试
```

## [reference] 参考信息

```markdown
### [reference] anyrouter 端点测试
- /messages → 200（x-api-key）
- /v1/messages → 401（Bearer）
- /chat/completions → 200（x-api-key）
- /v1/chat/completions → 401（Bearer）
```

## [workflow] 工作流程

```markdown
### [workflow] OpenClaw 定时任务最佳配置
- isolated + agentTurn + delivery.mode:"announce"
- 必须设 delivery，否则执行但不推送
```

## Classification Decision Tree

```
收到内容 → 
  ├─ 配置/环境变了？ → [config] 🔴
  ├─ 做了选择/取舍？ → [decision] 🔴
  ├─ 踩坑/发现 bug？ → [lesson] 🔴
  ├─ 了解到人的新信息？ → [person] 🟡/🔴
  ├─ 项目有进展？ → [project] 🟡
  ├─ 有待办事项？ → [todo] 🟡
  ├─ 有用的参考资料？ → [reference] 🟡
  ├─ 总结了流程？ → [workflow] 🟡
  └─ 都不是 → ⚪ 不记录
```
