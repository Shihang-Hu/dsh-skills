# Agent Teams 任务板：事实与失败情形

依据：安装版 DSH 0.3.0-rc.3 包文档（2026-12-17 核对；换版本后复核）。来源文件名指安装目录 `…/node_modules/@deepseek-ai/` 下对应包的 README。

## 1. 事实

- **何时用**：被委派的智能体必须分工并跟踪共享工作时才用；不需要共享看板时普通 subagent 足够。队友仍由 `subagent`（新建）或 `subagent_fork`（继承已完成回合）创建，用 `send_message` / `list_agents` 联系，Team 不改变普通 subagent 工具（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **开启与关闭**：Team 工具只在根会话开启 Team 模式时提供，选择贯穿整棵子树；新会话（含普通 fork）默认关闭，在根会话「模型与推理」菜单选 Use Agent Teams（profile 的 `defaultEnabled: true` 可让新根会话默认开启）；关闭只隐藏后续工具与指引，保留任务与子智能体（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **任务领取与归属**：仅 `pending` 且 `blocked_by` 依赖全完成时可 claim（否则 `TEAM_TASK_BLOCKED`）；所有变更是 CAS，`expected_revision` 取最新 `team_task_get` / `team_task_list`，过期报 `TEAM_TASK_STALE_REVISION`。成员名来自 `list_agents`（root 为 `lead`，后代为路径名或 Session id）；root 可重派给自己或任何可达的 continuable 后代，其他成员自行 claim 就绪任务（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **写入范围**：`write_scopes` 是工作区相对前缀（不能是绝对路径或含 `..`）；与另一进行中任务重叠只给建议性警告，从不阻塞；它不是锁，挡不住 Bash、格式化器等直接写入。成员共享同一工作区与文件系统，写入要拆成互斥范围并复核最终 diff（`dsh-tool-agent-team/README.md`、`dsh-agent-team/README.md`）。
- **归属不自动释放**：不活跃、中断、进程退出、失败都不会释放任务归属；中断只停当前回合，保留未认领的排队消息（`dsh-agent-team/README.md`）。
- **任务板与等待**：`wait_agent` 只等调用者自己的下一步收件箱；任务变更与 Team 模式切换不会结束等待、不新增收件箱消息、不启动空闲智能体，需要谁行动就 `send_message`。任务就绪不会启动归属者；root 给出最终答复前必须等齐所需队友（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **并发与深度**：`maxActiveSubagents` 默认 8，每个子智能体树一个池，root 不占槽；满时新委派或冷恢复被拒且不排队；`list_agents` 返回 `{ running, limit, agents }`，状态只描述回合活动，不代表任务完成度；`maxDepth` 默认 1，0 禁止委派（`dsh-subagent/README.md`、`dsh-tool-subagent/README.md`）。
- **消息与返回**：`send_message` 对在跑目标下一步送达、对 inactive 目标开始或恢复一个回合，只返回 `messageId`，不是回复；`subagent` 立即返回名字，完成通知只含最终非空文本、可用时的结构化结果、安全诊断与状态行，不含工具输出与推理。罕用：`maxTasks` 默认 256；`interrupt_agent` 内置配置默认不启用；成功返回已提交任务的 revision，未知 owner、未就绪、过期 revision、未授权、任务数耗尽返回类型化错误（`dsh-tool-subagent-control/README.md`、`dsh-tool-subagent/README.md`、`dsh-agent-team/README.md`）。

## 2. 失败情形（经验判断）

- 任务板开着但没人 claim：任务描述不自包含或子智能体没收到指令 → 补一条明确指令；claim 被拒说任务未就绪（`TEAM_TASK_BLOCKED`）→ 等前置完成或先完成前置任务再 claim；更新报 revision 过期（`TEAM_TASK_STALE_REVISION`）→ 重新 `team_task_get` 取最新 revision 再改。
- 同一文件被两个子智能体改（`write_scopes` 重叠或 prompt 没写边界）→ root 合并后重派。
- 成员结束或失败后任务仍挂着它的归属：不会自动释放 → root 用 `reassign` 或 `release` 处理。
- 等不到队友：先 `list_agents` 看状态；inactive 可 `send_message` 继续一个回合；corrupt / unsupported / unavailable 就 root 接手。只剩等待时直接结束回合，等完成通知，不要轮询。
