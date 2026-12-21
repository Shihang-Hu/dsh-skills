---
name: subagent-dispatch
description: 派遣子智能体或智能体团队（Agent Teams 任务板）：先读本机 `LOCAL_MODELS.md`（不入库）并以 `list_subagent_models` 核对路由；默认、回退与付费规则按本机清单，按用户指定或任务特点选 provider/model/reasoning_effort，按需用任务板。当用户要求「派遣/委派/分给子智能体」「起团队/任务板」「并行开几个 agent」「用某模型跑子任务」或需拆分并行工作时使用。
metadata:
  version: "1.6"
  updated: "2026-12-21"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# 子智能体派遣

## 0. 硬约束

1. **委派为取舍**：数步可成、无需并行的小改动直接处理更快、请求更少（经验判断）；用户指定路由则照办，不得以「可直接完成」拒绝。委派适用于可独立验收、写范围不重叠的子任务。默认深度 1（`maxDepth` 默认 1）：多层任务由 root 拆分，并在 prompt 写明「不再派遣子智能体」。
2. **路由以 `list_subagent_models` 为准**：`subagent` 的 `provider`、`model` 须同时给，`reasoning_effort` 依赖二者；三者全省略时依次取工具/提供方默认路由 → Host `defaultModel`（用其默认档）→ 父会话当前选择（provider、model 及父显式设置的 effort；父未设 effort 则用模型默认档）。`subagent_fork` 继承已完成回合、不见进行中回合，Web/Desktop 预设不为其暴露路由参数，仅任务依赖本对话上下文时使用。
3. **本机约定只在清单**：默认路由、回退链、并发上限、effort 映射、输入模态全读 `LOCAL_MODELS.md`「派遣约定」（§1）；按量付费路由须先经用户同意。
4. **写入不重叠**：并行子智能体写范围互斥并在 prompt 写明；任务板 `write_scopes` 仅建议，非锁。
5. **清单不入库**：入库模板 `LOCAL_MODELS.example.md`；`LOCAL_*.md` 不入库（`LOCAL_MODELS.md` 已在 `.gitignore`），仅记路由、配额、网络与实测表现，禁写入 API key、账号、内网地址。
6. **结果不直接采信**：root 阅读 diff 并运行最小测试后交付；最终答复前收齐所有必需子智能体结果。

## 1. 模型清单与核对

同目录 `LOCAL_MODELS.md` 列本机可用路由与特点，不入库；入库模板 `LOCAL_MODELS.example.md`。「派遣约定」记默认路由、回退链、付费规则、并发上限、effort 映射与输入模态。每次派遣前核对：

1. **读清单**：`LOCAL_MODELS.md` 不存在时复制模板，以 `list_subagent_models` 实测填写。
2. **核对线上**：`list_subagent_models` 读 Host 白名单：无参 → provider；传 `provider` → model；传 `provider` + `model` → effort。以其为准。
3. **处理不一致**：清单有线上无 → 本次不可用，按「派遣约定」更换；线上有清单无 → 先补一行再派遣（§6）。**用户指定优先**：能唯一映射清单路由则采用；不能唯一对应或本次不可用 → 说明并提供清单让用户选，不得猜测；完整路由线上存在而清单未收录 → 先补清单（§6）；字面规则见 `LOCAL_MODELS.example.md`。

## 2. 协作形态：一个 / 多个 / 任务板 / workflow

官方标准为主依据，表中「经验提示」仅为经验判断；不得为显得并行而拆小任务。

| 需求形态 | 选择 | 要点 |
|---|---|---|
| 一至两处独立委派 | `subagent`（仅依赖本对话上下文时用 `subagent_fork`） | 可同一消息并行发起，prompt 各自自包含（§4）。经验：互不依赖子任务 ≤ 2 个 |
| 须分工并跟踪共享工作 | **Agent Teams 任务板** + `subagent` | 官方标准：需共享看板（分工、依赖、归属）时用。经验：并行写入 ≥ 3 路、有依赖或需交接时优先 |
| 用户明确要 workflow，或大规模多智能体编排 | `workflow` | 官方仅限此两种；前台阻塞父回合至全部完成，父会话仅收到最终 JSON；`run_in_background: true` 立即返回 job id |

**任务板**：仅工具列表含 `team_task_*` 时可用；Team 工具只在开启 Team 的根会话树可见。无则请用户启用或改用 `subagent + send_message/list_agents`。先建齐任务再派遣：`subject` 结果导向，`description` 自包含并写明验收标准，`write_scopes` 用互不重叠的工作区相对前缀（无写入传 `[]`），`blocked_by` 指向前置任务 id。子智能体 prompt 写明 `Timeline: tree=<id>; tasks=<ids>`，按 `get → claim（带最新 expected_revision；仅 pending 且依赖全完成时可 claim；变更为 CAS）→ 执行 → complete` 执行；不用任务板则写「无 Timeline 任务，直接完成并回报」。任务变化不唤醒子智能体，也不结束 `wait_agent`；需其行动时用 `send_message`。容量以 `list_agents` 的 `limit` 为准（`maxActiveSubagents` 默认 8，每棵子智能体树独立池，root 不占槽；满时新委派或冷恢复被拒且不排队）。等待、归属与失败细则见 `references/teams.md`。

## 3. 路由与 effort

- **路由**：按 §1 清单「派遣约定」（默认、回退链、并发上限、effort 映射、输入模态）；可用路由与 effort 以 `list_subagent_models` 为准。
- **effort**：清单未说明时按难度取该路由从低到高档位：简单/常规/难 → 低/中间/高档（经验判断）；档位名以工具输出的 `(default)` 为准。
- **并发**：不超过 `list_agents` 返回的 `limit`。

## 4. 写 prompt 并派遣

`subagent` 的 `prompt` 即子智能体收到的全部任务指令（非 fork 看不到本对话），须自包含；原则、骨架、示例与反例见 `references/prompt-template.md`。

- **自包含**：写明目标与可机械核对的验收标准；仅给其无法读取的事实与路径；给出可执行、可判 pass/fail 的检查。
- **范围**：列明允许写、不得改、禁止项（不得 `git add/commit/push`、改全局配置、再派遣、绕过审批）；权限启动后不可扩大，需审批操作会被自动拒绝，受限情况写入回复。
- **产出**：最终答复须自含结论、改动位置（路径:行）、验证命令与结果、未决问题；无法定论时说明实际发现与仍不确定处；用任务板填 Timeline 行，否则写「无 Timeline 任务，直接完成并回报」。
- **工作区**：临时文件置 `.tmp/<task-slug>/`，交接文档置 `./HANDOVER/<topic>.md`；其他既有约定也写明。

参数形状以工具 schema 为准；路由按 §3，`subagent_fork` 不传路由，背景仅写增量与约束。并行任务应在同一条消息发起，写范围互斥。研究出处见 `references/prompt-sources.md`。

## 5. 等待、复核与回写

- `subagent` 立即返回名称，不等结果；父在线时完成通知自动送达，到达空闲父会话会开启独立新回合。**只剩等待时直接结束回合**（官方指引），不轮询；必须留在本回合时才用 `wait_agent`（默认 30 s，仅新输入或超时返回，不消费输入、不启动智能体；任务变化不结束等待，只等调用者自己的下一步收件箱）。
- 完成通知仅含最终非空文本、可用时的结构化结果（`Structured result`）、安全诊断与状态行，不含工具输出、完整对话与推理：须要求其将交付物与证据写入最终答复。最后一步若为 `send_message`，通知会省略最终答复（该消息也须含完整结果与证据）；失败附诊断（如 `Subagent failure (code: RATE_LIMIT; HTTP status: 429)`），据此判断路由/限额问题或任务失败。
- 子智能体失败：路由/限额类按 §3 与清单「派遣约定」换路由后重派原任务；任务本身失败用 `send_message` 补指令一次，再失败由 root 接管（经验判断）。`inactive` 可用 `send_message` 恢复一回合；`list_agents` 状态仅表回合活动，不代表任务完成度。
- **复核**：子智能体自检后 `complete` 并回传证据；root 逐个 `team_task_get` 复核 diff/测试，合格才接受；不合格 `reopen` 并经 `send_message` 要求修改。root 须阅读 diff 并运行最小测试，不通过时附具体条目（经验判断：由子智能体修改而非 root 重写，以保子任务上下文）。
- **归属**：不活跃、中断、进程退出、失败均不自动释放归属，需 root `reassign` 或 `release`。
- 回写：实测路由问题（限速、超时、输入模态、失败）记 `LOCAL_MODELS.md`「备注」列，较长记录写入「实测记录」（§6）。

## 6. 清单维护

仅在实测路由、配额或输入模态变化，或用户指定线上存在的新路由时改清单；按 `LOCAL_MODELS.example.md` 填写。不入库与敏感信息规则见 §0.5。
