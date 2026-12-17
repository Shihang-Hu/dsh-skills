# dsh-skills

[![skills-check](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)

个人 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) 技能集合。每个子目录是一个可独立加载的 skill。

## 技能

- [paper-translation](paper-translation/SKILL.md)：论文、书籍章节等翻译为中文 Markdown 与独立校验。
- [ssh-remote-ops](ssh-remote-ops/SKILL.md)：通过 SSH 操作远程 Linux 服务器（常驻会话、保活、传输与排障）。
- [zotero-meta-calibrate](zotero-meta-calibrate/SKILL.md)：Zotero 文献元数据校准、取证提案与版本锁回写。
- [smilei-reconnection-postprocess](smilei-reconnection-postprocess/SKILL.md)：Smilei 2D 磁场重联数据后处理与作图。
- [subagent-dispatch](subagent-dispatch/SKILL.md)：派遣子智能体或 Agent Teams（路由、prompt 模板、等待与复核）。

## 使用

仓库根目录可直接作为 DSH 的 `~/.dsh/skills` 使用：

```powershell
git clone git@github.com:Shihang-Hu/dsh-skills.git "$env:USERPROFILE\.dsh\skills"
```

若该目录已有其他技能，把需要的子目录复制进去即可。各技能的详细用法、约束与故障排查见其 `SKILL.md`。

DSH 只扫技能根的一层：每个子目录取其 `SKILL.md`，根下平铺的 `*.md` 也作为技能候选（因此本 `README.md` 会被扫描一次并因缺 frontmatter 自动忽略，属预期）；`**/SKILL.md` 递归发现不支持。会话目录只渲染技能的 `name` 与 `description`（`whenToUse`/`metadata` 不参与目录），所以触发条件都写进 `description`；发 `/技能名` 也可直接调用（仅用户消息生效）。`description` 先折叠空白，再按 500 字符截断（DSH 的 `catalogDescriptionMaxLength` 默认值，可配置）。

技能内的脚本、`references/` 等资源按需读取：`SKILL.md` 中的相对路径以技能目录为基准。本机清单（`LOCAL_MODELS.md`、`LOCAL_HOSTS.md`）不入库，已在 `.gitignore` 中忽略。

## 新增技能

目录名即技能名（kebab-case），目录内至少 `SKILL.md`；脚本放 `scripts/`，单测命名为 `test_*.py`：

```markdown
---
name: my-skill
description: 一句话说明能力与触发条件（写在这里，≤500 字符）。
metadata:
  version: "1.0"
  updated: "2026-12-05"
---
```

正文先写硬约束；完整示例见 `subagent-dispatch/SKILL.md`。约定：`version` 与 `updated`（YYYY-MM-DD）随内容更新；`SKILL.md` 里以 `scripts/<文件>` 引用脚本，脚本要么被引用、要么被其他脚本 import（否则自检报死脚本）；有脚本的新技能须带 `test_*.py`；改完在 README 技能列表补一条，并跑 `python tools/check_skills.py --tests`。

## 自检

仓库根自带只读自检脚本（仅用标准库）：

```powershell
python tools/check_skills.py                          # 结构校验（快）
python tools/check_skills.py --tests                  # 结构 + 有脚本技能的单测
python -m unittest discover -s tools -p "test_*.py"   # 自检脚本自身的单测
python -m unittest discover -s <技能目录>/scripts -p "test_*.py"   # 可选：只跑某个技能
```

校验项见 `python tools/check_skills.py --help`（原按 DSH 0.2.2-rc.5 源码核对；当前安装版 DSH 0.3.0-rc.3（2026-12-17 门禁通过），未重新逐项核对）。要点：frontmatter 必填 / 500 截断、脚本与引用存在、README 覆盖、有脚本的技能须有非跳过测试。

`--tests` 自动发现全部技能并运行各自的 `scripts/test_*.py`：有脚本的技能必须有覆盖它的 `test_*.py` 且至少 1 个非跳过测试通过；纯文档技能免测。纯本地，不联网、不建立 SSH/Zotero 连接；`ssh-remote-ops` 里口令助手脚本的用例需要 `sh`，Windows 自动用 Git for Windows 自带 bash，没有则跳过；`--tests` 需已装 Pillow/numpy。只跑单个技能时把 `<技能目录>` 换为对应目录名。

CI 在 push 到 `main`、Pull request 与手动触发时运行（Actions 页 Run workflow，或 `gh workflow run skills-check`）；同一 PR 的新提交会取消尚未跑完的旧运行。矩阵与各格任务见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)：Ubuntu / Windows × Python 3.11 / 3.12 / 3.14；全量 `--tests` 只在 Ubuntu 3.11 与 Windows 3.14 运行，其余组合不装依赖，只跑结构门禁与 tools 自测。CI 用 `--skip-tests smilei-reconnection-postprocess` 跳过依赖本机外部 Python 仓库的契约测试（runner 上没有该仓库）；本地 `--tests` 不跳过它，外部仓库缺失时按「全部跳过」判失败。运行记录见 [Actions](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)。

可选：让本地 commit 前也跑一遍结构自检（一次性配置，只作用于当前克隆）：

```powershell
git config core.hooksPath .githooks   # 启用（git commit --no-verify 可跳过单次）
git config --unset core.hooksPath     # 停用
```

## 环境

- 全库基线：Python 3.11+（语法下限由自检门禁；3.9/3.10 已 EOL，不再支持）；`--tests` 需 Pillow/numpy。
- `paper-translation`：依赖与可选外部工具见其 `SKILL.md`。
- `zotero-meta-calibrate`：依赖与授权要求见其 `SKILL.md`。
- `ssh-remote-ops`：依赖、口令助手与未真机实测的平台边界见其 `SKILL.md`。
- `smilei-reconnection-postprocess`：本机仓库路径与依赖见其 `SKILL.md`。
- `subagent-dispatch`：`LOCAL_MODELS.md`（不入库）的创建、模型路由清单与依赖见其 `SKILL.md`。

## 许可

本项目采用 [MIT](LICENSE) 许可，Copyright (c) 2026 Shihang Hu。
