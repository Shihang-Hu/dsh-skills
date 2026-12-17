# Agent Teams 任务板：事实与失败情形

依据：安装版 DSH 0.3.0-rc.3 包文档（2026-12-17 核对；换版本后复核）。下列来源文件名均指安装目录 `…/node_modules/@deepseek-ai/` 下对应包的 README，如 `dsh-agent-team/README.md`。

## 1. 事实

- **何时用**：官方标准「Choose it when delegated agents must divide and track shared work. Plain subagents suffice when no shared board is needed.」——被委派的智能体必须分工并跟踪共享工作时才用；不需要共享看板时普通 subagent 足够。Team 给已有的子智能体树增加持久的共享任务板，不提供隔离工作目录、不跨进程、不自动释放任务归属（`dsh-agent-team/README.md`）。
- **开启与关闭**：Team 任务工具只在根会话开启 Team 模式时提供，根的选择贯穿其整棵子树；新会话（含普通 fork）默认关闭。在根会话的「模型与推理」菜单选 **Use Agent Teams**；关闭只从后续步骤隐藏 Team 工具与指引，保留任务与子智能体，选择跨重启保留。`defaultEnabled: true` 让新根会话默认开启；已有选择优先，恢复会话不应用默认（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **配置与上限**：`maxTasks` 默认 256（未删除任务的上限），`defaultEnabled` 默认 `false`（`dsh-agent-team/README.md`）。
- **成员与工具**：队友仍由 `subagent`（新建）或 `subagent_fork`（继承已完成回合）创建，用 `send_message` / `list_agents` 联系；Team 不改变普通 subagent 工具（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **任务领取**：任务只在状态为 `pending` 且所有依赖（`blocked_by`）都已完成时可 claim，否则报 `TEAM_TASK_BLOCKED`；所有变更都是 CAS，`expected_revision` 取自最新的 `team_task_get` / `team_task_list`，过期报 `TEAM_TASK_STALE_REVISION`（`dsh-agent-team/README.md`、`dsh/docs/tool-catalog.md`）。
- **归属**：成员名来自 `list_agents`：root 为 `lead`，后代为树中路径名（如 `reviewer/checker`）或 Session id；root 可把任务重派给自己或任何可达的 continuable 后代，其他成员自行 claim 就绪任务；`owner` 与 `unowned` 过滤互斥（`dsh-tool-agent-team/README.md`）。
- **写入范围**：`write_scopes` 是工作区相对前缀（文件或目录，不能是绝对路径或含 `..`）；pending / in-progress 任务的范围与另一进行中任务重叠时只给建议性警告，从不阻塞；它不是锁，挡不住 Bash、格式化器等直接写入。成员共享同一工作区与文件系统，写入要拆成互斥范围并复核最终 diff（`dsh-tool-agent-team/README.md`、`dsh-agent-team/README.md`）。
- **归属不自动释放**：官方原文「No automatic ownership release — inactivity, interruption, process exit, and failed work do not release a task owner.」中断只停当前回合，保留未认领的排队消息，也不改任务归属（`dsh-agent-team/README.md`）。
- **任务板与等待**：`wait_agent` 只等调用者自己的下一步收件箱；任务变更与 Team 模式切换不会结束等待、不会新增收件箱消息、不会启动空闲智能体——需要谁对任务变化采取行动，就用 `send_message`（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **Team policy 原文**：「Task readiness never starts an owner. The root agent must wait for required teammates before giving the final answer.」「Task changes do not end wait_agent calls, add inbox messages, or start idle agents. Use send_message when another agent needs to act on a task.」即：任务就绪不会启动归属者；root 在给出最终答复前必须等齐所需队友；任务变化不会唤醒谁（`dsh-tool-agent-team/README.md`）。
- **并发与深度**：`maxActiveSubagents` 默认 8，每个子智能体树一个池，root 不占槽；满时新委派或冷恢复以 `ACTIVATION_LIMIT_REACHED` 拒绝且不排队；`list_agents` 返回 `{ running, limit, agents }`，状态为 running / inactive / unsupported / corrupt / unavailable，只描述回合活动，不代表任务完成度。`maxDepth` 默认 1，0 禁止委派（`dsh-subagent/README.md`、`dsh-tool-subagent/README.md`、`dsh-tool-subagent-control/README.md`）。
- **消息与中断**：`send_message` 对在跑目标下一步送达、对 inactive 目标开始或恢复一个回合，只返回 `messageId`，不是回复；`interrupt_agent` 在控制工具包配置里由 `interrupt` 开关控制（该选项缺省 `true`），但内置配置默认不启用它，本机工具列表也没有。`subagent` 调用立即返回名字、不等结果；完成通知由运行时送达（父会话仍在线才自动送达），只含最终非空文本、可用时的结构化结果（`Structured result`）、安全诊断与状态行，不含工具输出（`dsh-tool-subagent-control/README.md`、`dsh-agent-team/README.md`、`dsh-tool-subagent/README.md`、`dsh-subagent/README.md`）。
- **成功与失败返回**：成功返回已提交任务的 revision；未知 owner、未就绪任务、过期 revision、未授权变更、任务数耗尽都返回类型化错误（`dsh-agent-team/README.md`）。

## 2. 失败情形（经验判断）

- 任务板开着但没人 claim：任务描述不自包含，或子智能体没收到 `send_message` → 补一条明确指令。
- claim 被拒说任务未就绪：任务不是 pending 或前置依赖未完成（`TEAM_TASK_BLOCKED`）→ 先完成或等齐前置任务再 claim。
- 更新报 revision 过期（`TEAM_TASK_STALE_REVISION`）：别人已改过 → 重新 `team_task_get` 取最新 revision 再改。
- 同一文件被两个子智能体改：`write_scopes` 重叠或 prompt 没写边界 → root 合并后重派。
- 成员结束或失败后任务仍挂着它的归属：不会自动释放 → root 用 `reassign` 或 `release` 处理。
- 等不到队友：先 `list_agents` 看状态；inactive 可 `send_message` 继续一个回合；corrupt / unsupported / unavailable 就 root 接手。只剩等待时直接结束回合，等完成通知，不要轮询。
