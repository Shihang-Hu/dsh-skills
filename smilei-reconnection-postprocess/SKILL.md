---
name: smilei-reconnection-postprocess
description: Smilei 2D 磁场重联数据后处理与作图：先读 namelist 核对常数/物种/矩/网格，复用本地 Python 仓库的读帧、x–z 图、重联率与 rainbow2 风格，可在任务目录写驱动；同脚本直出 PDF+PNG，交付 HANDOVER。当用户要求「画/后处理 Smilei 重联 2D 图、重联率曲线」「换帧/换量/改范围」「新增重联物理量」或提到 D:/Data 下的 Fields0.h5、ParticleBinning 时使用。
metadata:
  version: "1.7"
  updated: "2026-12-17"
---

# Smilei 2D 重联后处理（复用零改动，先核 namelist）

## 0. 硬约束（唯一完整规则源）
- **先核 namelist、不符即停**：第一步从数据目录读 namelist，按 §1 与 `references/namelist.md` 逐项核对；不符立即停下向用户报告差异（字段/期望/实测），经确认后才继续；不按目录名猜算例。
- **不改已有 case、复用零改动**：优先调用仓库 `Recon2D.py`、`rate.py`、`utils`，驱动可放任务目录；禁止复制映射表、`get_reconnection_data`、`reconnection_rate` 或绘图函数，不改已有 `case` 硬套数据。只许回正或工作副本（§5）；复用后 `git -C C:\Users\shiha\Documents\Files\Python status --short` 必须与使用前一致；不 commit/push，除非用户要求。
- **缓存与写入边界**：`D:/Data` 不写产物；帧缓存 `D:/Data/cache/smilei/` 的唯一例外是 `Smilei2D` 带矩帧的正常读写与 LRU（只留 2 帧、旧 `.npz` 淘汰属预期，只禁止手动删改），要完全不碰就传 `cacheDir=<任务目录>/cache`。`useCache=False` 只是不读、仍写回；`moments=False` 不读不写。
- **坐标与风格**：重联 `(x,y,z)` = 模拟 `(x,−z,y)`，面外分量取值加负号（§3）；符号以 `get_reconnection_data` 为准，与推导不一致立即停下报告。`utils.set_colormap("rainbow2")`、`label_adjust`、`colorbar_adjust`、`set_twinx`、`imgaussfilt` 与脚本字号/figsize 原样沿用。
- **标签与 LaTeX**：标签写 `r"..."` 原始串，定界沿用 `\(...\)`；不擅自关闭 `usetex`（关闭会把 `\(...\)` 原样显示成反斜杠字面；失败处理见 `references/troubleshooting.md`）。
- **输出与核对**：PDF 与 PNG 必须由同一脚本/驱动同一次运行直出（`dpi≈110`，均 `bbox_inches="tight"`），用 `read_image` 读 PNG 核对（§7），不一致不得交付；不再用 `pdftoppm` 等外部工具转换。帧索引 ≠ `data.iteration`，不得混用。
- **服务与记录**：仅远程数据适用 §8；未经运行或核对，不写「已复现」「一致」。

## 1. 第一步：读 namelist 并核对
- **第一步先核 namelist**：从 `job.sh`/`slurm-*.out` 命令行或数据目录含 `Main(` 的 `*.py` 定位（排除 Smilei 自带 `smilei.py`），按 `references/namelist.md` 的定位规则、9 项对照表及本机环境说明逐项核对；不符按 §0 停下报告，绝不改已有 `case`。`Smilei2D` 从当前 `idCase` 取常数，`fileDir=` 只换目录、绕不过常数。
- **Ψ 是节点量**：`Psi` 与 `data.xN/yN` 为 `(nx+1, ny+1)`，`data.x/y` 为 `(nx, ny)` 格心量；画 Ψ 等值线用 `xN/yN`，重联点 `point=(i,j)` 按节点索引，合法 `0..nx`、`0..ny`（默认 `(nx//2, ny//2)`），不要与格心数组混用；格心 Ψ 取相邻四节点平均。

## 2. 单帧 2D 图与重联率
- 单帧 `Recon2D.py`：改 `__main__` 的帧/量/坐标与色标范围/输出路径（帧索引可为负；量名取 `get_reconnection_data` 的 `case`，见 §4）。坐标范围按该帧 `data.xAx`/`data.yAx` 跨度、色标按数据极值/分位数核对后定；默认范围/色标来自另一算例，常数不匹配或换量时照抄会失真甚至单色。
- 重联率 `rate.py`：改 `__main__` 的帧步长/重联点/范围/输出路径；只换点/范围/帧步长不用新写代码。Ψ 与速率轴范围按 `reconnection_rate` 返回值定，默认 0–0.8 来自另一算例，照抄会失真；时间轴按 `data.t` 实际范围；`point` 合法范围见 §1。帧条件、返回值与 `dΨ/dt` 归一化口径以 `rate.py` docstring 与实现为准；率图 `moments=False`（缓存边界见 §0）。带矩帧要读全部 binning 文件，首次较慢，给足超时；`moments=False` 的率图不涉及。
- 运行：原仓库根下设 `$S = "C:\Users\shiha\Documents\Files\Python\scripts"`，运行 `python "$S\Recon2D.py"` 或 `python "$S\rate.py"`；工作副本运行副本脚本（§5）。`fig.savefig` 用绝对路径写入交付目录 `HANDOVER/<topic>/` 或临时目录 `.tmp/<task-slug>/`（§6）；同次直出 PDF+PNG 与读图按 §0。
- 汇报：输出路径、帧索引与 `data.iteration`（二者不同）、`quantity`、坐标与色标范围、仓库处理方式（§5）。

## 3. 坐标变换与符号（严格）
- 重联 `(x,y,z)` = 模拟 `(x,−z,y)`；同一矢量 R 系分量为 `(V_x,V_y,V_z)_R = (V_x,−V_z,V_y)_S`。作图横轴 `data.x`、纵轴 `data.y`，数组不翻转、不转置；负号只加在面外分量取值上（如 `−B_z^S→B_y^R`、`−E_z^S→E_y^R`、`−J_z^S→J_y^R`）。轴标 `\(x/d_\mathrm{i}\)`、`\(z/d_\mathrm{i}\)`，纵轴不标 y。
- 基矢推导、极矢量/轴矢量与标量规则、全部分量恒等式及 `input.py` 的 `vz` 约定见 `references/coordinates.md`。符号以 `get_reconnection_data` 为准；与推导不一致时按 §0 停下报告。

## 4. 物理量、归一化与标签
- 量名与取值以仓库 `get_reconnection_data` 的 `case` 为唯一依据（持续新增，不列清单）。列出现有量：`Select-String -Path "$S\Recon2D.py" -Pattern 'case "'`（`$S` 见 §2），或用 `ast` 解析 `match quantity` 的 `case`。取值按 §3 从 `data` 取分量；派生量先调 `calc_*`；返回值统一经 `imgaussfilt` 出口，分支内不重复滤波。
- **归一化**：`data` 均为无量纲量；归一化单位以 `utils/constant.py` 文件头与仓库 README「归一化」为准，派生量定义以仓库实现为准；画图前确认本次 `data` 的单位。
- **标签**：以 `strBar` 原文为准；粒子/Alfvén/Boltzmann 下标正体（`\mathrm{}`）、坐标与流动指标斜体；矢量 `\bm{}`（无箭头）、时间 `\Omega_\mathrm{i}t`；`Te/Ti`、`J·E` 不写分母，勿自造标签。写 `r"..."` 原始串、用 `\(...\)` 定界（§0）；字体细则、示例、`data.Bg`/`dBy` 说明见 `references/labels.md`。

## 5. 零改动扩展：回正 / 工作副本
- **决策**：只改 `__main__` 参数 → 回正 + patch；需要改 `constant.py`/`smilei.py`/`get_reconnection_data` 或加脚本 → 工作副本。**默认回正，用户明说要留才留**；两法都不留原仓库改动，处理方式写入交接（§6）。
- **回正**：出图后立即 `git checkout -- <文件>`；未跟踪新增文件删除或移入交付，有保留价值先留 `git diff > <交付目录>/repo-changes.patch`（或贴进交接），是否落库由用户决定。
- **工作副本**：复制清单、`sys.path.insert` 样板、导入自证（`utils.__file__`、`constant.idCase`）及新增 `case`/新物理量/新图型步骤见 `references/workcopy.md`。

## 6. 交付与交接
- 按工作区 `HANDOVER` 约定：`HANDOVER/<topic>.md` + 同名 `HANDOVER/<topic>/` 目录（图片/PDF、数据、驱动或工作副本、README、`repo-changes.patch` 等）；临时草稿/工作副本放 `.tmp/<task-slug>/`，结束清理；用户另指定则从指定。`D:/Data` 的写入限制见 §0。
- 交接必含：数据目录与 namelist、`idCase`/常数（含新增 case 及在副本/patch 中的位置）、物种/矩/网格核对结果、帧索引与 `data.iteration`、量名与单位、坐标与色标范围、脚本与复现命令、产物清单、仓库处理（回正+patch，或工作副本及 `utils.__file__` 自证）、未决项与下一步。
- 交付文件名用量名 + `data.iteration`（如 `Jy_00200000.pdf`），不用裸帧索引；临时产物不留仓库 `output/`。

## 7. 交付前验证
- **读图**：必须用 `read_image` 读同次直出的 PNG，按 `references/checklist.md` 核对轴标、色标、等值线、时间标签与刻度；不一致不得交付。PNG 只作核对/预览，交付用矢量 PDF（见 §0）。
- 确认 namelist 逐项核对过、`idCase`/`fileDir`/`cacheDir` 与数据一致（工作副本看副本）；新增 case 已记录在交接文档。
- 按 §0 核对外部仓库的 `git status --short` 基线、回正/patch 与未 commit/push；未经运行或核对，不在交接文档写「已复现」「一致」。
- **契约测试**：改过 `get_reconnection_data` 的 `case`/`strBar` 或 `smilei.py` 接口后，在技能仓库根运行 `python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"`。默认核对原仓库；用工作副本改过 `utils/`/`scripts/` 时设 `SMILEI_REPO=<副本根>` 指向副本（直接含 `utils/`、`scripts/` 的那一层，不是上级）；POSIX/PowerShell 写法、清理与跳过条件见 `references/testing.md`。
- **标签测试口径**：除 `case _:` 兜底外，每个 `case` 恰好赋一次 `strBar`（`\(...\)` 字符串常量，约定 `r"..."`）；测试还检查仓库接口，细则见 `references/labels.md`。

## 8. 远程数据（仅服务器路径需要，详见 `references/server.md`）
- 原始数据只读；派生只写 `~/dsh-work/<task>/`；登录节点只跑 `nice -n 10` 单进程轻量只读 Python；不擅自 `sbatch`/`scancel`，要用计算节点先征得用户同意；不把大 HDF5 拉回本地；带全部 binning 文件的带矩帧不在登录节点跑，或只用 `moments=False` 的场量。SSH 走 `ssh-remote-ops`。
- 轻量提取/完整后处理两档、依赖替换、`cacheDir` 与无 LaTeX 预览见 `references/server.md`。

## 9. 故障排查
- `field diagnostic not found`、binning/物种名缺失、`usetex` 失败、`reconnection_rate` 的 `ValueError` 等故障映射见 `references/troubleshooting.md`。
