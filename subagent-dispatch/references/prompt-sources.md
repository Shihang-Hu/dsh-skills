# 派遣 prompt 原则的来源

从 `references/prompt-template.md` §1 移出的研究出处与原审计摘要，供审计或信任评估时查阅，不参与日常 prompt 组装。以下 URL 均为原审计实际 `web_fetch` 成功（HTTP 200）的页面；要点以抓取到的正文为准，`web_search` 摘要仅用于查找链接。

- https://code.claude.com/docs/en/sub-agents — Claude Code Docs《Create and use specialized AI subagents in Claude Code…》：非 fork 子智能体从隔离的上下文窗口开始，看不到对话历史、已用技能与已读文件；description 决定何时委派且应简短；fork 继承父对话。（原文陈述）
- https://code.claude.com/docs/en/best-practices — Claude Code Docs《Best practices for Claude Code》：prompt 要具体（点名文件、描述症状、说清修复标准）；要求提供命令与输出作为证据；审查子智能体对照 SPEC 且跳过风格问题；子智能体适合并行、隔离噪声与独立复核，但会额外消耗 token。（原文陈述）
- https://code.visualstudio.com/docs/copilot/customization/custom-agents — VS Code Docs《Custom agents in VS Code》：给具体决策与有用结果而不是人设；输出要带文件与行号；明确说“指令指导模型但不保证遵守，仅靠‘不要编辑’不是权限边界”。（原文陈述）
- https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-custom-agents — GitHub Docs《Custom agents》：子智能体是在独立上下文窗口中做委派工作的 agent，独立任务可并行，中间细节不进入主对话。（原文陈述）
- https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus — Manus《AI代理的上下文工程：构建Manus的经验教训》：把文件系统当外部记忆、压缩保持可恢复；用复述 todo 把目标拉回注意力；保留错误上下文；警惕少样本惯性。（原文陈述）
- https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small — Claude Cookbook《Orchestrator pattern: big models for planning, small models for execution》：worker prompt 要求具体答案与 URL/引文证据，找不到定论要说明实际找到什么与仍不确定什么；拆成更多更窄的 brief 反而增加账单；验证标准只覆盖写进去的内容；orchestrator 只知道你告诉它的 worker 行为。（原文陈述）

原审计的逐条归因（原文陈述 + 推断 / 经验判断）：原则 1、6、10 主要取自 best-practices；原则 2 取自 sub-agents、best-practices、GitHub Docs 与 DSH 官方 `dsh-tool-subagent/README.md`；原则 3 取自 Claude Cookbook；原则 4 取自 DSH 官方 `dsh-subagent/README.md` 与 VS Code Docs；原则 5 取自 best-practices、VS Code Docs 与 Claude Cookbook；原则 7 取自 DSH 官方 `dsh-subagent/README.md`；原则 8、9 取自 Manus 与 Claude Cookbook。DSH 官方依据以安装版包文档为准；本页与 `references/teams.md` 同属按需读取的研究/事实备份。
