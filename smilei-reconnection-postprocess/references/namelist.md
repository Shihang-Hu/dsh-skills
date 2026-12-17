# namelist 定位、对照表与本机环境

先核对 namelist；不符合时立即停止操作，并向用户报告字段 / 期望 / 实测差异，经用户确认后再继续。不得按目录名猜测算例。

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
- 定界沿用仓库约定 `\(...\)`；在 usetex 下它与 `$...$` 等价，但仓库一律使用 `\(...\)`。Python 使用 `r"..."` 原始串。
- **关闭 usetex 会把 `\(...\)` 标签原样显示为带反斜杠的字面文本**（已实测），不得擅自关闭。
- **不得运行 `python utils/utils.py`**：它会覆写 rc 与 pth，仅在新建环境出现 `import` 失败时才需要运行。

## 定位 namelist

- `job.sh`/`slurm-*.out` 的命令行给出 namelist 路径；或数据目录内含 `Main(` 的 `*.py`。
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
| 网格间距 | `dxN` / `dyN`（即 `dx/di`） | `data.dx` / `data.dy`（namelist 的 `dx/dy` 是代码单位，不可直接比较） |
| 帧间隔 | `nstep_dump` | 帧间隔 |
| 末帧 | `n_step` | 末帧 `iteration` |

## 常数与新增 case

- `Smilei2D` 构造时从当前 `idCase` 取 `mRatio`/`VA`/`Bg` 等常数；`fileDir=` 只能更换目录，无法绕过常数。`data.t`、`data.dx/dy` 与归一化均依赖它。
- **不匹配时立即停止操作并向用户报告差异（字段 / 期望 / 实测），经用户确认后再继续**：不得为套用数据而修改已有 `case` 的常数。
- 按 `constant.py` 文件头注释「Add a case block for each run」**新增**独立 `case`：只在工作副本的 `constant.py` 中新增，原仓库保持零改动，并写入交接文档。

## Ψ 在节点上

- `Psi` 与 `data.xN/yN` 是 `(nx+1, ny+1)` 节点量；`data.x/y` 是 `(nx, ny)` 格心量。
- 绘制 Ψ 等值线使用 `xN/yN`，重联点 `point=(i, j)` 按节点索引；`rate.py` 默认 `(nx//2, ny//2)`，合法范围为 `0..nx`、`0..ny`。不得与格心数组混用。
- 需要格心 Ψ 时，取相邻四节点的平均值。
