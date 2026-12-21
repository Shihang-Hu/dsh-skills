# 派遣 prompt 模板

`prompt` 即子智能体收到的全部任务指令（非 fork 看不到本对话）。先读原则，再用骨架；示例路由为占位符，取值按 `SKILL.md` §3。

## 1. 原则

1. **目标与完成标准先行**：用一句话写交付物、重要性及完成后的文件或仓库状态；把待改文件、症状与“fixed”的定义置于开头。
2. **非 fork 子智能体仅有空白上下文**：看不到本对话、已读文件与已用技能；提供其无法自行查到或需重新摸索的事实、决策、路径与约束，不复述可直接读取的目录结构。
3. **一次一个聚焦、可独立验收的任务**：子智能体有固定启动开销，仅任务确实独立时拆分或并行。
4. **范围写成三张清单**：允许写入路径、不得修改路径、禁止操作（不推送、不改全局配置、不再派遣、不尝试需审批操作）。「不得修改」仅为指令，非权限边界；权限启动时固定，无法扩大；需审批操作会被自动拒绝，须要求将受限情况写入回复。
5. **输出可核对并附证据**：文件与行号、命令及输出摘要、diff 统计、URL 或引文；无法定论时写实际发现与仍不确定处。
6. **验收写成可判 pass/fail 的检查**：优先给可运行测试、类型检查或脚本，要求跑至通过；复核任务对照 SPEC 或验收标准逐条检查，并明确跳过风格类问题。
7. **明确返回方式**：结果与证据写入最终答复（固定四段结构），因 root 仅收到最终非空文本与诊断，看不到过程；若最后一步是向 root 发消息，该消息也须含结果与证据。
8. **大材料落盘**：中间产物、长日志与进度写 `.tmp/<task-slug>/` 并回传路径；交接文档写 `./HANDOVER/<topic>.md`。
9. **不隐藏失败与不确定性**：报告尝试过什么、何处失败或受限、哪些结论证据不足。
10. **独立复核用全新上下文**：交给未参与的另一子智能体对照规格与验收标准复核，并说明审查范围与排除项。

> 研究出处、原文摘要与逐条归因（原文陈述/推断/经验判断）见 `references/prompt-sources.md`。DSH 依据：非 fork 子智能体看不到本对话；root 仅收到最终非空文本/结构化结果与诊断；权限启动时固定，需审批操作会被自动拒绝。

## 2. `subagent` prompt 骨架

```text
目标：<交付内容、重要性；root 据以验收的成功标准>
背景与输入：<已确认事实、已定决策、绝对路径、相关约束、失败日志摘要；仅写子智能体无法读取或需重新摸索的内容，不复述仓库中可直接读取的目录结构；本 prompt 之外看不到本对话>
范围：仅写入 <路径…>；不得修改 <路径…>；禁止 <git add/commit/push、改全局配置、再派遣子智能体、其他>；不尝试需审批或提权的操作；遇权限限制时将具体操作与原因写入回复
输出：最终答复即交付，须自含结果与证据（root 仅收到最终文本，看不到过程）：结论 / 改动清单（路径:行）/ 验证方式与结果（命令、退出码、输出摘要、diff 统计）/ 未解决问题（尝试过什么、何处失败或受限、哪些尚无定论）
验收：<可机械核对的条目：检查命令与期望结果、文件存在、格式、用例数；root 将重新运行>
Timeline: tree=<id>; tasks=<ids>（不用任务板时整行改写为：无 Timeline 任务，直接完成并回报）
工作区约定：临时文件存于 .tmp/<task-slug>/，交接文档存于 ./HANDOVER/<topic>.md；<其他已有约定>
```

`<...>` 全部替换为实际值。`subagent` 凭此获得全部任务上下文；`subagent_fork` 可用同骨架，但继承已完成回合，不传 `provider`/`model`/`reasoning_effort`，背景仅写增量与约束。

权限启动时固定，无法从内部扩大；需审批操作会被自动拒绝，不得在 prompt 中安排提权或绕过审批。Timeline 行：用任务板时填真实 `tree` 与 `tasks` id，要求按 `team_task_get` → `team_task_update action=claim`（带 `expected_revision`）→ 执行 → `action=complete` 执行（`SKILL.md` §2）；不用任务板时整行填「无 Timeline 任务，直接完成并回报」。

## 3. 任务板 description 骨架

`team_task_create` 的 `description` 须自包含：目标、背景与输入、范围（与 `write_scopes` 一致，写工作区相对路径；无写入传 `[]`）、输出、验收标准。`subject` 为简短的结果导向短语；`blocked_by` 指向前置任务 id；对应 `subagent` prompt 用「Timeline: tree=<id>; tasks=<ids>」标明任务（id 取自返回值）。

返回要求同 prompt：最终答复或发给 root 的消息须自含结果与证据（root 仅收到最终非空文本与诊断，DSH 官方）。任务板与 prompt 的范围、验收、返回要求须一致。

## 4. 示例

### 4.1 常规子任务（`subagent`）

调用参数（按 `SKILL.md` §3 选路由后替换占位符）：

```yaml
description: "补充解析函数单元测试"   # 3–5 词，用用户当前请求的语言（工具 schema）
name: "parse-duration-tests"          # 可选；省略自动 agent-N
provider: "<provider>"
model: "<model>"
reasoning_effort: "<档位>"            # provider 与 model 须同时提供
```

按 §2 填写：目标为「为 src/utils/parse.py 的 parse_duration 补单测，确保 tests/test_parse.py 通过，为后续重构提供回归保护」；背景含仓库根 `C:\repo`、pytest、实现位于 src/utils/parse.py 第 40–80 行（先读不改）、接受 `"1h30m"`/`"45s"` 类组合时长并对非法输入抛 ValueError（已确认）；范围仅写 tests/test_parse.py，不改 src/ 与其他文件，其余照骨架；验收为 `python -m pytest tests/test_parse.py -q` 全过，新增 ≥ 6 个用例覆盖空串、非法单位、秒/分/时组合与超大数值；Timeline 与工作区约定照骨架。`subagent_fork` 同骨架，但继承本对话、不能选路由，不传 `provider`/`model`/`reasoning_effort`。

### 4.2 任务板变体

改为复核任务：目标为对照 `docs/migration-spec.md` 逐条检查 `scripts/migrate.py` 重复执行是否幂等，每条结论须有命令输出或代码位置；背景补规格、实现、测试位置；范围仅写 `.tmp/migrate-review/`（只读源码/测试/规格）；输出报告至 `.tmp/migrate-review/report.md`，最终答复给结论、证据与未解决项；验收逐条列通过/未通过，每问题附路径:行与复现命令，跳过风格类问题，未发现问题也须说明未覆盖范围；最终答复用四段结构（结论 / 问题清单（路径:行）/ 验证方式与结果 / 未解决问题）。

先 `team_task_create`：`subject` 结果导向，`description` 按 §3 编写并含自包含验收，`write_scopes: [".tmp/migrate-review/"]`、`blocked_by: []`；prompt 的 Timeline 行改为 `Timeline: tree=<id>; tasks=<ids>`，工作区约定改为 `.tmp/migrate-review/`。子智能体按 `team_task_get` → `team_task_update action=claim`（带 `expected_revision`）→ 执行 → `action=complete`：自检后 `complete` 并回传证据；root 逐个 `team_task_get` 复核 diff/测试，不合格 `reopen` 并经 `send_message` 要求修改，合格才接受（`SKILL.md` §5）。

## 5. 反例

1. “帮我看看这个仓库，有问题告诉我。”——缺目标、输出格式与验收标准，无法核对，易得泛泛答复。
2. 已确认的决策、路径或失败日志只留本对话，要求子智能体自行摸索或猜测——它看不到本对话。
3. 仅写“不要改别的文件”，未给允许写入路径，也未要求 diff 与命令输出为证。
4. 让子智能体自行申请提权、绕过审批或再派遣——权限启动时固定，需审批操作会被自动拒绝。
5. 复核未说明依据（SPEC/验收标准）与排除项（如风格），或仅要求回复“已完成”而不附证据与未解决项。
