---
name: smilei-reconnection-postprocess
description: Smilei 2D 磁场重联数据后处理与作图：先读 namelist 核对常数/物种/矩/网格，复用本地 Python 仓库的读帧、x–z 图、重联率函数，并沿用 rainbow2 色图、字号与布局等绘图风格；驱动脚本置于任务目录，同一脚本直接生成 PDF 与 PNG，交付 HANDOVER。当用户要求「画/后处理 Smilei 重联 2D 图、重联率曲线」「换帧/换量/改范围」「新增重联物理量」或提到 D:/Data 下的 Fields0.h5、ParticleBinning 时使用。
metadata:
  version: "1.13"
  updated: "2026-12-21"
---

# Smilei 2D 重联后处理

## 0. 硬约束
- **先核对 namelist**：读取数据目录 namelist，按 §1 与 `references/namelist.md` 逐项核对；不符即停，报告字段/期望/实测，经用户确认后继续；不得按目录名推断算例。
- **复用零改动**：优先调用仓库 `Recon2D.py`、`rate.py`、`utils`，驱动置于任务目录；不复制映射表、`get_reconnection_data`、`reconnection_rate` 或绘图函数，不改已有 `case`。只允许回正或工作副本（§5）；复用后 `git -C C:\Users\shiha\Documents\Files\Python status --short` 须与使用前一致；非用户要求不 commit/push。
- **缓存与写入**：`D:/Data` 不写产物。唯一例外：`Smilei2D` 带矩帧在 `D:/Data/cache/smilei/` 的正常读写与 LRU（仅留 2 帧，旧 `.npz` 淘汰属预期，勿手删改）。需完全不碰缓存时传 `cacheDir=<任务目录>/cache`；`useCache=False` 仅不读、仍写回；`moments=False` 不读不写。
- **坐标与符号**：重联 `(x,y,z)` = 模拟 `(x,−z,y)`，面外分量取负（§3）；符号以 `get_reconnection_data` 为准，不一致立即停止并报告。
- **风格**：函数复用与样式均为交付条件。每驱动调用 `utils.set_colormap("rainbow2")`；2D 标量用 `rainbow2`，禁传 `cmap=` 或换色图；按图型复用 `label_adjust`、`colorbar_adjust`、`set_twinx`、`imgaussfilt`，沿用相应基线 figsize、字号、刻度、线宽、色条与时间标签（`references/style.md`）。仅数据相关参数及 `references/style.md` 列明的刻度数可调，其余常数保持基线；新图型沿用同类基线，偏离记录并报用户确认。
- **标签**：用 `r"..."` 与 `\(...\)`；不得擅自关闭 `usetex`（否则 `\(...\)` 原样显示反斜杠）；失败见 `references/troubleshooting.md`。
- **输出与核对**：PDF、PNG 须同脚本或驱动同次直接生成（PNG `dpi≈110`，均 `bbox_inches="tight"`），以 `read_image` 读同次 PNG 核对（§7）；不一致不交付。不得用 `pdftoppm` 等外部工具转换。帧索引 ≠ `data.iteration`。
- **记录**：§8 仅用于远程数据；未经实际运行或核对，不写「已复现」「一致」。

## 1. 读取并核对 namelist
- 按 `job.sh`/`slurm-*.out` 命令行或数据目录内含 `Main(` 的 `*.py`（排除 Smilei 自带 `smilei.py`）定位，按 `references/namelist.md` 的定位规则、9 项对照表与本机环境核对；不符按 §0 停止，不改已有 `case`。`Smilei2D` 从当前 `idCase` 取常数，`fileDir=` 仅换目录，不可绕过。
- **Ψ 为节点量**：`Psi`、`data.xN/yN` 形状 `(nx+1, ny+1)`，`data.x/y` 形状 `(nx, ny)`；Ψ 等值线用 `xN/yN`；`point=(i,j)` 为节点索引，合法 `0..nx`、`0..ny`（默认 `(nx//2, ny//2)`），不得混用格心数组；格心 Ψ 取相邻四节点均值。

## 2. 单帧 2D 图与重联率
- 单帧 `Recon2D.py`：改 `__main__` 的帧、量名、坐标范围、色标范围与输出路径（帧索引可负；量名取 `get_reconnection_data` 的 `case`，见 §4）。坐标范围依该帧 `data.xAx`/`data.yAx` 跨度，色标范围依数据极值或分位数；默认范围与色标来自另一算例，常数不符或换物理量时套用会失真甚至单色。样式按 `references/style.md` 单帧基线，色图固定 `rainbow2`，只换数据相关参数。
- 重联率 `rate.py`：改 `__main__` 的帧步长、重联点、范围与输出路径；仅换点、范围或帧步长无需新代码。Ψ 与速率轴范围依 `reconnection_rate` 返回值，默认 0–0.8 来自另一算例，不得直接套用；时间轴依 `data.t` 实际范围；`point` 见 §1。帧条件、返回值与 `dΨ/dt` 归一化口径以 `rate.py` docstring 与实现为准；率图用 `moments=False`，缓存见 §0。带矩帧须读全部 binning 文件，首次较慢，留足超时；`moments=False` 的率图不受影响。样式按 `references/style.md` 重联率基线，保留蓝/红双轴、线宽、字号与内向刻度。
- 运行：在原仓库根设 `$S = "C:\Users\shiha\Documents\Files\Python\scripts"`，执行 `python "$S\Recon2D.py"` 或 `python "$S\rate.py"`；工作副本执行副本脚本（§5）。`fig.savefig` 以绝对路径写 `HANDOVER/<topic>/` 或 `.tmp/<task-slug>/`（§6）；同次直接出 PDF、PNG 并按 §0 读图核对。
- 汇报：输出路径、帧索引与 `data.iteration`、`quantity`、坐标与色标范围、样式基线及偏离、仓库处理（§5）。

## 3. 坐标变换与符号
- 重联 `(x,y,z)` = 模拟 `(x,−z,y)`；R 系分量 `(V_x,V_y,V_z)_R = (V_x,−V_z,V_y)_S`。作图横轴 `data.x`、纵轴 `data.y`，数组不翻转、不转置；负号仅加在面外分量取值（如 `−B_z^S→B_y^R`、`−E_z^S→E_y^R`、`−J_z^S→J_y^R`）。轴标 `\(x/d_\mathrm{i}\)`、`\(z/d_\mathrm{i}\)`，纵轴不标 y。
- 基矢推导、分量变换规则与 `input.py` 的 `vz` 约定见 `references/coordinates.md`；符号以 `get_reconnection_data` 为准，不符按 §0 停止报告。

## 4. 物理量、归一化与标签
- 量名与取值唯一依据为仓库 `get_reconnection_data` 的 `case`（持续新增，不列清单）。列出现有量：`Select-String -Path "$S\Recon2D.py" -Pattern 'case "'`（`$S` 见 §2），或以 `ast` 解析 `match quantity` 的 `case`。按 §3 取 `data` 分量；派生量先调 `calc_*`；返回值统一经 `imgaussfilt` 出口，分支内不重复滤波。
- **归一化**：`data` 为无量纲量；单位以 `utils/constant.py` 文件头与仓库 README「归一化」为准，派生量定义以仓库实现为准；画图前核对本次 `data` 单位。
- **标签**：以 `strBar` 原文为准；粒子、Alfvén、Boltzmann 下标用正体 `\mathrm{}`，坐标与流动指标用斜体；矢量用 `\bm{}`（无箭头），时间写 `\Omega_\mathrm{i}t`；`Te/Ti`、`J·E` 不写分母，不得自造。用 `r"..."` 与 `\(...\)`；细则与 `data.Bg`/`dBy` 说明见 `references/labels.md`。

## 5. 零改动扩展：回正 / 工作副本
- **决策**：仅改 `__main__` 参数 → 回正 + patch；需改 `constant.py`/`smilei.py`/`get_reconnection_data` 或新增脚本 → 工作副本。**默认回正，仅用户明确要求时保留**；两者均不保留原仓库改动，处理写入交接（§6）。
- **回正**：出图后立即 `git checkout -- <文件>`；未跟踪新文件删除或移入交付目录。需保留先 `git diff > <交付目录>/repo-changes.patch`（或写入交接），是否纳入版本控制由用户决定。
- **工作副本**：复制清单、`sys.path.insert` 样板、导入自证（`utils.__file__`、`constant.idCase`）与新增步骤见 `references/workcopy.md`。副本须原样含 `colormap/`（含 `rainbow2.npy`），否则 `set_colormap` 无法加载。

## 6. 交付与交接
- 遵循工作区 `HANDOVER` 约定：`HANDOVER/<topic>.md` + 同名 `HANDOVER/<topic>/`（图片/PDF、数据、驱动或工作副本、README、`repo-changes.patch` 等）；草稿与工作副本放 `.tmp/<task-slug>/`，结束后清理；用户另有指定从其指定。`D:/Data` 限制见 §0。
- 交接须含：数据目录与 namelist、`idCase`/常数（含新增 `case` 及在副本或 patch 中的位置）、物种/矩/网格核对结果、帧索引与 `data.iteration`、量名与单位、坐标与色标范围、样式基线（`references/style.md`）及偏离、脚本与复现命令、产物清单、仓库处理（回正 + patch，或工作副本及 `utils.__file__` 自证）、未决项与下一步。
- 交付文件名用量名与 `data.iteration`（如 `Jy_00200000.pdf`），不用裸帧索引；临时产物不留仓库 `output/`。

## 7. 交付前验证
- **读图**：以 `read_image` 读同次直接生成的 PNG，按 `references/checklist.md` 核对轴标、色标、色图（`rainbow2` 色序）、等值线、时间标签、刻度与版式；不一致不交付。PNG 仅作核对与预览，交付用矢量 PDF（§0）。
- 确认 namelist 已逐项核对，`idCase`/`fileDir`/`cacheDir` 与数据一致（工作副本核对副本）；新增 `case` 已入交接。
- 核对 §0 的外部仓库 `git status --short` 基线、回正或 patch 与未 commit/push；未经实际运行或核对，不写「已复现」「一致」。
- **契约测试**：修改 `get_reconnection_data` 的 `case`/`strBar`、`smilei.py` 接口或 `utils.set_colormap` 后，在技能仓库根运行 `python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"`。默认核对原仓库；工作副本改 `utils/`/`scripts/` 时设 `SMILEI_REPO=<副本根>`（直接含 `utils/`、`scripts/`，非上级）；POSIX/PowerShell 写法、清理与跳过条件见 `references/testing.md`。
- **标签与样式口径**：除 `case _:` 外，每个 `case` 恰好赋一次 `strBar`（`\(...\)` 字符串常量，约定 `r"..."`）；测试同时检查仓库接口与 `rainbow2` 默认色图行为。标签细则见 `references/labels.md`，完整范围见 `references/testing.md`。

## 8. 远程数据（服务器路径，详见 `references/server.md`）
- Python 环境用于科学数据分析，通常在登录或测试节点运行；任务重时先征得用户同意，再排队用计算节点。
- 原始数据只读；派生数据仅写 `~/dsh-work/<task>/`；不得擅自 `sbatch`/`scancel`；不将大型 HDF5 下载到本地；SSH 用 `ssh-remote-ops`。
- 提取、完整后处理、依赖替换、`cacheDir` 与无 LaTeX 预览见 `references/server.md`；远端预览 PNG 不属交付件，不纳入风格一致性判定。

## 9. 故障排查
- `field diagnostic not found`、binning/物种名缺失、`usetex` 失败、`reconnection_rate` 的 `ValueError`、色图加载失败或 `cmap` 名称错误见 `references/troubleshooting.md`。
