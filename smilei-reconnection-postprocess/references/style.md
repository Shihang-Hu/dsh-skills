# 绘图风格基线

函数复用与样式一致均为交付条件。单帧 2D 图基线 `scripts/Recon2D.py`，重联率图基线 `scripts/rate.py`，色图与 rc 由 `utils.set_colormap` 配置。驱动仅可调数据相关参数；样式常数保持基线，偏离须在交接说明依据与范围并报用户确认。

## 色图与 rc

- 每驱动在导入 `matplotlib.pyplot` 后、建图与绘制首个标量场前调用 `utils.set_colormap("rainbow2")`；仓库脚本无参调用等价（默认 `"rainbow2"`），驱动统一显式传参。
- 效果：读 `utils.py` 上级目录的 `colormap/rainbow2.npy`，注册 `my_rainbow2`，设 `rcParams["image.cmap"]="my_rainbow2"`、`axes.formatter.use_mathtext=True`、`axes.formatter.limits=[-3, 3]`、`figure.dpi=300`。
- 2D 标量场用 `ax.pcolormesh(data.x, data.y, value, vmin=vMin, vmax=vMax, rasterized=True)`，**禁传 `cmap=`**，由 `image.cmap` 提供 `my_rainbow2`。`rainbow2` 未注册，`cmap="rainbow2"` 抛 `ValueError`；`viridis`、`jet`、`rainbow` 不符合基线。
- 调用后不得以 `cmap=`、`rcParams["image.cmap"]`、`plt.rcdefaults()`、`plt.style.use(...)` 覆盖色图或格式化参数。重联率图为纯曲线，不读色图，仍调用 `set_colormap("rainbow2")` 统一 rc。
- `rainbow2.npy`：`(211, 3)`、`[0, 1]` RGB，色序紫蓝→青→绿→黄→橙红→紫红。PNG 色条须呈此序，不得为 `viridis`（深紫—青绿—黄）或 `jet`（深蓝—青—黄—红）。
- 工作副本须原样含 `colormap/`（含 `rainbow2.npy`）；`set_colormap` 解析副本 `utils.py` 上级目录，不读原仓库。

## 单帧 2D 场图（基线：`scripts/Recon2D.py`）

| 项目 | 基线写法 |
|---|---|
| 图形 | `fig, ax = plt.subplots(figsize=[16, 9], tight_layout=True)`；`ax.set_aspect("equal")` |
| 场量网格 | `pcm = ax.pcolormesh(data.x, data.y, value, vmin=vMin, vmax=vMax, rasterized=True)`，不传 `cmap`、`shading` |
| Ψ 等值线 | `psiLevels = data.psi_levels(50)`；`ax.contour(data.xN, data.yN, data.Psi, psiLevels, colors="k", linestyles="-")` |
| 轴范围与刻度 | `utils.label_adjust(ax, xMin, xMax, yMin, yMax, xNum=5, yNum=5, ticksSize=26, xLabel=r"\(x/d_\mathrm{i}\)", xLabelSize=30, yLabel=r"\(z/d_\mathrm{i}\)", yLabelSize=30)` |
| 色条 | `utils.colorbar_adjust(ax, pcm, loc="right", size=0.3, pad=0.1, strBar=strBar, strSize=30, ticks=np.linspace(vMin, vMax, 5), ticksSize=26)` |
| 时间标签 | `ax.text(0.98, 0.98, (r"\(\Omega_\mathrm{i}t=" f"{data.t:.1f}" r"\)"), fontsize=30, transform=ax.transAxes, ha="right", va="top", bbox={"facecolor": "white"})` |
| 保存 | 同一脚本同次直接写出 PDF 与 PNG，均 `bbox_inches="tight"`；PNG 约 110 dpi，PDF 为交付矢量件 |

- 黑色实线 Ψ 等值线叠于填色场之上，用节点量 `xN/yN`；轴标固定 `x/d_i`、`z/d_i`；色标标签取 `get_reconnection_data` 的 `strBar`。
- `label_adjust`、`colorbar_adjust` 将刻度设为朝内；色条居右，刻度在右。
- 可调数据项：帧、量名、`xMin/xMax`、`yMin/yMax`、`vMin/vMax`、色条刻度（仍 `np.linspace(vMin, vMax, 5)`）、`strBar`、`data.t`、输出路径；`xNum/yNum` 仅当范围变化致刻度标签重叠时调整。
- 固定：`figsize`、`tight_layout`、等比例坐标、`rasterized=True`、色图、`psi_levels(50)` 与黑实线、字号（30/26）、色条位置与尺寸、时间标签位置与白底。

## 重联率图（基线：`scripts/rate.py`）

| 项目 | 基线写法 |
|---|---|
| 图形 | `fig, ax = plt.subplots(figsize=[10, 6], tight_layout=True)` |
| 双轴与配色 | `axL, axR = utils.set_twinx(ax)`；`axL.plot(t, psi, c="b", lw=2)`；`axR.plot(t, rate, c="r", lw=2)` |
| 左轴标签与刻度 | `utils.label_adjust(axL, xMin, xMax, psiMin, psiMax, xNum=xNum, yNum=yNum, ticksSize=22, xLabel=r"\(\Omega_\mathrm{i}t\)", xLabelSize=26, yLabel=r"\(\Psi/(B_{0}d_\mathrm{i})\)", yLabelSize=26)` |
| 右轴标签与刻度 | `utils.label_adjust(axR, xMin, xMax, rateMin, rateMax, xNum=xNum, yNum=yNum, ticksSize=22, xLabel="", xLabelSize=26, yLabel=r"\(\frac{\mathrm{d}\Psi}{\mathrm{d}t}/(V_\mathrm{A}B_{0})\)", yLabelSize=26)` |
| 首刻度对齐 | `axL.get_yticklabels()[0].set_verticalalignment("bottom")`；`axR.get_yticklabels()[0].set_verticalalignment("bottom")` |
| 保存 | 同一脚本同次直接写出 PDF 与 PNG，均 `bbox_inches="tight"`；PNG 约 110 dpi，PDF 为交付矢量件 |

- `set_twinx` 默认左蓝右红，同时作用于纵轴标签与刻度；Ψ 蓝、`dΨ/dt` 红，线宽均 2。
- 可调：`frameStep`、`point`、`xMin/xMax`、`psiMin/psiMax`、`rateMin/rateMax`、`xNum/yNum`（默认 6/5）、输出路径；右轴 `xLabel=""` 不变。
- 固定：`figsize`、`tight_layout`、双轴配色与线宽、字号（22/26）、内向刻度、首刻度垂直对齐、右轴无重复横轴标题。

## 新图型与扩展

- 新增脚本或派生量先按 `references/workcopy.md` 用工作副本，不改原仓库。辅助函数按图型复用：全部驱动调 `set_colormap`、`label_adjust`；标量场加 `colorbar_adjust`；双纵轴曲线加 `set_twinx`；平滑经 `imgaussfilt`。不得复制实现或色表，不得为凑调用加无关色条、右轴或滤波。
- 有同类参考沿用基线：标量场用 2D 基线及 `rainbow2`；双纵轴曲线用重联率基线（左蓝右红、内向刻度）；其余沿用 `~/.matplotlib/matplotlibrc`（`text.usetex: True`、Computer Modern Roman 衬线）与仓库字号约定。
- 无同类参考：至少调 `utils.set_colormap("rainbow2")`，标量场用 `rainbow2`，按图型复用 `label_adjust`、`colorbar_adjust`、`set_twinx`；禁其他色图、外向刻度或默认无衬线。采用依据与偏离写入交接并报用户确认。
- 远端无 LaTeX 的预览 PNG 非交付件，不纳入风格一致性判定；最终 PDF 须在本地重新生成核对。
