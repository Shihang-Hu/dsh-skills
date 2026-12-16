---
name: smilei-reconnection-postprocess
description: Smilei 2D 磁场重联数据后处理与作图：先读数据目录 namelist 核对常数、物种、矩与网格，再复用 C:\Users\shiha\Documents\Files\Python 仓库（Smilei2D 读帧、Recon2D.py 的 x–z 图、rate.py 重联率、rainbow2 风格），可在任务目录写驱动脚本；复用后仓库零改动（改后回正或工作副本）。同脚本直出 PDF 与 PNG，服务器端按轻量/完整两档处理，交付 ./HANDOVER/<topic>.md + ./HANDOVER/<topic>/。当用户要求「画/后处理 Smilei 重联 2D 图、重联率曲线」「换帧、换量、改范围」「新增重联物理量」或提到 D:/Data 下的 Smilei 输出（Fields0.h5、ParticleBinning）时使用。
metadata:
  version: "1.6"
  updated: "2026-12-17"
---

# Smilei 2D 重联后处理（复用零改动，先核 namelist）

## 0. 硬约束

- **先核 namelist**：处理前必须从数据目录读出 namelist 逐项核对（§1）；不符先停下向用户报告差异（字段/期望/实测），经确认后再继续；不按目录名猜算例，不改仓库已有常数硬套。
- **复用**：优先调用仓库 `Recon2D.py`、`rate.py`、`utils`；驱动脚本可放任务目录（§5）。禁止复制映射表、`get_reconnection_data`、`reconnection_rate` 或绘图函数。
- **坐标**：重联 (x, y, z) = 模拟 (x, −z, y)；轴标与分量变换见 §3；符号以 `get_reconnection_data` 为准。
- **风格不改**：`utils.set_colormap("rainbow2")`、`label_adjust`、`colorbar_adjust`、`set_twinx`、`imgaussfilt` 与脚本字号/figsize 原样沿用。
- **边界与零改动**：复用后 `git -C C:\Users\shiha\Documents\Files\Python status --short` 必须与使用前一致；只许回正或工作副本（§5）；**禁止直接改原仓库 `constant.py`/脚本不回正**；`D:/Data` 不写产物（仓库帧缓存 `D:/Data/cache/smilei/` 例外：`Smilei2D` 带矩帧的正常读写与 LRU 只留 2 帧、旧 `.npz` 淘汰属预期，只禁止手动删改；要完全不碰它就传 `cacheDir=<任务目录>/cache`——`useCache=False` 只是不读、仍写回，`moments=False` 不读不写）；不 commit/push，除非用户要求。
- **核对**：PDF 与 PNG 由同一脚本同一次运行直出（`dpi≈110`），用 `read_image` 看 PNG（§2、§7），不再经 `pdftoppm` 等外部工具转换。

## 1. 仓库、环境与 namelist 核对（第一步）

- 仓库根 `C:\Users\shiha\Documents\Files\Python`：`utils/constant.py`（算例 `idCase`→`fileDir`/`mRatio`/`VA`/`Bg` 与 `cacheDir`）、`utils/smilei.py`（`Smilei2D` 读帧与派生量）、`utils/utils.py`（绘图/滤波）、`scripts` 目录的 `Recon2D.py`（单帧 2D 图 + `get_reconnection_data`）、`rate.py`（`reconnection_rate` + 率图）。
- 本机环境：`paths.pth` 指向仓库 `utils`，可 `import utils, smilei, constant`；`~/.matplotlib/matplotlibrc` 已 `text.usetex: True`，MiKTeX 提供 `latex`/`dvipng`。`strBar`、轴标、时间标签是 LaTeX 数学文本，依赖 matplotlib `text.usetex=True` 渲染；定界沿用仓库约定 `\(...\)`（usetex 下与 `$...$` 等价，但仓库一律 `\(...\)`），Python 写 `r"..."` 原始串；**关闭 usetex 会把 `\(...\)` 标签原样显示成反斜杠字面**（实测）。**不要**运行 `python utils/utils.py`（会覆写 rc 与 pth）；仅 `import` 失败的新环境才需。
- **从数据目录读 namelist**：`job.sh`/`slurm-*.out` 命令行给出 namelist 路径，或数据目录内含 `Main(` 的 `*.py`；排除 Smilei 自带 `smilei.py` 类库（不是 namelist）。对照项：`mi↔mRatio`、`VA↔VA`、`Bg↔Bg`、物种名↔`ElectronName/IonName`、`MOMENTS↔MOMENTS`、`nx/ny↔data.nx/ny`、`dxN/dyN`（即 `dx/di`）↔`data.dx/dy`（namelist 的 `dx/dy` 是代码单位，勿直接比）、`nstep_dump↔帧间隔`、`n_step↔末帧 iteration`。
- `Smilei2D` 构造时从当前 `idCase` 取 `mRatio/VA/Bg` 等常数，`fileDir=` 只能换目录，绕不过常数；`data.t`、`data.dx/dy` 与归一化全依赖它。**不匹配时先停下向用户报告差异（字段/期望/实测），经确认后再继续**：不得改已有 `case` 的常数去套数据；按 `constant.py` 文件头注释「Add a case block for each run」**新增**独立 `case`（不改已有 case）——**默认在工作副本的 `constant.py` 里加**，或临时加在原仓库后立即回正并留 patch（§5）；两法都不留原仓库改动，并写入交接文档。
- **Ψ 在节点上**：`Psi` 与 `data.xN/yN` 是 `(nx+1, ny+1)` 节点量，`data.x/y` 是 `(nx, ny)` 格心量；画 Ψ 等值线用 `xN/yN`，重联点 `point=(i, j)` 按节点索引（`rate.py` 默认 `(nx//2, ny//2)`，合法 `0..nx`、`0..ny`），不要与格心数组混用；需要格心 Ψ 时对相邻四节点平均。

## 2. 单帧 2D 图与重联率（常规流程）

- 单帧 `Recon2D.py`：改 `__main__` 的帧/量/坐标与色标范围/输出路径（帧索引支持负数；量名取 `get_reconnection_data` 的 `case`，见 §4）。**坐标范围按该帧 `data.xAx`/`data.yAx` 跨度、色标按数据极值/分位数核对后定**；默认范围/色标来自另一算例，常数不匹配或换量时照抄会失真甚至单色。
- 重联率 `rate.py`：改 `__main__` 的帧步长/重联点/范围/输出路径（Ψ 与速率轴范围按 `reconnection_rate` 返回值定，脚本默认 0–0.8 来自另一算例）。`point`：`None`=节点 `(nx//2, ny//2)`，或 `(i, j)`，合法范围见 §1；时间轴按 `data.t` 实际范围。帧用 `moments=False`（只读场量、不读写缓存），`reconnection_rate` 要求同算例同网格、时间递增且等间隔、≥3 帧，否则 `ValueError`；Ψ 以首个返回帧为零点，曲线比输入帧少 2，速率 `dΨ/dt` 以 `E0=V_A B_0` 归一。只换点/范围/帧步长不用新写代码。
- 运行：原仓库 `$S = "C:\Users\shiha\Documents\Files\Python\scripts"`，在仓库根 `python "$S\Recon2D.py"` 或 `python "$S\rate.py"`；用工作副本则运行副本脚本（§5）。`fig.savefig` 用绝对路径写入交付目录 `HANDOVER/<topic>/` 或临时目录 `.tmp/<task-slug>/`（§6）。
- **直出 PNG**：在同一个 `__main__`/驱动中，除 `fig.savefig` 存 PDF 外，同一图再存 `dpi=110` 的 PNG（均 `bbox_inches="tight"`）；保存后按 §7 用 `read_image` 核对。不要再用 `pdftoppm` 等外部工具转 PNG。首次读带矩帧要读 68 个 binning 文件，耗时取决于文件大小与带宽（本机约 20 s，网络盘/远程可能慢得多）；给工具调用设足超时（如 `timeoutMs`）；`moments=False` 的率图不涉及。
- 汇报：输出路径、帧索引与 `data.iteration`（二者不同）、`quantity`、坐标与色标范围、仓库处理方式（§5）。

## 3. 坐标系变换（严格）

- 定义模拟系 S：Smilei 网格 x–y 平面，z 为不变维；重联系 R：重联平面 x–z，面外 y（与 `input.py` 所称「论文坐标」同一约定）。
- 基矢：`e_x^R=e_x^S`、`e_y^R=−e_z^S`、`e_z^R=e_y^S`，即把 S 的基绕 x 轴旋转 −90°（正常旋转，右手系，det=+1）。同一矢量在 R 基下的分量为 `(V_x,V_y,V_z)_R = (V_x,−V_z,V_y)_S`；极矢量（E、v、J）与轴矢量（B）在正常旋转下同规则变换，标量（n、T、J·E、|B|）不变。
- 推论（由上式导出，不是另记）：`B_y^R=−B_z^S`，`B_z^R=B_y^S`，`E_z^R=E_y^S`，`E_y^R=−E_z^S`，`J_y^R=−J_z^S`，`V_z^R=V_y^S`，`V_y^R=−V_z^S`。`input.py` 头部把面外漂移写作 `vz`，按本约定对应 R 系 `v_y`（`V_y^R=−V_z^S`，`vez_drift=-Ve` 即模拟 z 分量反号）；读 namelist 时以本节推导为准。
- 作图：横轴 `data.x`（=S_x=R_x），纵轴 `data.y`（=S_y=R_z），数组不翻转、不转置；负号只加在面外分量的取值上（如 `−B_z^S→B_y^R`、`−E_z^S→E_y^R`、`−J_z^S→J_y^R`）。轴标 `\(x/d_\mathrm{i}\)`、`\(z/d_\mathrm{i}\)`，纵轴不标 y。符号以 `get_reconnection_data` 为准；若与推导不一致，先停下向用户报告差异（字段/期望/实测），经确认后再继续。

## 4. 物理量、归一化与标签（不维护量清单）

- 量名与取值以仓库 `get_reconnection_data` 的 `case` 为唯一依据（持续新增，故不列清单）。列出现有量：`Select-String -Path "$S\Recon2D.py" -Pattern 'case "'`（`$S` 见 §2），或用 `ast` 解析 `match quantity` 的 `case`。
- 取值按 §3 从 `data` 取分量；派生量先调 `calc_*`；返回值统一经 `imgaussfilt` 出口，分支内不重复滤波。
- 归一化单位（`data` 均为无量纲量；见 `utils/constant.py` 文件头与 README「归一化」）：长度 `d_i`、时间 `1/w_ci`、速度 `V_A`、磁场 `B_0`、电场 `E_0=V_A B_0`、密度 `n_0`、能量密度 `n_0 m_i V_A^2`、电流密度 `n_0 e V_A`。温度以 `m_i V_A^2` 归一：`data.Te/Ti = k_B T/(m_i V_A^2)`；`J·E` 以 `n_0 e V_A E_0` 归一：`data.JeE/JiE = J·E/(n_0 e V_A E_0)`。Ψ 以 `B_0 d_i` 归一，`dΨ/dt` 以 `V_A B_0=E_0` 归一。
- 标签习惯（`strBar` 原文为准；LaTeX 渲染与定界见 §1 环境）：下标按含义定字体、不是整体正体：说明性下标粒子 `\mathrm{e}`/`\mathrm{i}`、Alfvén `\mathrm{A}`、Boltzmann `\mathrm{B}` 用正体（如 `\(k_\mathrm{B}T_\mathrm{e}\)`）；坐标分量与流动指标 `x,y,z`、`i,j,k` 是变量，保持斜体（如 `\(R_{\mathrm{e}y}\)`：e 正体、y 斜体）；数字下标 `B_{0}` 无视正斜体。归一化写 `\(X/X_0\)` 形式；差量用 `\Delta`（如 `\(\Delta B_{y}/B_{0}\)`）；矢量用 `\bm{}`（粗斜体、不加箭头，如 `\(\bm{J}_\mathrm{e}\cdot\bm{E}\)`；标量分量仍普通斜体）；时间写 `\(\Omega_\mathrm{i}t\)`。仓库的 `Te/Ti`、`J·E` 标签只写符号、不写分母，单位见上条，勿自造标签。`data.Bg` 与 B 同单位（`B_0`），`dBy` 已扣引导场。`scripts/test_repo_contract.py` 用 `ast` 逐一检查每个 `case`：恰好给 `strBar` 赋一次 `\(...\)` 形式的字符串常量（约定写 `r"..."`；`ast` 只看值、看不出 raw 前缀）。

## 5. 仓库零改动的扩展方式（回正 / 工作副本）

- 做法一「修改后回正」：改原仓库 `Recon2D.py`/`rate.py` 的 `__main__`（或临时加 `case`/新量），**出图后立即回正**：`git checkout -- <文件>`，未跟踪新增文件删除或移入交付目录；有保留价值的先 `git diff > <交付目录>/repo-changes.patch`（或贴进交接文档），是否落库由用户决定。**默认回正，用户明说要留才留。**
- 做法二「工作副本」：复制原仓库 `utils/`、`scripts/`、`colormap/`（排除 `__pycache__`）到 `.tmp/<task-slug>/`（临时，结束删除）或 `HANDOVER/<topic>/`（交付）；只在副本改 `constant.py`（新增 `case`）、`__main__` 或加新量/新脚本。整份复制改参数不算「复写仓库函数」。
- 驱动导入：用工作副本时开头 `sys.path.insert(0, r"<副本>\scripts")`、`sys.path.insert(0, r"<副本>\utils")`，使 `utils`/`smilei`/`constant` 都从副本导入（`paths.pth` 指向原仓库，由 `sys.path` 顺序覆盖）；副本须带 `colormap/`（`utils.set_colormap` 按 `utils.py` 上级目录查找）；打印 `utils.__file__` 与 `constant.idCase` 自证。用原仓库时只插 `r"C:\Users\shiha\Documents\Files\Python\scripts"` 到 `sys.path` 后 import；`Smilei2D(frame, fileDir=..., cacheDir=...)` 每帧构造一次；缺省缓存与零足迹见 §0，驱动位置见 §6。
- 新物理量/新图型：同样在副本（或回正前临时改动）里做：`get_reconnection_data` 加 `case "<名字>":`，按 §3 从 `data` 取值并写 `strBar = r"\(...\)"`；新派生量先在 `smilei.py` 补 `calc_*` 并在分支调用，不在分支滤波。新图型在仓库 `scripts/` 按现有风格加脚本（flat import、`utils.*`、`__main__` 参数块、PDF+PNG）。本技能不补表，跑契约测试（§7）；仓库 README 若需同步也改在副本或随 patch。

## 6. 交付与交接（按工作区习惯）

- 交付结构：交接文档 `./HANDOVER/<topic>.md`；交付内容（图片/PDF、数据、驱动脚本或工作副本、`README.md`、`repo-changes.patch` 等）放 `./HANDOVER/<topic>/`，与文档同名对应；用户另行指定则从指定。临时草稿/工作副本放 `.tmp/<task-slug>/`，结束清理；`D:/Data` 不写交付产物（帧缓存例外见 §0）。
- 交接文档写清：数据目录与 namelist、`idCase`/常数（含新增 case 及其在副本/patch 中的位置）、物种/矩/网格核对结果、帧索引与 `data.iteration`、量名与单位、坐标范围与色标、脚本与复现命令、产物清单、仓库处理（回正+patch，或工作副本及 `utils.__file__` 自证）、未决项与下一步。
- 交付文件名用量名 + `data.iteration`（如 `Jy_00200000.pdf`），不用裸帧索引；临时产物不要留在仓库 `output/`。

## 7. 验证清单（交付前必做）

- **读图核对**（agent 用 `read_image` 读同次直出的 PNG，按清单核对）：2D 图：横轴 `\(x/d_\mathrm{i}\)`、纵轴 `\(z/d_\mathrm{i}\)`、色标标签与范围合理（贴合数据量级）、`data.Psi` 的黑色等值线可见且对齐 `xN/yN`、右上 `\(\Omega_\mathrm{i}t=...\)`、刻度朝内；率图：蓝左 Ψ、红右 dΨ/dt，横轴 `\(\Omega_\mathrm{i}t\)`。PNG 只作读图核对/预览用，交付用矢量 PDF。
- namelist 逐项核对过；`idCase`/`fileDir`/`cacheDir` 与数据一致（工作副本看副本）；新增 case 已记录在交接文档。交接文档中未经运行或核对的内容不写「已复现/一致」。
- `git -C C:\Users\shiha\Documents\Files\Python status --short` 与使用前一致；曾临时改原仓库则已回正并留 patch/交接记录；未 commit/push。
- 改过 `get_reconnection_data` 的 `case`/`strBar` 或 `smilei.py` 接口后，在技能仓库根目录跑契约测试（未设 `SMILEI_REPO` 时默认核对原仓库 `C:\Users\shiha\Documents\Files\Python`，该仓库不存在时自动跳过）：`python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"`。若按 §5 用工作副本改了 `utils/` 或 `scripts/`，要核对的是副本中的改动：把环境变量 `SMILEI_REPO` 指向副本根（直接含 `utils/`、`scripts/` 的那一层，如 `.tmp/<task-slug>/`，不是它的上级）再运行同一条命令——POSIX：`SMILEI_REPO="<副本根>" python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"`；PowerShell：`$env:SMILEI_REPO = "<副本根>"; python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"; Remove-Item Env:SMILEI_REPO`。

## 8. 服务器端处理（远程数据）

- 纪律：原始数据只读；派生只写 `~/dsh-work/<task>/`；登录节点只跑 `nice -n 10` 单进程轻量只读 Python；不擅自 `sbatch`/`scancel`，要用计算节点先征得用户同意；不把大 HDF5 拉回本地。SSH 按 `ssh-remote-ops` 技能（本机 `Linux_ustc` 用 `keepalive_ssh.py Linux_ustc --askpass`，口令由用户在窗口输入）。
- 轻量提取（可在登录节点）：从 `Fields0.h5` 抽所需帧到 `~/dsh-work/<task>/fieldcache/*.npy`，只算标量/剖面，导出 CSV/JSON/NPZ；帧号、字段清单与口径写进交接文档。只用于显示传输的块平均/降采样/有损图不得回用于定量；定量用完整原始数组。
- 完整后处理（较重）：`rsync` 仓库 `utils/`、`scripts/`、`colormap/`、`requirements.txt` 到 `~/dsh-work/<task>/`；`uv venv` 建环境装依赖，以 `opencv-python-headless` 替代 `opencv-python`（`utils/utils.py` 顶层 `import cv2`，服务器无 GUI）；`MPLBACKEND=Agg`；驱动显式传 `fileDir=`、`cacheDir=`（`cacheDir` 指到远端工作目录，不落 `D:/Data/cache/smilei`）。
- 读 68 个 `ParticleBinning*.h5` 的带矩帧相对登录节点限制属重活，不在登录节点跑；需要时先征得用户同意走计算节点，或只用 `moments=False` 的场量。输出用 `rsync`（经 `ssh-remote-ops`）取回本地，最终 PDF 本地 usetex 重出；远端无 LaTeX 时只在该次预览进程里设 `mpl.rcParams["text.usetex"]=False` 出 PNG，不改任何 rc 文件；此时 `\(...\)` 标签显示为字面、`\bm` 等 mathtext 也不支持，PNG 取回后由 agent 用 `read_image` 读图预览；仅作预览，交付仍本地 usetex 重出。

## 9. 故障与注意事项

- `FileNotFoundError: field diagnostic not found: ...` → 当前 `idCase` 的 `fileDir` 不可用或与数据不符（如 Y 盘未挂载）；核对 namelist 后按 §5 新增匹配 case（不改已有 case，原仓库须回正），不猜目录。缺 `Fields0.h5` 与常数错是两回事。
- `KeyError`/`RuntimeError` 提示 binning 缺失或物种名不认识 → 对照 namelist 检查 `MOMENTS`、`ElectronName`/`IonName`、`nstep_dump` 与 binning 输出是否同步。
- `usetex` 失败（找不到 `latex`/`dvipng`）→ 用 `Get-Command latex,dvipng` 核对 PATH；最终本地图不要靠关闭 usetex 绕过（除非用户同意）；远端预览见 §8。
- `reconnection_rate` 抛 `ValueError` → 帧时间不递增/不等间隔/不同网格/少于 3 帧，或 `point` 越界（范围见 §1）；检查 `frameStep`、`point`、数据来源与常数是否一致。
