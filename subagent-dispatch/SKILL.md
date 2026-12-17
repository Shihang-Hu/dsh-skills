---
name: subagent-dispatch
description: 派遣子智能体或智能体团队（Agent Teams 任务板）承接可委派的工作：先读本机模型清单 LOCAL_MODELS.md（不入库）并用 list_subagent_models 核对路由；默认路由、回退与付费规则按本机清单 LOCAL_MODELS.md 的派遣约定，按用户指定或任务特点选 provider/model/reasoning_effort，按需求决定是否用团队任务板。当用户要求「派遣/委派/分给子智能体」「起团队/任务板」「并行开几个 agent」「用某模型跑子任务」或需要拆分并行工作时使用。
metadata:
  version: "1.4"
  updated: "2026-12-17"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# 子智能体派遣（模型清单 → 协作形态 → 派遣 → 复核）

## 0. 硬约束

1. **委派与否是取舍，不是禁令**：几步就能完成、无需并行的小改动，直接做通常更快、更省请求（经验判断）；用户指明路由时照做，不以「能直接做完」为由推掉。委派适合可独立验收、写入不重叠的子任务。默认深度 1 层（`maxDepth` 默认 1）：多层由 root 拆，prompt 里写明「不再派遣子智能体」。
2. **路由以 `list_subagent_models` 为准**：`subagent` 的 `provider` 与 `model` 必须同给，`reasoning_effort` 依赖二者；三者全省 → 先取工具 / 提供方配置的默认路由；没有时若配置了 Host `defaultModel` 就用它（effort 用该模型的默认档）；否则继承父会话当前选择（provider、model 及父已显式设置的 effort；父未设置 effort 时用模型默认档）。`subagent_fork` 继承已完成回合、看不到进行中的回合，Web/Desktop 预设不为它暴露路由参数，只在子任务离不开本对话上下文时用。
3. **本机约定只在清单**：默认路由、回退链、并发上限、effort 映射、看图模态等一律读 `LOCAL_MODELS.md` 的「派遣约定」节（§1）；按量付费的路由先征得用户同意。
4. **写入不重叠**：并行子智能体的写范围互斥并在 prompt 里写明；任务板的 `write_scopes` 只是建议，不是锁。
5. **清单不入库**：入库的是模板 `LOCAL_MODELS.example.md`；`LOCAL_*.md` 本机清单不入库（`LOCAL_MODELS.md` 已被 `.gitignore` 忽略），只记路由、配额、网络与实测表现，不写 API key、账号、内网地址。
6. **子智能体结果不直接采信**：root 读 diff / 跑最小测试后再交付；最终答复前收齐所有必需子智能体的结果。

## 1. 模型清单与核对

同目录 `LOCAL_MODELS.md` 列出本机当前可用子智能体路由及其特点，不入库；入库的是模板 `LOCAL_MODELS.example.md`。「派遣约定」节记录默认路由、回退链、付费规则、并发上限、effort 映射与看图模态。每次派遣前按下面三步核对：

1. **读清单**：`LOCAL_MODELS.md` 不存在时，复制 `LOCAL_MODELS.example.md`，用 `list_subagent_models` 实测填好再用。
2. **核对线上**：`list_subagent_models` 读 Host 当前白名单：无参 → provider 列表；传 `provider` → model 列表；传 `provider` + `model` → effort 列表。以它为准。
3. **处理不一致**：清单有、线上无 → 该路由本次不可用，按清单「派遣约定」换；线上有、清单无 → 先在清单补一行再派遣（§6）。**用户指定优先**：能唯一映射到清单路由就直接用，不能唯一对应或本次不可用就说明并给清单让用户选，不猜；用户给的完整路由若线上有而清单无，先补清单（§6）；字面匹配规则见 `LOCAL_MODELS.example.md`。

## 2. 协作形态：一个 / 多个 / 任务板 / workflow

官方标准是选型主依据，下表「经验提示」只是经验判断；不要为了「看起来并行」硬拆小任务。

| 需求形态 | 选择 | 要点 |
|---|---|---|
| 一两处独立委派 | `subagent`（离不开本对话上下文才用 `subagent_fork`） | 独立委派可在同一条消息并行发起，prompt 各自自包含（§4）。经验：互不依赖的子任务 ≤ 2 个 |
| 须分工并跟踪共享工作 | **Agent Teams 任务板** + `subagent` | 官方：需要共享看板（分工、依赖、归属）时用。经验：并行写入 ≥ 3 路、有依赖或需交接时优先 |
| 用户明确要 workflow，或大规模多智能体编排 | `workflow` | 官方只在这两种情况下用；前台会阻塞父回合到全部完成，父会话只收到最终 JSON；`run_in_background: true` 立即返回 job id |

**任务板**：工具列表有 `team_task_*` 才可用（Team 工具只在开启 Team 的根会话树可见）；没有就请用户启用，或改用 `subagent + send_message/list_agents`。先建齐全部任务再派人：`subject` 结果导向、`description` 自包含并写验收、`write_scopes` 用互不重叠的工作区相对前缀（无写入传 `[]`）、`blocked_by` 指前置 id。给子智能体的 prompt 写 `Timeline: tree=<id>; tasks=<ids>`，让它按 `get → claim（带最新 expected_revision；仅 pending 且依赖全完成时可 claim；变更为 CAS）→ 执行 → complete` 办理；没有时写「无 Timeline 任务，直接完成并回报」。任务变化不会唤醒子智能体，也不结束 `wait_agent`：要谁行动就用 `send_message`。容量以 `list_agents` 的 `limit` 为准（`maxActiveSubagents` 默认 8，每个子智能体树一个池，root 不占槽；满时新委派或冷恢复被拒且不排队）。等待、归属与失败细则见 `references/teams.md`。

## 3. 路由与 effort

- **路由**：按 §1 清单的「派遣约定」（默认路由、回退链、并发上限、effort 映射、看图模态等本机约定都在那里）；可用路由与 effort 以 `list_subagent_models` 为准。
- **effort**：清单没写时按任务难度取该路由从低到高的档位——简单 / 常规 / 难 → 低档 / 中间档 / 高档（经验判断）；档位以工具输出的 `(default)` 为准。
- **并发**：总并发不超过 `list_agents` 报的 `limit`。

## 4. 写 prompt 并派遣

`subagent` 的 `prompt` 是子智能体收到的全部任务指令（非 fork 看不到本对话），必须自包含；原则、骨架、示例与反例见 `references/prompt-template.md`。

- **自包含**：目标、可机械核对的验收、只写它读不到的事实/路径；给它能跑出 pass/fail 的检查。
- **范围**：允许写 / 不碰 / 禁止项写清（含不 `git add/commit/push`、不改全局配置、不再派遣、不绕过审批）；说明权限启动后不可扩大、需要审批的操作会被自动拒绝、受限写进回复。
- **产出**：最终答复自含结论、改动路径:行、验证命令与结果、未决问题；找不到定论要说明实际找到什么、仍不确定什么；用任务板写 Timeline 行，否则写「无 Timeline 任务，直接完成并回报」。
- **工作区约定**：临时文件放 `.tmp/<task-slug>/`，交接文档放 `./HANDOVER/<topic>.md`；其它已有约定照写。

参数形状以工具 schema 为准；路由按 §3，`subagent_fork` 不传路由、背景可只写增量与约束。并行任务同一条消息发起，写范围互斥。研究出处见 `references/prompt-sources.md`。

## 5. 等待、复核与回写

- `subagent` 立即返回名字，不等结果；父会话在线时完成通知自动送达，到达空闲的父会话会开一个独立新回合。**只剩等待时直接结束回合**（官方指引），不要轮询；只有必须留在本回合时才用 `wait_agent`——默认等 30 秒，只在有新输入或超时时返回，不消费输入、不启动智能体；任务变化不会结束等待（`wait_agent` 只等调用者自己的下一步收件箱）。
- 完成通知只含子智能体的最终非空文本、可用时的结构化结果（`Structured result`）、安全诊断与状态行，不含工具输出、完整对话与推理：交付物和证据要让它写进最终答复。若它最后一步是 `send_message`，通知会省略最终答复（那条消息也要写全结果与证据）；失败时通知带诊断（如 `Subagent failure (code: RATE_LIMIT; HTTP status: 429)`），据此判断是路由 / 限额问题还是任务本身失败。
- 子智能体失败：路由 / 限额类按 §3 与清单「派遣约定」换路由原样重派；任务本身失败用 `send_message` 补充指令一次，再失败就 root 接手（经验判断）。`inactive` 的子智能体可 `send_message` 恢复一个回合；`list_agents` 的状态只表示回合活动，不代表任务完成度。
- **复核**：子智能体完成自检后 `complete` 并回传证据；root 逐个 `team_task_get` 复核 diff / 测试，不合格就 `reopen` 并 `send_message` 返工，合格才接受。读它的 diff、跑最小测试；不通过就带着具体条目 `send_message` 让它修（经验判断：不自己重写，便于保持子任务上下文）。
- **归属**：不活跃、被中断、进程退出、失败都不会自动释放归属，需 root `reassign` 或 `release`。
- 回写：实测发现的路由问题（限速、超时、模态、失败）记进 `LOCAL_MODELS.md` 的「备注」列（§6）。

## 6. 清单维护

有实测路由 / 配额 / 模态变化或用户指定了线上存在的新路由时才改清单；照 `LOCAL_MODELS.example.md` 填。不入库与敏感信息规则见 §0.5。
