# namelist 定位、对照表与本机环境

先核对 namelist；不符即停止，报告字段/期望/实测，经用户确认后继续。不得按目录名猜测算例。

## 仓库角色

根：`C:\Users\shiha\Documents\Files\Python`。

- `utils/constant.py`：`idCase` → `fileDir`/`mRatio`/`VA`/`Bg` 及缓存 `cacheDir`。
- `utils/smilei.py`：`Smilei2D` 读帧与派生量。
- `utils/utils.py`：绘图、滤波等工具。
- `scripts/Recon2D.py`：单帧 2D 图与 `get_reconnection_data`。
- `scripts/rate.py`：`reconnection_rate` 与重联率图。

## 本机环境

- `paths.pth` 指向仓库 `utils/`，可直接 `import utils, smilei, constant`。
- `~/.matplotlib/matplotlibrc` 已设 `text.usetex: True`，MiKTeX 提供 `latex`/`dvipng`；`strBar`、轴标、时间标签依赖 usetex。
- 定界沿用 `\(...\)`（usetex 下等价 `$...$`）；Python 用 `r"..."` 原始串。
- 关闭 usetex 会将 `\(...\)` 原样显示为带反斜杠的文本（已实测），不得擅自关闭。
- 不得运行 `python utils/utils.py`：会覆写 rc 与 pth，仅新建环境 import 失败时运行。

## 定位 namelist

- 取 `job.sh`/`slurm-*.out` 命令行给出的路径，或数据目录内含 `Main(` 的 `*.py`。
- 排除 Smilei 自带 `smilei.py` 类库。

## 9 项对照

| 项目 | namelist / 数据 | 仓库值或说明 |
|---|---|---|
| 质量比 | `mi` | `mRatio` |
| Alfvén 速度 | `VA` | `VA` |
| 引导场 | `Bg` | `Bg` |
| 物种名 | namelist 物种名 | `ElectronName` / `IonName` |
| 矩 | `MOMENTS` | `MOMENTS` |
| 网格数 | `nx` / `ny` | `data.nx` / `data.ny` |
| 网格间距 | `dxN` / `dyN`（即 `dx/di`） | `data.dx` / `data.dy`（`dx/dy` 是代码单位，不可直接比较） |
| 帧间隔 | `nstep_dump` | 帧间隔 |
| 末帧 | `n_step` | 末帧 `iteration` |

## 常数与新增 case

- `Smilei2D` 从当前 `idCase` 取 `mRatio`/`VA`/`Bg` 等；`fileDir=` 仅换目录，不能绕过；`data.t`、`data.dx/dy` 与归一化依赖常数。
- 不匹配时立即停止并报告（字段/期望/实测），经用户确认后继续；不得为套用数据修改已有 `case`。
- 按 `constant.py` 文件头「Add a case block for each run」新增独立 `case`：仅改副本 `constant.py`，原仓库零改动，并记入交接。

## Ψ 在节点上

- `Psi`、`data.xN/yN` 为 `(nx+1, ny+1)` 节点量；`data.x/y` 为 `(nx, ny)` 格心量。
- Ψ 等值线用 `xN/yN`；`point=(i, j)` 按节点索引，`rate.py` 默认 `(nx//2, ny//2)`，合法 `0..nx`、`0..ny`；不得混用格心数组。
- 格心 Ψ 取相邻四节点均值。
