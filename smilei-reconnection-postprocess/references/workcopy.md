# 零改动扩展：回正与工作副本

## 决策

- 仅改 `__main__` 参数 → 回正 + patch。
- 需改 `constant.py`/`smilei.py`/`get_reconnection_data` 或新增脚本 → 工作副本。
- 默认回正，仅用户明确要求保留时保留；两者均不保留原仓库改动，处理与产物位置记入交接。

## 一、修改后立即回正

适用：仅改原仓库 `Recon2D.py`/`rate.py` 的 `__main__` 参数。

- 出图后立即 `git checkout -- <文件>`；未跟踪新文件删除或移入交付目录。
- 需保留先 `git diff > <交付目录>/repo-changes.patch`（或写入交接），是否纳入版本控制由用户决定。
- 回正后外部仓库 `git status --short` 与使用前一致；不 commit/push。
- 仅调数据参数时同步保持 `references/style.md` 样式基线；不得借回正前修改换色图、字号或版式。

## 二、工作副本

适用：新增 `case`、改 `constant.py`/`smilei.py`/`get_reconnection_data`、新增物理量或图型/脚本。

- 复制 `utils/`、`scripts/`、`colormap/`（排除 `__pycache__`）到 `.tmp/<task-slug>/` 作临时副本（结束删除），或到 `HANDOVER/<topic>/` 作交付副本。
- 仅在副本中改 `constant.py`、`__main__` 或新增物理量/脚本。改 `constant.py` 按「Add a case block for each run」新增独立 `case`，不改已有 `case`；整份复制后改参数不属复写仓库函数。
- 副本须原样带 `colormap/`（含 `rainbow2.npy`）：`utils.set_colormap` 按副本 `utils.py` 上级目录查找，不读原仓库色表，也不由 `.rgb` 生成 `.npy`。

## 驱动导入与自证

使用工作副本时，驱动开头：

```python
import sys
sys.path.insert(0, r"<副本>\scripts")
sys.path.insert(0, r"<副本>\utils")
```

- 两个 `sys.path.insert` 让 `utils`/`smilei`/`constant` 从副本导入；`paths.pth` 指向原仓库，但被其顺序覆盖。
- 打印 `utils.__file__` 与 `constant.idCase` 验证导入来源与算例。
- 用原仓库时仅将 `r"C:\Users\shiha\Documents\Files\Python\scripts"` 插入 `sys.path` 再 import。
- `Smilei2D(frame, fileDir=..., cacheDir=...)` 每帧构造一次；缓存规则见 `SKILL.md` 硬约束，驱动位置见 §6。
- 绘图前调 `utils.set_colormap("rainbow2")`，可核对 `plt.rcParams["image.cmap"] == "my_rainbow2"`；`pcolormesh` 不传 `cmap=`。

## 新物理量 / 新图型

- 仅在副本或交付副本修改，不改原仓库。
- `get_reconnection_data` 新增 `case "<名字>":`，按坐标约定从 `data` 取值并写 `strBar = r"\(...\)"`。
- 新派生量先在 `smilei.py` 补 `calc_*`，再在分支调用；分支内不滤波，统一经 `imgaussfilt` 出口。
- 新图型在副本 `scripts/` 按 `references/style.md` 同类基线新增脚本：flat import、`utils.*`、`__main__` 参数块、PDF+PNG；保留 `rainbow2`、双轴蓝/红、内向刻度、字号与 figsize。辅助函数按图型复用：标量场调 `set_colormap`、`label_adjust`、`colorbar_adjust`；双纵轴曲线调 `set_colormap`、`label_adjust`、`set_twinx`；平滑经 `imgaussfilt`，不得为凑调用加无关色条、右轴或滤波。
- 无同类参考时至少调 `utils.set_colormap("rainbow2")` 并按图型复用适用函数；依据与偏离写入交接并报用户确认。
- 本技能不补物理量清单；运行主技能要求的契约测试。需同步仓库 README 时在副本修改或随 patch 更新。
