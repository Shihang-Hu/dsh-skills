---
name: smilei-reconnection-postprocess
description: Smilei 2D 磁场重联数据后处理与作图：先读 namelist 核对常数/物种/矩/网格，复用本地 Python 仓库的读帧、x–z 图、重联率函数，并沿用 rainbow2 色图、字号与布局等绘图风格；驱动脚本置于任务目录，同一脚本直接生成 PDF 与 PNG，交付 HANDOVER。当用户要求「画/后处理 Smilei 重联 2D 图、重联率曲线」「换帧/换量/改范围」「新增重联物理量」或提到 D:/Data 下的 Fields0.h5、ParticleBinning 时使用。
metadata:
  version: "1.12"
  updated: "2026-12-20"
---

# Smilei 2D 重联后处理（复用零改动，先核对 namelist）

## 0. 硬约束
- **先核对 namelist，不符时停止**：先读取数据目录中的 namelist，按 §1 与 `references/namelist.md` 逐项核对；存在差异时立即停止操作，向用户报告差异（字段 / 期望 / 实测），经用户确认后方可继续；不得按目录名推断算例。
- **复用仓库函数且保持零改动**：优先调用仓库 `Recon2D.py`、`rate.py` 与 `utils`，驱动脚本置于任务目录；不得复制映射表、`get_reconnection_data`、`reconnection_rate` 或绘图函数，不得通过修改已有 `case` 适配数据。仅允许回正或使用工作副本（§5）；复用后 `git -C C:\Users\shiha\Documents\Files\Python status --short` 须与使用前一致；除用户要求外，不执行 commit 或 push。
- **缓存与写入边界**：`D:/Data` 不写入产物。帧缓存 `D:/Data/cache/smilei/` 的唯一例外为 `Smilei2D` 带矩帧的正常读写与 LRU：仅保留 2 帧，旧 `.npz` 的淘汰属于预期行为，不得手动删除或修改。如需完全避免触碰缓存，传入 `cacheDir=<任务目录>/cache`。`useCache=False` 仅表示不读取缓存，仍会写回；`moments=False` 不读不写。
- **坐标与符号**：重联 `(x,y,z)` = 模拟 `(x,−z,y)`，面外分量取值取负（§3）；符号以 `get_reconnection_data` 为准，与推导不一致时立即停止操作并报告。
- **绘图风格一致性**：函数复用与样式沿用同为交付条件。每个绘图驱动须调用 `utils.set_colormap("rainbow2")`；2D 标量场采用 `rainbow2` 色图，不得传入 `cmap=` 或改用其他色图；按图型复用适用的仓库辅助函数（`label_adjust`、`colorbar_adjust`、`set_twinx`、`imgaussfilt` 等），并沿用对应基线的 figsize、字号、刻度、线宽、色条与时间标签样式，详见 `references/style.md`。仅数据相关参数及 `references/style.md` 明列的刻度数量可调，其他样式常数保持基线；新增图型沿用同类基线，偏离须记录并提请用户确认。
- **标签与 LaTeX**：标签使用 `r"..."` 原始串，并以 `\(...\)` 定界；不得擅自关闭 `usetex`，否则 `\(...\)` 会原样显示为带反斜杠的字面文本；失败处理见 `references/troubleshooting.md`。
- **输出与核对**：PDF 与 PNG 须由同一脚本或驱动在同一次运行中直接生成（PNG `dpi≈110`，均使用 `bbox_inches="tight"`），并使用 `read_image` 读取同次 PNG 核对（§7）；不一致时不得交付。不得使用 `pdftoppm` 等外部工具转换。帧索引 ≠ `data.iteration`，不得混用。
- **服务与记录**：§8 仅适用于远程数据；未经实际运行或核对，不得写入「已复现」「一致」。

## 1. 第一步：读 namelist 并核对
- **定位与核对 namelist**：依据 `job.sh`/`slurm-*.out` 命令行，或数据目录内含 `Main(` 的 `*.py` 文件定位 namelist（排除 Smilei 自带的 `smilei.py`），按 `references/namelist.md` 的定位规则、9 项对照表及本机环境说明逐项核对；存在差异时按 §0 停止并报告，不得修改已有 `case`。`Smilei2D` 从当前 `idCase` 读取常数，`fileDir=` 仅更换目录，不能绕过常数。
- **Ψ 为节点量**：`Psi` 与 `data.xN/yN` 为 `(nx+1, ny+1)` 节点量，`data.x/y` 为 `(nx, ny)` 格心量；绘制 Ψ 等值线使用 `xN/yN`，重联点 `point=(i,j)` 按节点索引，合法范围为 `0..nx`、`0..ny`（默认 `(nx//2, ny//2)`），不得与格心数组混用；格心 Ψ 取相邻四节点的平均值。

## 2. 单帧 2D 图与重联率
- 单帧 `Recon2D.py`：修改 `__main__` 中的帧、量名、坐标范围、色标范围与输出路径（帧索引可为负；量名取 `get_reconnection_data` 的 `case`，见 §4）。坐标范围按该帧 `data.xAx`/`data.yAx` 跨度核对后确定，色标范围按数据极值或分位数核对后确定；默认范围与色标来自另一算例，常数不匹配或更换物理量时直接套用会失真，甚至出现单色。绘图样式按 `references/style.md` 的单帧基线执行，色图固定为 `rainbow2`，仅替换数据相关参数。
- 重联率 `rate.py`：修改 `__main__` 中的帧步长、重联点、范围与输出路径；仅更换点、范围或帧步长时无需编写新代码。Ψ 与速率轴范围按 `reconnection_rate` 返回值确定，默认 0–0.8 来自另一算例，直接套用会失真；时间轴按 `data.t` 实际范围设置；`point` 合法范围见 §1。帧条件、返回值与 `dΨ/dt` 归一化口径以 `rate.py` docstring 与实现为准；率图使用 `moments=False`，缓存边界见 §0。带矩帧须读取全部 binning 文件，首次运行耗时较长，应预留充足超时；`moments=False` 的率图不受影响。绘图样式按 `references/style.md` 的重联率图基线执行，保留蓝/红双轴、线宽、字号与内向刻度。
- 运行：在原仓库根目录设置 `$S = "C:\Users\shiha\Documents\Files\Python\scripts"`，执行 `python "$S\Recon2D.py"` 或 `python "$S\rate.py"`；使用工作副本时执行副本脚本（§5）。`fig.savefig` 使用绝对路径写入交付目录 `HANDOVER/<topic>/` 或临时目录 `.tmp/<task-slug>/`（§6）；同次直接生成 PDF 与 PNG 并按 §0 读图核对。
- 汇报：输出路径、帧索引与 `data.iteration`、`quantity`、坐标与色标范围、所采用的样式基线及任何偏离、仓库处理方式（§5）。

## 3. 坐标变换与符号（严格）
- 重联 `(x,y,z)` = 模拟 `(x,−z,y)`；同一矢量在 R 系的分量为 `(V_x,V_y,V_z)_R = (V_x,−V_z,V_y)_S`。作图横轴为 `data.x`、纵轴为 `data.y`，数组不翻转、不转置；负号仅加在面外分量的取值上（如 `−B_z^S→B_y^R`、`−E_z^S→E_y^R`、`−J_z^S→J_y^R`）。轴标为 `\(x/d_\mathrm{i}\)`、`\(z/d_\mathrm{i}\)`，纵轴不标 y。
- 基矢推导、极矢量与轴矢量及标量的变换规则、全部分量恒等式及 `input.py` 的 `vz` 约定见 `references/coordinates.md`。符号以 `get_reconnection_data` 为准；与推导不一致时按 §0 停止操作并报告。

## 4. 物理量、归一化与标签
- 量名与取值以仓库 `get_reconnection_data` 的 `case` 为唯一依据（持续新增，不列固定清单）。列出现有量：`Select-String -Path "$S\Recon2D.py" -Pattern 'case "'`（`$S` 见 §2），或使用 `ast` 解析 `match quantity` 的 `case`。取值按 §3 从 `data` 读取分量；派生量先调用 `calc_*`；返回值统一经 `imgaussfilt` 出口，分支内不重复滤波。
- **归一化**：`data` 均为无量纲量；归一化单位以 `utils/constant.py` 文件头与仓库 README「归一化」为准，派生量定义以仓库实现为准；画图前确认本次 `data` 的单位。
- **标签**：以 `strBar` 原文为准；粒子、Alfvén、Boltzmann 下标使用正体（`\mathrm{}`），坐标与流动指标使用斜体；矢量使用 `\bm{}`（无箭头），时间写作 `\Omega_\mathrm{i}t`；`Te/Ti`、`J·E` 不写分母，不得自造标签。标签使用 `r"..."` 原始串，并以 `\(...\)` 定界（§0）；字体细则、示例及 `data.Bg`/`dBy` 说明见 `references/labels.md`。

## 5. 零改动扩展：回正 / 工作副本
- **决策**：仅修改 `__main__` 参数时采用回正 + patch；需要修改 `constant.py`/`smilei.py`/`get_reconnection_data` 或新增脚本时使用工作副本。**默认回正，仅在用户明确要求保留时保留改动**；两种做法均不保留原仓库改动，处理方式写入交接（§6）。
- **回正**：生成图像后立即执行 `git checkout -- <文件>`；未跟踪的新增文件应删除或移入交付目录；有保留价值时，先保存 `git diff > <交付目录>/repo-changes.patch`（或粘贴至交接文档），是否纳入版本控制由用户决定。
- **工作副本**：复制清单、`sys.path.insert` 样板、导入自证（`utils.__file__`、`constant.idCase`）及新增 `case`、物理量或图型的步骤见 `references/workcopy.md`。副本须原样包含 `colormap/`（含 `rainbow2.npy`），否则 `set_colormap` 无法加载色图。

## 6. 交付与交接
- 按工作区 `HANDOVER` 约定：`HANDOVER/<topic>.md` + 同名 `HANDOVER/<topic>/` 目录（图片/PDF、数据、驱动或工作副本、README、`repo-changes.patch` 等）；临时草稿与工作副本置于 `.tmp/<task-slug>/`，结束后清理；用户另有指定时以用户指定为准。`D:/Data` 的写入限制见 §0。
- 交接必含：数据目录与 namelist、`idCase`/常数（含新增 `case` 及在副本或 patch 中的位置）、物种/矩/网格核对结果、帧索引与 `data.iteration`、量名与单位、坐标与色标范围、绘图风格基线（`references/style.md`）及任何偏离、脚本与复现命令、产物清单、仓库处理（回正 + patch，或工作副本及 `utils.__file__` 自证）、未决项与下一步。
- 交付文件名使用量名与 `data.iteration`（如 `Jy_00200000.pdf`），不使用裸帧索引；临时产物不得留在仓库的 `output/` 中。

## 7. 交付前验证
- **读图**：必须使用 `read_image` 读取同次运行直接生成的 PNG，按 `references/checklist.md` 核对轴标、色标、色图（`rainbow2` 色序）、等值线、时间标签、刻度与版式；不一致时不得交付。PNG 仅用于核对与预览，交付使用矢量 PDF，见 §0。
- 确认 namelist 已逐项核对，`idCase`/`fileDir`/`cacheDir` 与数据一致（使用工作副本时核对副本）；新增 `case` 已记录在交接文档中。
- 按 §0 核对外部仓库的 `git status --short` 基线、回正或 patch 与未执行 commit/push；未经实际运行或核对，不得在交接文档中写入「已复现」「一致」。
- **契约测试**：修改 `get_reconnection_data` 的 `case`/`strBar`、`smilei.py` 接口或 `utils.set_colormap` 后，在技能仓库根目录运行 `python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"`。默认核对原仓库；使用工作副本修改 `utils/`/`scripts/` 时，设置 `SMILEI_REPO=<副本根>`，指向直接包含 `utils/`、`scripts/` 的副本根目录，而非其上级目录；POSIX/PowerShell 写法、清理与跳过条件见 `references/testing.md`。
- **标签与样式测试口径**：除 `case _:` 默认分支外，每个 `case` 恰好赋一次 `strBar`（`\(...\)` 字符串常量，约定 `r"..."`）；测试还检查仓库接口与 `rainbow2` 默认色图行为。标签细则见 `references/labels.md`，完整检查范围见 `references/testing.md`。

## 8. 远程数据（仅服务器路径需要，详见 `references/server.md`）
- Python 环境一般用于科学数据分析，通常运行于登录节点或测试节点；判断任务负载较重时，应征得用户同意后排队使用计算节点。
- 原始数据只读；派生数据仅写入 `~/dsh-work/<task>/`；不得擅自执行 `sbatch` / `scancel`；不将大型 HDF5 文件下载到本地；SSH 使用 `ssh-remote-ops`。
- 提取与完整后处理、依赖替换、`cacheDir` 设置及无 LaTeX 预览见 `references/server.md`；远端预览 PNG 不属于交付件，不纳入风格一致性判定。

## 9. 故障排查
- `field diagnostic not found`、binning 或物种名缺失、`usetex` 失败、`reconnection_rate` 的 `ValueError`、色图加载失败或 `cmap` 名称错误等故障映射见 `references/troubleshooting.md`。
