---
name: subagent-dispatch
description: 派遣子智能体或智能体团队（Agent Teams 任务板）承接可委派的工作：先读本机模型清单 LOCAL_MODELS.md（不入库）并用 list_subagent_models 核对路由；默认路由、回退与付费规则按本机清单 LOCAL_MODELS.md 的派遣约定，按用户指定或任务特点选 provider/model/reasoning_effort，按需求决定是否用团队任务板。当用户要求「派遣/委派/分给子智能体」「起团队/任务板」「并行开几个 agent」「用某模型跑子任务」或需要拆分并行工作时使用。
metadata:
  version: "1.3"
  updated: "2026-12-17"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# 子智能体派遣（模型清单 → 协作形态 → 派遣 → 复核）

流程：拆需求 → 读 `LOCAL_MODELS.md` 并用 `list_subagent_models` 核对（§1）→ 选协作形态（§2）→ 选路由与 effort（§3）→ 写自包含 prompt 派遣（§4）→ 等待、复核、回写清单（§5）。清单的维护规则见 §6。

## 0. 硬约束

1. **委派与否是取舍，不是禁令**：几步就能完成、无需并行的小改动，直接做通常更快、更省请求（经验判断）；用户指明路由时照做，不以「能直接做完」为由推掉。委派适合可独立验收、写入不重叠的子任务。默认深度 1 层（`maxDepth` 默认 1）：多层由 root 拆，prompt 里写明「不再派遣子智能体」。
2. **路由以 `list_subagent_models` 为准**：`subagent` 的 `provider` 与 `model` 必须同给，`reasoning_effort` 依赖二者；三者全省 → 先取工具 / 提供方配置的默认路由；没有时若配置了 Host `defaultModel` 就用它（effort 用该模型的默认档）；否则继承父会话当前选择（provider、model 及父已显式设置的 effort；父未设置 effort 时用模型默认档）。`subagent_fork` 继承已完成回合、看不到进行中的回合，Web/Desktop 预设不为它暴露路由参数，只在子任务离不开本对话上下文时用。
3. **本机约定读清单**：默认路由、回退链、并发上限、effort 经验映射、看图模态等本机信息，一律读 `LOCAL_MODELS.md` 的「派遣约定」节；按量付费的路由先征得用户同意。
4. **写入不重叠**：并行子智能体的写范围互斥并在 prompt 里写明；任务板的 `write_scopes` 只是建议，不是锁。
5. **清单不入库**：入库的是模板 `LOCAL_MODELS.example.md`；`LOCAL_MODELS.md` 已被 `.gitignore` 忽略，只记路由、配额、网络与实测表现，不写 API key、账号、内网地址。
6. **子智能体结果不直接采信**：root 读 diff / 跑最小测试后再交付；最终答复前收齐所有必需子智能体的结果。

## 1. 模型清单与核对

同目录 `LOCAL_MODELS.md` 列出本机当前可用子智能体路由及其特点，不入库，入库的是模板 `LOCAL_MODELS.example.md`。每次派遣前按下面三步核对：

1. **读清单**：`LOCAL_MODELS.md` 不存在时，复制 `LOCAL_MODELS.example.md`，用 `list_subagent_models` 实测填好再用；「派遣约定」节读默认路由、回退链、付费规则、并发上限、effort 映射与看图模态。
2. **核对线上**：`list_subagent_models` 读 Host 当前白名单：无参 → provider 列表；传 `provider` → model 列表；传 `provider` + `model` → effort 列表。以它为准。
3. **处理不一致**：清单有、线上无 → 该路由本次不可用，按清单「派遣约定」换；线上有、清单无 → 先在清单补一行再派遣（§6）。**用户指明模型**：用户给的名字与清单「路由」列按字面比对——等于某条 `provider/model` 就用它；只等于某个 provider（如 `provider-a`）且该 provider 在清单中只有一条路由，就用那条；只给 model 段（如 `model-1`，清单里有两条）不算匹配；无法唯一对应时列出清单请用户选，不猜。用户给出的完整路由经 `list_subagent_models` 确认线上有、清单没有 → 先在清单补一行再用（§6）。用户指明优先于默认规则，该路由不可用时告知并给替代。

机械比对：`python <技能目录>/scripts/models.py check --routes <路由...>` 把线上 `provider/model` 与清单逐条比对（`--file` 指定清单路径，默认技能目录下的 `LOCAL_MODELS.md`）。

## 2. 协作形态：一个 / 多个 / 任务板 / workflow

官方标准是选型主依据，下表「经验提示」列只是经验判断；不要为了「看起来并行」硬拆小任务。

| 需求形态 | 选择 | 官方标准与要点 | 经验提示（经验判断） |
|---|---|---|---|
| 一两处独立委派，不需要共享看板 | `subagent`（子任务离不开本对话上下文时用 `subagent_fork`） | 官方：一两处委派优先普通 subagent 调用；独立委派可在同一条消息里并行发起，各自 prompt 自包含（§4） | 互不依赖的子任务 ≤ 2 个 |
| 被委派的智能体必须分工并跟踪共享工作 | **Agent Teams 任务板** + `subagent` | 官方：需要共享看板（分工、依赖、归属）时用 | 本技能流程：先建完全部任务再派人（下文）；并行写入 ≥ 3 路、任务间有依赖或需要交接时优先考虑 |
| 用户明确要求 workflow，或大规模多智能体编排 | `workflow` | 官方：只在这两种情况下用（例：审计大批文件、迁移、多角度调研）；前台执行会阻塞父回合直到全部完成，父会话只收到最终 JSON（子智能体的中间消息不进父对话）；`run_in_background: true` 立即返回 job id | 大批同构子任务（几十个文件各做同一件事）可考虑 |

**先判断任务板是否可用**：工具列表里有 `team_task_create` / `team_task_list` / `team_task_get` / `team_task_update` → 根会话已开启 Team 模式（新会话默认关闭；根会话在「模型与推理」菜单选 Use Agent Teams，或在 profile 设 `agent-team.defaultEnabled: true` 让新根会话默认开启；关闭会保留任务与子智能体）；没有 → 需要板就请用户开启 Use Agent Teams，等不到就改用 `subagent` + `send_message` / `list_agents` 协调，不要反复问。

**任务板流程**（细则与失败情形见 `references/teams.md`）：

1. `team_task_create` 建任务：`subject` 结果导向；`description` 自包含并写验收标准；`write_scopes` 写工作区相对前缀（不写绝对路径或 `..`），无写入传 `[]`；`blocked_by` 写前置任务 id。**先建完全部任务再派人**，子智能体开工时任务板已齐。
2. 派 `subagent`：prompt 里写「Timeline: tree=<id>; tasks=<ids>」、范围与完成标准，让它自己 `team_task_get` → `team_task_update action=claim`（带最新 `expected_revision`）→ 干活 → `action=complete`；任务仅在 pending 且依赖全部完成时可 claim，所有变更都是 CAS。结果通过消息或最终答复回报。没有 goal 树时写「无 Timeline 任务，直接完成并回报」。
3. 协调：任务变化用 `send_message` 通知在跑的子智能体（任务板变化不会唤醒它们，也不会结束 `wait_agent`）；`list_agents` 看 running/limit（`maxActiveSubagents` 默认 8、每个子智能体树一个池、root 不占槽；满时新委派被拒且不排队）与各子智能体状态，容量满就不再派。
4. 收尾：root 逐个 `team_task_get` 核对结果与 `write_scopes`，复核后再确认完成；不活跃、被中断、进程退出、失败都不会自动释放归属，需 root `reassign` 或 `release`。

## 3. 路由与 effort

- **路由**：按 `LOCAL_MODELS.md` 的「派遣约定」节（默认路由与回退链、付费同意、并发上限、effort 映射、看图模态等本机约定都在那里）；可用路由与 effort 以 `list_subagent_models` 为准。
- **effort**：本机 effort 映射读 `LOCAL_MODELS.md`「派遣约定」；清单没写时按任务难度取该路由从低到高的档位——简单 / 常规 / 难 → 低档 / 中间档 / 高档（经验判断），档位名以 `list_subagent_models` 为准，默认档认输出里的 `(default)` 标记。
- **并发**：总并发不超过 `list_agents` 报的 `limit`（`maxActiveSubagents` 默认 8，每个子智能体树一个池，root 不占槽）。

## 4. 写 prompt 并派遣

`subagent` 的 `prompt` 是子智能体收到的全部任务指令（非 fork 看不到本对话），必须自包含；原则、骨架、示例与反例见 `references/prompt-template.md`。

- **目标与验收**：一句话说明交付什么、为什么重要；验收写成可机械核对的条目（测试命令、文件存在、格式），并给一条能跑出 pass/fail 的检查。
- **背景与输入**：给足已确认的事实、决策、绝对路径与约束——只写它读不到或要重新摸索的，别让它重新调研，也别替它复述仓库里读得到的目录结构。
- **范围**：写清只写哪些路径、不碰哪些路径、禁止事项（不 `git add/commit/push`、不改全局配置、不再派遣子智能体）。「不碰」只是指令、不是权限边界：权限启动时固定、不能从内部扩大，需审批的操作会被自动拒绝，让它把受限情况写进回复。
- **输出与证据**：要求按「结论 / 改动清单（路径:行）/ 验证方式与结果 / 未解决问题」返回，附命令与输出摘要、diff 统计；找不到定论要说明实际找到什么、什么仍不确定。
- **Timeline 行**：用任务板时写「Timeline: tree=<id>; tasks=<ids>」，并按 `team_task_get` → `claim`（带 `expected_revision`）→ 执行 → `complete` 办（§2）；没有则写「无 Timeline 任务，直接完成并回报」。
- **工作区约定**：临时文件放 `.tmp/<task-slug>/`，交接文档放 `./HANDOVER/<topic>.md`。

参数：`description` 按官方规定写 3–5 词、用用户当前请求的语言；`name` 可选（省略自动 `agent-N`），要起名就用 1–32 个小写字母/数字/连字符、字母开头、不能是 `lead`；`provider`/`model`/`reasoning_effort` 按 §3 选（`provider` 与 `model` 必须同给）。`subagent_fork` 继承已完成回合、不能选路由，不传路由参数。并行任务在同一条消息里一起发起，各自写范围互斥。

**DSH 官方返回指引**：子智能体的最终答复必须自含结果与证据——root 只收到它的最终非空文本、可用的结构化结果与诊断，看不到完整 transcript、工具输出或推理；若它最后一步是给 root 发消息，完成通知会省略最终答复，所以那条消息本身也必须含结果与证据。

## 5. 等待、复核与回写

- `subagent` 立即返回名字，不等结果；父会话仍在线时完成通知自动送达，到达空闲的父会话会开启一个独立新回合。**只剩等待时直接结束回合**（官方指引），不要轮询或空等；只有必须留在本回合时（例如还要在本轮内接着处理结果）才用 `wait_agent`——它默认等 30 秒，只在有新输入或超时时返回，不消费输入、也不启动智能体，任务变化不会结束等待。
- 完成通知只含子智能体的最终非空文本、可用时的结构化结果（`Structured result`）、安全诊断与状态行，不含工具输出、完整对话与推理过程：交付物和证据要让它写进最终答复。若它最后一步是 `send_message`，通知会省略最终答复并说明这一点（消息里要写全结果与证据）；失败时通知带诊断，如 `Subagent failure (code: RATE_LIMIT; HTTP status: 429)`，据此判断是路由 / 限额问题还是任务本身失败。
- 子智能体失败：路由 / 限额类按 §3 与 `LOCAL_MODELS.md`「派遣约定」换路由原样重派；任务本身失败用 `send_message` 补充指令一次，再失败就 root 接手（经验判断）。`inactive` 的子智能体可 `send_message` 恢复一个回合；`list_agents` 的状态只表示回合活动，不代表任务完成度。
- 复核：读它的 diff、跑最小测试；不通过就带着具体条目 `send_message` 让它修（经验判断：不自己重写，便于保持子任务上下文）。
- 回写：实测发现的路由问题（限速、超时、模态、失败）记进 `LOCAL_MODELS.md` 的「备注」列（§6）。

## 6. 清单维护

- **何时更新**（按需）：`list_subagent_models` 的 provider/model 与清单不一致；用户指明了清单外、线上存在的完整路由；实测出现配额、网络、模态、失败等问题，或默认路由、回退链、effort 映射需要调整。
- **怎么更新**：编辑 `LOCAL_MODELS.md`，格式同模板 `LOCAL_MODELS.example.md`——一行一个路由，4 列：`路由`、`计费·配额·网络`、`适用 / 不适用`、`备注（实测日期）`；本机派遣规则写进「派遣约定」节；改完跑 `python <技能目录>/scripts/models.py check`。
- **不入库与敏感信息**：入库的是模板 `LOCAL_MODELS.example.md`；`LOCAL_MODELS.md` 已被 `.gitignore` 忽略，除非强制（别 `git add -f`），否则 `git add -A` 不会带上它。只记路由、配额、网络与实测表现，不写 API key、账号、内网地址。
