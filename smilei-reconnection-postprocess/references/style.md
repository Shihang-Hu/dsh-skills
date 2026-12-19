# 绘图风格基线

函数复用与样式一致同属交付要求。单帧 2D 场图以 `scripts/Recon2D.py` 为基线，重联率图以 `scripts/rate.py` 为基线，色图与 rc 参数由 `utils.set_colormap` 配置。驱动仅可调整与数据相关的参数；样式常数保持基线值，必要偏离须在交接文档中说明依据与范围，并提请用户确认。

## 色图与 rc 环境

- 每个绘图驱动在导入 `matplotlib.pyplot` 后、创建图形与绘制首个标量场前调用 `utils.set_colormap("rainbow2")`。仓库脚本写作 `utils.set_colormap()`，默认参数即 `"rainbow2"`，两者等效；驱动统一显式传参。
- 调用效果：从 `utils.py` 上级目录的 `colormap/rainbow2.npy` 读取色表，注册名称 `my_rainbow2`，并设置 `rcParams["image.cmap"]="my_rainbow2"`、`axes.formatter.use_mathtext=True`、`axes.formatter.limits=[-3, 3]`、`figure.dpi=300`。
- 2D 标量场通过 `ax.pcolormesh(data.x, data.y, value, vmin=vMin, vmax=vMax, rasterized=True)` 绘制，**不得传 `cmap=`**，由 `image.cmap` 提供 `my_rainbow2`。`rainbow2` 未注册为色图名，传 `cmap="rainbow2"` 会触发 `ValueError`；`viridis`、`jet`、`rainbow` 等内置色图均不符合基线。
- 调用 `set_colormap` 后不得再以 `cmap=`、`rcParams["image.cmap"]`、`plt.rcdefaults()`、`plt.style.use(...)` 等方式覆盖色图或格式化参数。重联率图为纯曲线图，不读取色图，但仍调用 `set_colormap("rainbow2")` 以统一 rc 环境。
- `rainbow2.npy` 为 `(211, 3)`、取值 `[0, 1]` 的 RGB 表，色序由紫蓝经青、绿、黄、橙红过渡至紫红。PNG 核对时以色条呈现该色序为准；色条不出现 `viridis` 的深紫—青绿—黄或 `jet` 的深蓝—青—黄—红。
- 工作副本必须原样包含 `colormap/`（含 `rainbow2.npy`）；`set_colormap` 按 `utils.py` 所在副本的上级目录解析 `colormap/`，不读取原仓库目录。

## 单帧 2D 场图（基线：`scripts/Recon2D.py`）

| 项目 | 基线写法 |
|---|---|
| 图形 | `fig, ax = plt.subplots(figsize=[16, 9], tight_layout=True)`；`ax.set_aspect("equal")` |
| 场量网格 | `pcm = ax.pcolormesh(data.x, data.y, value, vmin=vMin, vmax=vMax, rasterized=True)`，不传 `cmap`、`shading` |
| Ψ 等值线 | `psiLevels = data.psi_levels(50)`；`ax.contour(data.xN, data.yN, data.Psi, psiLevels, colors="k", linestyles="-")` |
| 轴范围与刻度 | `utils.label_adjust(ax, xMin, xMax, yMin, yMax, xNum=5, yNum=5, ticksSize=26, xLabel=r"\(x/d_\mathrm{i}\)", xLabelSize=30, yLabel=r"\(z/d_\mathrm{i}\)", yLabelSize=30)` |
| 色条 | `utils.colorbar_adjust(ax, pcm, loc="right", size=0.3, pad=0.1, strBar=strBar, strSize=30, ticks=np.linspace(vMin, vMax, 5), ticksSize=26)` |
| 时间标签 | `ax.text(0.98, 0.98, (r"\(\Omega_\mathrm{i}t=" f"{data.t:.1f}" r"\)"), fontsize=30, transform=ax.transAxes, ha="right", va="top", bbox={"facecolor": "white"})` |
| 保存 | 同次运行由同一脚本直接写出 PDF 与 PNG，均用 `bbox_inches="tight"`；PNG 约 110 dpi，PDF 为交付矢量件 |

- 黑色实线 Ψ 等值线叠加于填色场之上，坐标使用节点量 `xN/yN`；轴标固定为 `x/d_i`、`z/d_i`，色标标签取自 `get_reconnection_data` 返回的 `strBar`。
- 刻度由 `label_adjust`、`colorbar_adjust` 设置为朝内；色条位于右侧，刻度在色条右侧。
- 允许随数据调整：帧、量名、`xMin/xMax`、`yMin/yMax`、`vMin/vMax`、色条刻度（保持 `np.linspace(vMin, vMax, 5)`）、`strBar`、时间值 `data.t` 与输出路径。`xNum/yNum` 仅在刻度标签因范围变化而重叠时调整。
- 保持不变：`figsize`、`tight_layout`、等比例坐标、`rasterized=True`、色图、`psi_levels(50)` 与黑色实线样式、各字号（30/26）、色条位置与尺寸、时间标签位置与白底边框。

## 重联率图（基线：`scripts/rate.py`）

| 项目 | 基线写法 |
|---|---|
| 图形 | `fig, ax = plt.subplots(figsize=[10, 6], tight_layout=True)` |
| 双轴与配色 | `axL, axR = utils.set_twinx(ax)`；`axL.plot(t, psi, c="b", lw=2)`；`axR.plot(t, rate, c="r", lw=2)` |
| 左轴标签与刻度 | `utils.label_adjust(axL, xMin, xMax, psiMin, psiMax, xNum=xNum, yNum=yNum, ticksSize=22, xLabel=r"\(\Omega_\mathrm{i}t\)", xLabelSize=26, yLabel=r"\(\Psi/(B_{0}d_\mathrm{i})\)", yLabelSize=26)` |
| 右轴标签与刻度 | `utils.label_adjust(axR, xMin, xMax, rateMin, rateMax, xNum=xNum, yNum=yNum, ticksSize=22, xLabel="", xLabelSize=26, yLabel=r"\(\frac{\mathrm{d}\Psi}{\mathrm{d}t}/(V_\mathrm{A}B_{0})\)", yLabelSize=26)` |
| 首刻度对齐 | `axL.get_yticklabels()[0].set_verticalalignment("bottom")`；`axR.get_yticklabels()[0].set_verticalalignment("bottom")` |
| 保存 | 同次运行由同一脚本直接写出 PDF 与 PNG，均用 `bbox_inches="tight"`；PNG 约 110 dpi，PDF 为交付矢量件 |

- `set_twinx` 默认左轴蓝色、右轴红色，同时作用于纵轴标签与刻度颜色；Ψ 曲线为蓝色、`dΨ/dt` 曲线为红色，线宽均为 2。
- 允许随数据调整：`frameStep`、`point`、`xMin/xMax`、`psiMin/psiMax`、`rateMin/rateMax`、`xNum/yNum`（默认 6/5）与输出路径；右轴 `xLabel=""` 保持不变。
- 保持不变：`figsize`、`tight_layout`、双轴配色与线宽、各字号（22/26）、内向刻度、首刻度垂直对齐及右轴不重复横轴标题。

## 新图型与扩展

- 先按 `references/workcopy.md` 在工作副本中新增脚本或派生量，不修改原仓库。辅助函数按图型复用：所有绘图驱动调用 `set_colormap` 与 `label_adjust`；标量场图调用 `colorbar_adjust`；双纵轴曲线图调用 `set_twinx`；数据平滑统一经 `imgaussfilt`。不得复制其实现或色表，不得为凑齐调用而添加无关色条、右轴或滤波。
- 有同类参考时沿用对应基线：标量场图沿用 2D 场图基线并使用 `rainbow2`；双纵轴曲线图沿用重联率图基线，左轴蓝色、右轴红色，刻度朝内。其余风格沿用本机 `~/.matplotlib/matplotlibrc`（`text.usetex: True`、衬线字体 Computer Modern Roman）与仓库脚本字号约定。
- 无同类参考时，至少调用 `utils.set_colormap("rainbow2")`，标量场使用 `rainbow2`，并按图型复用适用的 `label_adjust`、`colorbar_adjust`、`set_twinx`；不得改用其他色图、外向刻度或无衬线默认样式。采用依据与必要偏离写入交接文档，并提请用户确认。
- 远程无 LaTeX 的预览 PNG 不属于交付件，不纳入风格一致性判定；最终 PDF 须按主文档在本地重新生成并核对。
