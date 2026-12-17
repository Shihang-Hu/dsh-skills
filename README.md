# dsh-skills

[![skills-check](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)

个人 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) 技能集合。每个子目录是一个可独立加载的 skill。

## 技能

| 技能 | 说明 |
|---|---|
| [paper-translation](paper-translation/SKILL.md) | 把论文、书籍章节等文档（多为 PDF）翻译为中文 Markdown：文本抽取、页码映射、公式/图注复原、图件裁取、译注规范与独立校验。 |
| [ssh-remote-ops](ssh-remote-ops/SKILL.md) | 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证，后者用 GUI 口令助手在独立窗口认证）、侧边栏常驻会话（命令都走会话、用户接管优先交还、交还不了可重开、断线自动重连）、非交互安全执行、tmux 长任务、文件传输、端口转发与故障排查。 |
| [zotero-meta-calibrate](zotero-meta-calibrate/SKILL.md) | 校准 Zotero 文献元数据：导出结构化快照 → 联网/PDF 取证与提案 → 版本锁写回，并做 citekey 保护与 Better BibTeX 渲染校验。 |
| [smilei-reconnection-postprocess](smilei-reconnection-postprocess/SKILL.md) | Smilei 2D 磁场重联模拟数据的后处理与作图：先核数据目录 namelist，再复用本机 Files\Python 仓库（Smilei2D 读帧、Recon2D.py 的 x–z 重联平面 2D 图、rate.py 重联率，rainbow2 风格），复用后仓库零改动（改后回正或工作副本），同脚本直出 PDF 与 PNG，服务器端按轻量/完整两档处理，交付 ./HANDOVER/<topic>.md + ./HANDOVER/<topic>/。 |
| [subagent-dispatch](subagent-dispatch/SKILL.md) | 派遣子智能体或智能体团队：先读本地模型清单并用 `list_subagent_models` 核对路由，默认路由与本机约定见 `LOCAL_MODELS.md`（不入库），按用户指定或任务特点选模型 / effort，按需求决定是否用 Agent Teams 任务板；含自包含 prompt 模板与等待 / 复核规则。 |

## 使用

仓库根目录可直接作为 DSH 的 `~/.dsh/skills` 使用：

```powershell
git clone git@github.com:Shihang-Hu/dsh-skills.git "$env:USERPROFILE\.dsh\skills"
```

若该目录已有其他技能，把需要的子目录复制进去即可。各技能的详细用法、约束与故障排查见其 `SKILL.md`。

DSH 只扫技能根的一层：每个子目录取其 `SKILL.md`，根下平铺的 `*.md` 也作为技能候选（因此本 `README.md` 会被扫描一次并因缺 frontmatter 自动忽略，属预期）；`**/SKILL.md` 递归发现不支持。会话目录只渲染技能的 `name` 与 `description`（`whenToUse`/`metadata` 不参与目录），所以触发条件都写进 `description`；发 `/技能名` 也可直接调用（仅用户消息生效）。`description` 先折叠空白，再按 500 字符截断（DSH 的 `catalogDescriptionMaxLength` 默认值，可配置）。

技能内的脚本、`references/` 等资源按需读取：`SKILL.md` 中的相对路径以技能目录为基准。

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

# 标题

## 硬约束
- ……
```

约定：`version` 与 `updated`（YYYY-MM-DD）随内容更新；`SKILL.md` 里以 `scripts/<文件>` 引用脚本，脚本要么被引用、要么被其他脚本 import（否则自检报死脚本）；改完在 README 技能表补一行，并跑 `python tools/check_skills.py --tests`。

## 自检

仓库根自带只读自检脚本（仅用标准库）：

```powershell
python tools/check_skills.py                          # 结构校验（快）
python tools/check_skills.py --tests                  # 结构 + 各技能单测（需已装 Pillow/numpy）
python -m unittest discover -s tools -p "test_*.py"   # 自检脚本自身的单测
```

校验项（依据本机 DSH 0.2.2-rc.5 源码核对，0.2.x 通用）：

- 结构：每个技能目录有 `SKILL.md`；frontmatter 必填 `name`/`description`，`name` 为 kebab-case 且等于目录名；无 DSH 会整体忽略的旧驼峰字段，未知字段按笔误报错；正文非空。
- 元数据：`metadata` 为仓库约定，须含 `version`（数字点分，建议加引号）与 `updated`（YYYY-MM-DD）。
- 文本：`description` ≤500 字符；文本文件为无 BOM 的合法 UTF-8（`SKILL.md` 带 BOM 会让 DSH 解析不了 frontmatter）；CRLF 与 LF 均可。
- YAML 子集：只允许顶层单行标量 + `metadata` 下两空格缩进的一级映射；块标量（`|`/`>`）等自检无法核对的写法直接报错，避免「DSH 能解析、自检却漏检」。
- 脚本：`scripts/*.py` 语法可解析且不越出 README 声明的最低版本 Python 3.11；`SKILL.md` 引用的 `scripts/<文件>`（任意扩展名）必须存在；无既未提及也未被 import 的死脚本（`test_*.py` 豁免）。
- 契约：`SKILL.md` 的 `§N` 引用须有对应编号章节（`§0.N` 指 §0 第 N 条）；各脚本的 `--选项` 须在 `SKILL.md` 或其 `references/` 里说明（`argparse.SUPPRESS` 隐藏的除外）；代码块里针对某脚本的命令（包括先在正文行内或代码块里写 `$var = ".../scripts/xxx.py"` 再通过变量调用）不得使用它未定义的选项；`references/` 资源须被 `SKILL.md` 引用且存在。
- README：技能表覆盖全部技能、不链接不存在的目录。
- `--tests`：每个技能必须存在 `test_*.py`、至少收集到 1 个测试且全部通过（缺少测试文件也算失败，防止测试写坏后静默通过）。

### 自动触发

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) 在 Ubuntu 与 Windows runner 上各跑 Python 3.11/3.12/3.14 三档，全部通过才算通过：

| 行为 | 是否触发 |
|---|---|
| `git push`（任意分支，含直接推 `main`） | 是 |
| Pull request（创建/更新；fork PR 首次需维护者批准） | 是 |
| 手动触发 | 是：Actions 页 Run workflow，或 `gh workflow run skills-check` |

同一 PR/分支连续推送时，尚未跑完的旧运行会被自动取消；PR 分支上的 push 会同时命中 `push` 与 `pull_request` 两条规则，可能看到两次运行，属正常。运行记录见 [Actions](https://github.com/Shihang-Hu/dsh-skills/actions/workflows/ci.yml)。

可选：让本地 commit 前也跑一遍结构自检（一次性配置，只作用于当前克隆）：

```powershell
git config core.hooksPath .githooks   # 启用（git commit --no-verify 可跳过单次）
git config --unset core.hooksPath     # 停用
```

改动某技能脚本后，全量单测用 `python tools/check_skills.py --tests`（自动发现全部技能并运行各自的 `scripts/test_*.py`；纯本地，不联网、不建立 SSH/Zotero 连接；`ssh-remote-ops` 里口令助手脚本的用例需要 `sh`，Windows 上自动用 Git for Windows 自带的 bash，没有则跳过）。只跑单个技能时，把 `<技能目录>` 换为对应目录名：

```text
python -m unittest discover -s <技能目录>/scripts -p "test_*.py"
```

## 环境

- Python 3.11+（语法下限由自检门禁；CI 在 Ubuntu / Windows 上都实跑 3.11/3.12/3.14 的全部单测；3.9/3.10 已 EOL，不再支持）
- `paper-translation`：可选 `pdftotext`/`pdftoppm`（poppler 或 MiKTeX）与 LaTeX 环境；裁图脚本需 Pillow，`crop_book_figures.py` 另需 numpy
- `zotero-meta-calibrate`：Zotero（本机 10.0.10 验证；需开启本地 API 与写入授权）；用 BBT 校验时需安装 Better BibTeX
- `ssh-remote-ops`：系统自带 OpenSSH 客户端（`ssh`/`scp`/`sftp`）；脚本只用标准库，Windows / macOS / Linux 同一套（Windows 实测；macOS / Linux 的口令助手未真机实测，CI 只验证其参数与失败路径）；侧边栏常驻会话脚本 `scripts/keepalive_ssh.py` 在什么 shell 里都直接 `python` 跑；密码+二次验证主机先跑 `scripts/askpass_setup.py` 安装 GUI 口令助手（Windows 用系统自带 .NET Framework `csc` 编译 `askpass.exe`，无需装 SDK；macOS / Linux 安装 `askpass_gui.sh`，依赖 `osascript`（macOS 自带）或 `zenity` / `kdialog` / `yad` 之一）；主机清单放 `ssh-remote-ops/LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，内含内网信息，勿提交），首次使用可复制同目录 `LOCAL_HOSTS.example.md` 作为模板
- `smilei-reconnection-postprocess`：需要本机 `C:\Users\shiha\Documents\Files\Python` 仓库及其 `paths.pth` 环境（numpy/h5py/matplotlib/opencv、MiKTeX）；契约测试在仓库不存在时跳过。
- `subagent-dispatch`：脚本只用标准库；模型清单放 `subagent-dispatch/LOCAL_MODELS.md`（已被 `.gitignore` 忽略，记路由、配额、网络与实测表现，勿提交），首次使用复制同目录 `LOCAL_MODELS.example.md` 并用 `list_subagent_models` 实测填写；路由与 Teams 的事实依据写在 `references/` 里（按安装版 DSH 文档核对，换版本后复核）。

## 许可

本项目采用 [MIT](LICENSE) 许可，Copyright (c) 2026 Shihang Hu。
