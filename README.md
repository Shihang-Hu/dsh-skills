# dsh-skills

[![skills-check](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)

个人 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) 技能集合；每个子目录为一个可独立加载的 skill。

## 技能

- [paper-translation](paper-translation/SKILL.md)：论文、书籍章节等译为中文 Markdown 并独立校验。
- [ssh-remote-ops](ssh-remote-ops/SKILL.md)：SSH 操作远程 Linux（常驻会话、保活、传输与排障）。
- [zotero-meta-calibrate](zotero-meta-calibrate/SKILL.md)：Zotero 元数据校准、取证提案与版本锁回写。
- [smilei-reconnection-postprocess](smilei-reconnection-postprocess/SKILL.md)：Smilei 2D 磁场重联后处理与作图。
- [subagent-dispatch](subagent-dispatch/SKILL.md)：子智能体或 Agent Teams 派遣（路由、prompt 模板、等待与复核）。

## 使用

仓库根目录即 `~/.dsh/skills`：

```powershell
git clone git@github.com:Shihang-Hu/dsh-skills.git "$env:USERPROFILE\.dsh\skills"
```

已有其他技能时仅复制所需子目录；用法、约束与排障见各 `SKILL.md`。

DSH 仅扫描根一层：子目录取 `SKILL.md`，根下 `*.md` 同作候选（本 `README.md` 缺 frontmatter，被忽略），不支持递归发现。会话目录仅显示 `name` 与 `description`（`whenToUse`/`metadata` 不参与）；触发条件写入 `description`，折叠空白后按 500 字符截断（`catalogDescriptionMaxLength` 默认值）；`/技能名` 仅对用户消息生效。`SKILL.md` 相对路径以技能目录为基准。`LOCAL_MODELS.md`、`LOCAL_HOSTS.md` 不入库，已在 `.gitignore` 忽略。

## 新增技能

目录名即技能名（kebab-case），至少含 `SKILL.md`；脚本置 `scripts/`，单测名 `test_*.py`：

```markdown
---
name: my-skill
description: 一句话说明能力与触发条件（≤500 字符）。
metadata:
  version: "1.0"
  updated: "2026-12-05"
---
```

正文先写硬约束，完整示例见 `subagent-dispatch/SKILL.md`。`version` 与 `updated`（YYYY-MM-DD）随内容更新；用 `scripts/<文件>` 引用脚本；非 `test_*.py` 的 `.py` 须被 `SKILL.md` 提及或被其他脚本 import，否则自检报疑似未使用脚本；含脚本的新技能须有 `test_*.py`；同步 README 列表并运行 `python tools/check_skills.py --tests`。

## 自检

只读自检，仅用标准库：

```powershell
python tools/check_skills.py                          # 结构校验（快）
python tools/check_skills.py --tests                  # 结构 + 有脚本技能的单测
python -m unittest discover -s tools -p "test_*.py"   # 自检脚本单测
python -m unittest discover -s <技能目录>/scripts -p "test_*.py"   # 可选：单个技能
```

校验项见 `python tools/check_skills.py --help`。原按 DSH 0.2.2-rc.5 核对；当前 0.3.0-rc.3 于 2026-12-17 通过门禁，未逐项复核。要点：frontmatter、脚本/引用存在、README 覆盖、脚本测试。

`--tests` 运行各技能 `scripts/test_*.py`：有脚本须有覆盖测试且至少 1 个非跳过用例通过，纯文档技能免测。全程本地运行、不联网、不建 SSH/Zotero 连接；`ssh-remote-ops` 口令助手用例需 `sh`（Windows 用 Git for Windows 自带 bash，缺失则跳过）；需 Pillow/numpy。单个技能运行时将 `<技能目录>` 换为对应目录名。

CI：push `main`、PR 与手动触发（Actions Run workflow 或 `gh workflow run skills-check`）；同 PR 新提交取消旧运行。矩阵见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)：Ubuntu/Windows × Python 3.11/3.12/3.14；全量 `--tests` 仅 Ubuntu 3.11 与 Windows 3.14 运行，其余仅结构门禁与 tools 自测。CI 以 `--skip-tests smilei-reconnection-postprocess` 跳过依赖本机外部 Python 仓库的契约测试；本地不跳过，仓库缺失按「全部跳过」判失败。记录见 [Actions](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)。

可选提交前自检（仅当前克隆）：

```powershell
git config core.hooksPath .githooks   # 启用（git commit --no-verify 可跳过单次）
git config --unset core.hooksPath     # 停用
```

## 环境

全库 Python 3.11+（3.9/3.10 已 EOL），语法下限由门禁保证；`--tests` 需 Pillow/numpy。依赖与授权见各 `SKILL.md`：`paper-translation` 工具链；`zotero-meta-calibrate` 授权；`ssh-remote-ops` 口令助手及平台边界；`smilei-reconnection-postprocess` 本机仓库；`subagent-dispatch` 不入库的 `LOCAL_MODELS.md`。

## 许可

[MIT](LICENSE)，Copyright (c) 2026 Shihang Hu。
