# 派遣 prompt 模板

写给子智能体的 prompt 是它收到的全部任务指令（非 fork 看不到本对话）。先看原则，再套骨架；示例里的路由参数一律是占位符，实际取值按 `SKILL.md` §3 选。

## 1. 原则

1. 先写目标与完成的样子：一句讲清要交付什么、为什么重要、做完后文件或仓库应变成什么样，并把要改的文件、症状与“fixed”的定义放在前面，能省掉一轮返工。（原文陈述 + 推断；https://code.claude.com/docs/en/best-practices）
2. 把非 fork 子智能体当空白上下文的专家来交代：它看不到本对话、已读文件与已用技能，所以要给足本会话已确认、但它自己查不到或要花时间重新摸索的事实、决策、路径与约束，同时不必替它复述从仓库里读得到的目录结构。（原文陈述 + 推断；https://code.claude.com/docs/en/sub-agents、https://code.claude.com/docs/en/best-practices、https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-custom-agents；DSH 官方（`dsh-tool-subagent/README.md`））
3. 一次只派一个聚焦且可独立验收的任务，并记住拆细有成本：每个子智能体都有固定启动开销，把同样的活拆成更多更窄的 brief 反而可能更贵，所以只在真正独立时才拆、才并行。（原文陈述 + 推断；https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small）
4. 范围写成三张清单——允许写哪些路径、不碰哪些路径、禁止什么（不推送、不改全局配置、不再派遣子智能体、不尝试需要审批的操作）：但要明白“不碰”只是指令而不是权限边界，子智能体权限在启动时固定、不能从内部扩大，需要审批的操作会被自动拒绝，所以让它把受限情况写进回复。（原文陈述 + 推断 + DSH 官方（`dsh-subagent/README.md`）；https://code.visualstudio.com/docs/copilot/customization/custom-agents）
5. 输出要可核对并带证据：要求给文件与行号、命令及输出摘要、diff 统计、URL 或引文，找不到定论时说明实际找到什么、什么仍不确定，而不是给模糊结论。（原文陈述 + 经验判断；https://code.claude.com/docs/en/best-practices、https://code.visualstudio.com/docs/copilot/customization/custom-agents、https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small）
6. 把验收写成能跑出 pass/fail 的检查：优先给一条可运行的测试、类型检查或脚本并让子智能体自己跑到通过，复核任务则对照 SPEC 或验收标准逐条检查，并明确“跳过风格类问题”，否则被要求找问题的审查者总能找出点什么。（原文陈述；https://code.claude.com/docs/en/best-practices）
7. 明确返回方式：要求子智能体把结果与证据写进最终答复（用固定的四段结构），因为 root 只收到它的最终非空文本与诊断、看不到过程；若它最后一步是给 root 发消息，那条消息本身也必须含结果与证据。（DSH 官方（`dsh-subagent/README.md`）；推断）
8. 大材料落盘而不是塞进上下文：把中间产物、长日志与进度写进约定的 `.tmp/<task-slug>/` 文件并回传路径，交接文档写 `./HANDOVER/<topic>.md`，因为文件系统可当外部记忆、压缩后仍可恢复。（原文陈述 + 经验判断；https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus）
9. 不隐藏失败与不确定：要求子智能体报告试过什么、哪里失败或受限、哪些结论证据不足，不要只报喜，保留失败痕迹有助于纠正而不是重复踩坑。（原文陈述；https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus、https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small）
10. 用新鲜上下文做独立复核：把实现交给另一个没看过过程的子智能体，让它对照规格与验收标准复核改动，它没有实现者的推理包袱，但也要告诉它看什么、不看什么，否则会过度挑刺。（原文陈述；https://code.claude.com/docs/en/best-practices）

## 2. subagent prompt 骨架

```text
目标：<交付什么、为什么重要；root 会据此验收的成功标准>
背景与输入：<已确认的事实、已定决策、绝对路径、相关约束与失败日志摘要；只写它读不到或要重新摸索的，不要替它复述仓库里读得到的目录结构；本 prompt 之外它看不到本对话>
范围：只写 <路径…>；不碰 <路径…>；禁止 <git add/commit/push、改全局配置、再派遣子智能体、其它>；不尝试需要审批或提权的操作——遇到权限限制就把具体操作与原因写进回复
输出：最终答复即交付，必须自含结果与证据（root 只收到最终文本，看不到过程）：结论 / 改动清单（路径:行）/ 验证方式与结果（命令、退出码、输出摘要、diff 统计）/ 未解决问题（试过什么、哪里失败或受限、哪些没有定论）
验收：<可机械核对的条目：检查命令与期望结果、文件存在、格式、用例数；root 会复跑>
Timeline: tree=<id>; tasks=<ids>（不用任务板时整行改写为：无 Timeline 任务，直接完成并回报）
工作区约定：临时文件放 .tmp/<task-slug>/，交接文档放 ./HANDOVER/<topic>.md；<其它已有约定>
```

填写说明：`<...>` 全部替换成实值。用 `subagent` 时这是它收到的全部任务上下文；`subagent_fork` 用同一骨架即可，但它继承本对话的已完成回合、不能选路由，不传 `provider`/`model`/`reasoning_effort`，背景可只写增量与约束。子智能体的权限在启动时固定、不能从内部扩大，需要审批的操作会被自动拒绝，所以不要在 prompt 里安排提权或绕过审批。`Timeline` 行：用任务板时填真实的 `tree` 与 `tasks` id，并要求子智能体按 `team_task_get` → `team_task_update action=claim`（带 `expected_revision`）→ 执行 → `action=complete` 的流程办（见 `SKILL.md` §2）；不用任务板时整行写「无 Timeline 任务，直接完成并回报」。

## 3. 任务板 description 骨架

`team_task_create` 的 `description` 自包含：目标、背景与输入、范围（与 `write_scopes` 一致，写工作区相对路径；无写入传 `[]`）、输出、验收标准。`subject` 用简短的结果导向短语；依赖用 `blocked_by` 指向前置任务 id；对应 `subagent` prompt 用「Timeline: tree=<id>; tasks=<ids>」标明所属任务（id 用 `team_task_create` 的返回值）。

与 prompt 一样，`description` 也要写清返回要求：完成后在最终答复（或给 root 的消息）里自含结果与证据，因为 root 只收到最终非空文本与诊断（DSH 官方）。

## 4. 示例

### 4.1 常规子任务（`subagent`）

调用参数（示意；路由按 `SKILL.md` §3 选好后替换占位符）：

```yaml
description: "补充解析函数单元测试"   # DSH 官方：3–5 词、用用户当前请求的语言
name: "parse-duration-tests"          # 可选；省略自动 agent-N；1–32 个小写字母/数字/连字符，字母开头，不能是 lead
provider: "<provider>"
model: "<model>"
reasoning_effort: "<档位>"            # 三者按 §3；provider 与 model 必须同给
```

prompt：

```text
目标：为 src/utils/parse.py 的 parse_duration 补充单元测试，让 tests/test_parse.py 通过，使后续重构有回归保护；成功标准是新增用例全绿并覆盖下面列出的边界。
背景与输入：仓库根为 C:\repo，用 pytest；实现位于 src/utils/parse.py 第 40–80 行，先读它，不要改；parse_duration 接受 "1h30m"、"45s" 这类组合时长，非法输入抛 ValueError（已确认）。你从新上下文起步，看不到本对话。
范围：只写 tests/test_parse.py；不碰 src/ 与其它文件；禁止 git add/commit/push、改全局配置、再派遣子智能体；不尝试需要审批或提权的操作，遇到权限限制就把具体操作与原因写进回复。
输出：最终答复即交付，必须自含结果与证据（root 只收到最终文本，看不到过程）：结论 / 改动清单（路径:行）/ 验证方式与结果（命令、退出码、输出摘要、diff 统计）/ 未解决问题（试过什么、哪里失败或受限、哪些没有定论）。
验收：python -m pytest tests/test_parse.py -q 全绿；新增 ≥ 6 个用例，覆盖空串、非法单位、秒/分/时组合与超大数值。
Timeline: 无 Timeline 任务，直接完成并回报
工作区约定：临时文件放 .tmp/parse-duration-tests/，交接文档放 ./HANDOVER/parse-duration-tests.md（需要交接时）。
```

### 4.2 任务板复核任务（`subagent` + Agent Teams 任务板）

先 `team_task_create`（参数示意）：

```yaml
subject: "复核迁移脚本的幂等性"
description: "目标：判断 scripts/migrate.py 重复执行是否幂等并给出证据。背景与输入：需求见 docs/migration-spec.md，实现是 scripts/migrate.py，测试在 tests/，仓库根为 C:\\repo。范围：只读上述源码、测试与规格；只写 .tmp/migrate-review/；不修改源码与测试；禁止 git add/commit/push、改全局配置、再派遣子智能体；不尝试需要审批或提权的操作。输出：报告写 .tmp/migrate-review/report.md，并在最终答复给出结论、证据与未解决问题。验收：每个问题给 路径:行、复现命令与观察结果；对照规格逐条列通过/未通过；跳过风格类问题。返回方式：最终答复自含结果与证据（root 只收到最终文本）。"
write_scopes: [".tmp/migrate-review/"]
blocked_by: []
```

`subagent` 调用参数（示意）：

```yaml
description: "复核迁移脚本幂等性"      # DSH 官方：3–5 词、用用户当前请求的语言
name: "migrate-idempotency-review"     # 可选；省略自动 agent-N
provider: "<provider>"
model: "<model>"
reasoning_effort: "<档位>"             # 三者按 §3；provider 与 model 必须同给
```

prompt：

```text
目标：复核 scripts/migrate.py 重复执行是否幂等，对照 docs/migration-spec.md 逐条检查并给出可复现的证据；成功标准是每个结论都能由命令输出或代码位置支撑。
背景与输入：仓库根为 C:\repo；需求见 docs/migration-spec.md，实现是 scripts/migrate.py，测试在 tests/；你从新上下文起步，看不到本对话，先读这三处再下结论。
范围：只读 scripts/migrate.py、tests/ 与 docs/migration-spec.md；只写 .tmp/migrate-review/；不修改源码与测试；禁止 git add/commit/push、改全局配置、再派遣子智能体；不尝试需要审批或提权的操作，遇到权限限制就把具体操作与原因写进回复。
输出：报告写入 .tmp/migrate-review/report.md；最终答复即交付，必须自含结果与证据（root 只收到最终文本）：结论 / 问题清单（路径:行）/ 验证方式与结果（复现命令、退出码、输出摘要）/ 未解决问题。
验收：对照 docs/migration-spec.md 逐条列通过/未通过；每个问题给 路径:行、复现命令与观察结果；跳过风格类问题；若没有发现问题，明确写“未发现”及未覆盖的范围。
Timeline: tree=<id>; tasks=<ids>
工作区约定：临时文件放 .tmp/migrate-review/，交接文档放 ./HANDOVER/migrate-review.md（如需交接）；完成后先 team_task_update action=complete（带 expected_revision），再给最终答复。
```

子智能体按 `team_task_get` → `team_task_update action=claim`（带 `expected_revision`）→ 执行 → `action=complete` 的流程办（见 `SKILL.md` §2）；`<id>`/`<ids>` 换成 `team_task_create` 返回的真实 id。`subagent_fork` 用同一骨架，但继承本对话、不能选路由，不传 `provider`/`model`/`reasoning_effort`。

## 5. 反例

1. “帮我看看这个仓库，有问题告诉我。”——没有目标、输出格式与验收标准，root 无法核对，也容易收到泛泛而谈的答复。
2. 只把已确认的决策、路径或失败日志留在本对话里，让子智能体自己重新摸索或猜测——它看不到本对话。
3. 只写“不要改别的文件”，却不给允许写的路径、也不要求 diff 与命令输出作为证据。
4. 安排子智能体自行申请提权、绕过审批或再派遣子智能体——权限启动时固定，需要审批的操作会被自动拒绝。
5. 复核任务不说明依据（SPEC/验收标准）与排除项（如风格），或只要求回一句“已完成”而不附证据与未解决项。

## 6. 参考来源

以下 URL 均为本轮实际 `web_fetch` 成功（HTTP 200）的页面；要点以抓取到的正文为准，`web_search` 摘要只用于找链接。

- https://code.claude.com/docs/en/sub-agents — Claude Code Docs《Create and use specialized AI subagents in Claude Code…》：非 fork 子智能体从隔离的上下文窗口开始，看不到对话历史、已用技能与已读文件；description 决定何时委派且应简短；fork 继承父对话。（原文陈述）
- https://code.claude.com/docs/en/best-practices — Claude Code Docs《Best practices for Claude Code》：prompt 要具体（点名文件、描述症状、说清修复标准）；要求提供命令与输出作为证据；审查子智能体对照 SPEC 且跳过风格问题；子智能体适合并行、隔离噪声与独立复核，但会额外消耗 token。（原文陈述）
- https://code.visualstudio.com/docs/copilot/customization/custom-agents — VS Code Docs《Custom agents in VS Code》：给具体决策与有用结果而不是人设；输出要带文件与行号；明确说“指令指导模型但不保证遵守，仅靠‘不要编辑’不是权限边界”。（原文陈述）
- https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-custom-agents — GitHub Docs《Custom agents》：子智能体是在独立上下文窗口中做委派工作的 agent，独立任务可并行，中间细节不进入主对话。（原文陈述）
- https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus — Manus《AI代理的上下文工程：构建Manus的经验教训》：把文件系统当外部记忆、压缩保持可恢复；用复述 todo 把目标拉回注意力；保留错误上下文；警惕少样本惯性。（原文陈述）
- https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small — Claude Cookbook《Orchestrator pattern: big models for planning, small models for execution》：worker prompt 要求具体答案与 URL/引文证据，找不到定论要说明实际找到什么与仍不确定什么；拆成更多更窄的 brief 反而增加账单；验证标准只覆盖写进去的内容；orchestrator 只知道你告诉它的 worker 行为。（原文陈述）
