# namelist 定位、对照表与本机环境

第一步先核 namelist；不符即停并向用户报告字段/期望/实测差异，经确认后再继续。不按目录名猜算例。

## 仓库角色

仓库根：`C:\Users\shiha\Documents\Files\Python`。

- `utils/constant.py`：算例选择 `idCase` → `fileDir`/`mRatio`/`VA`/`Bg`，以及帧缓存目录 `cacheDir`。
- `utils/smilei.py`：`Smilei2D` 读帧与派生量。
- `utils/utils.py`：绘图、滤波等工具。
- `scripts/Recon2D.py`：单帧 2D 图与 `get_reconnection_data`。
- `scripts/rate.py`：`reconnection_rate` 与重联率图。

## 本机环境

- `paths.pth` 指向仓库 `utils/`，可直接 `import utils, smilei, constant`。
- `~/.matplotlib/matplotlibrc` 已设 `text.usetex: True`，MiKTeX 提供 `latex`/`dvipng`。`strBar`、轴标、时间标签是 LaTeX 数学文本，依赖 matplotlib `text.usetex=True` 渲染。
- 定界沿用仓库约定 `\(...\)`（usetex 下与 `$...$` 等价，但仓库一律 `\(...\)`）；Python 写 `r"..."` 原始串。
- **关闭 usetex 会把 `\(...\)` 标签原样显示成反斜杠字面**（实测）；不要擅自关闭。
- **不要运行 `python utils/utils.py`**：它会覆写 rc 与 pth；仅新环境 `import` 失败时才需要运行。

## 定位 namelist

- `job.sh`/`slurm-*.out` 的命令行给出 namelist 路径；或数据目录内含 `Main(` 的 `*.py`。
- 排除 Smilei 自带 `smilei.py` 类库（不是 namelist）。

## 9 项对照

| 项目 | namelist / 数据 | 仓库值或说明 |
|---|---|---|
| 质量比 | `mi` | `mRatio` |
| Alfvén 速度 | `VA` | `VA` |
| 引导场 | `Bg` | `Bg` |
| 物种名 | namelist 物种名 | `ElectronName` / `IonName` |
| 矩 | `MOMENTS` | `MOMENTS` |
| 网格数 | `nx` / `ny` | `data.nx` / `data.ny` |
| 网格间距 | `dxN` / `dyN`（即 `dx/di`） | `data.dx` / `data.dy`（namelist 的 `dx/dy` 是代码单位，勿直接比） |
| 帧间隔 | `nstep_dump` | 帧间隔 |
| 末帧 | `n_step` | 末帧 `iteration` |

## 常数与新增 case

- `Smilei2D` 构造时从当前 `idCase` 取 `mRatio`/`VA`/`Bg` 等常数；`fileDir=` 只能换目录，绕不过常数。`data.t`、`data.dx/dy` 与归一化全依赖它。
- **不匹配时先停下向用户报告差异（字段/期望/实测），经确认后再继续**：不得改已有 `case` 的常数去套数据。
- 按 `constant.py` 文件头注释「Add a case block for each run」**新增**独立 `case`（不改已有 case）：只在工作副本的 `constant.py` 中新增，原仓库保持零改动，并写入交接文档。

## Ψ 在节点上

- `Psi` 与 `data.xN/yN` 是 `(nx+1, ny+1)` 节点量；`data.x/y` 是 `(nx, ny)` 格心量。
- 画 Ψ 等值线用 `xN/yN`，重联点 `point=(i, j)` 按节点索引；`rate.py` 默认 `(nx//2, ny//2)`，合法 `0..nx`、`0..ny`。不要与格心数组混用。
- 需要格心 Ψ 时，对相邻四节点平均。
