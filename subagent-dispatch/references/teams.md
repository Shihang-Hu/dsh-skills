# Agent Teams 任务板：事实与失败情形

依据：安装版 DSH 0.3.0-rc.3 包文档（2026-12-17 核对；换版本后复核）。来源文件名指安装目录 `…/node_modules/@deepseek-ai/` 下对应包 README。

## 1. 事实

- **何时用**：仅当被委派智能体须分工并跟踪共享工作时；无需共享看板则普通 subagent 足够。队友由 `subagent`（新建）或 `subagent_fork`（继承已完成回合）创建，经 `send_message`/`list_agents` 联系；Team 不改变普通 subagent 工具（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **开关**：Team 工具仅根会话开启 Team 模式时提供，选择贯穿整棵子树；新会话（含普通 fork）默认关闭，可在根会话「模型与推理」菜单选 Use Agent Teams（profile `defaultEnabled: true` 可使新根会话默认开启）；关闭仅隐藏后续工具与指引，保留任务与子智能体（同上）。
- **领取与归属**：仅 `pending` 且 `blocked_by` 全完成时可 claim（否则 `TEAM_TASK_BLOCKED`）；所有变更为 CAS，`expected_revision` 取最新 `team_task_get`/`team_task_list`，过期报 `TEAM_TASK_STALE_REVISION`。成员名来自 `list_agents`（root 为 `lead`，后代为路径名或 Session id）；root 可重派给自己或任何可达 continuable 后代，其他成员自行 claim 就绪任务（同上）。
- **写入范围**：`write_scopes` 为工作区相对前缀（不得绝对路径或含 `..`）；与进行中任务重叠仅给建议性警告，从不阻塞；非锁，无法阻止 Bash、格式化器等直接写入。成员共享工作区与文件系统，写入须拆成互斥范围并复核最终 diff（同上）。
- **归属不自动释放**：不活跃、中断、进程退出、失败均不释放归属；中断仅停当前回合，保留未认领的排队消息（`dsh-agent-team/README.md`）。
- **等待与任务板**：`wait_agent` 仅等调用者自己的下一步收件箱；任务变更与 Team 模式切换不结束等待、不新增收件箱消息、不启动空闲智能体；需子智能体行动时用 `send_message`。任务就绪不启动归属者；root 给最终答复前须等所有必需队友完成（`dsh-agent-team/README.md`、`dsh-tool-agent-team/README.md`）。
- **并发与深度**：`maxActiveSubagents` 默认 8，每棵子智能体树独立池，root 不占槽；满时新委派或冷恢复被拒且不排队；`list_agents` 返回 `{ running, limit, agents }`，状态仅描述回合活动，不代表任务完成度；`maxDepth` 默认 1，0 禁止委派（`dsh-subagent/README.md`、`dsh-tool-subagent/README.md`）。
- **消息与返回**：`send_message` 对运行中目标下一步送达，对 inactive 目标开始或恢复一个回合，仅返回 `messageId`，不是回复；`subagent` 立即返回名字，完成通知仅含最终非空文本、可用时的结构化结果、安全诊断与状态行，不含工具输出与推理。较少使用：`maxTasks` 默认 256；`interrupt_agent` 默认不启用；成功返回已提交任务 revision，未知 owner、未就绪、过期 revision、未授权、任务数耗尽返回类型化错误（`dsh-tool-subagent-control/README.md`、`dsh-tool-subagent/README.md`、`dsh-agent-team/README.md`）。

## 2. 失败情形（经验判断）

- 任务板已开但无子智能体 claim：任务描述不自包含或子智能体未收到指令 → 补发明确指令；claim 报 `TEAM_TASK_BLOCKED` → 等前置完成或先完成前置再 claim；更新报 `TEAM_TASK_STALE_REVISION` → 重新 `team_task_get` 取最新 revision 再改。
- 同一文件被两子智能体修改（`write_scopes` 重叠或 prompt 未写边界）→ root 合并后重派。
- 成员结束或失败后任务仍保留归属且不自动释放 → root `reassign` 或 `release`。
- 未获队友结果（含等待超时）：先 `list_agents` 查状态；inactive 可用 `send_message` 继续一回合；corrupt/unsupported/unavailable 由 root 接管。只剩等待时直接结束回合等通知，不轮询。
