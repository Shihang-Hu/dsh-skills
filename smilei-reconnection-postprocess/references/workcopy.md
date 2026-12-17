# 零改动扩展：回正与工作副本

## 决策

- 只改 `__main__` 参数 → 回正 + patch。
- 需要改 `constant.py`/`smilei.py`/`get_reconnection_data` 或加脚本 → 工作副本。
- 默认回正，用户明说要留才留；两法都不留原仓库改动，并在交接文档记录处理方式与产物位置。

## 做法一：改后立即回正

适用：只改原仓库 `Recon2D.py`/`rate.py` 的 `__main__` 参数。

- 出图后立即回正：`git checkout -- <文件>`；未跟踪新增文件删除或移入交付目录。
- 有保留价值先 `git diff > <交付目录>/repo-changes.patch`（或贴进交接文档），是否落库由用户决定。
- 回正后核对外部仓库 `git status --short` 与使用前一致，不 commit/push。

## 做法二：工作副本

适用：新增 `case`、修改 `constant.py`/`smilei.py`/`get_reconnection_data`、新增物理量或新图型/脚本。

- 复制原仓库 `utils/`、`scripts/`、`colormap/`（排除 `__pycache__`）到 `.tmp/<task-slug>/`（临时，结束删除）或 `HANDOVER/<topic>/`（交付）。
- 只在副本改 `constant.py`（按「Add a case block for each run」新增独立 `case`，不改已有 case）、`__main__`，或加新量/新脚本。整份复制改参数不算「复写仓库函数」。
- 副本必须带 `colormap/`：`utils.set_colormap` 按 `utils.py` 上级目录查找它。

## 驱动导入与自证

用工作副本时，驱动开头：

```python
import sys
sys.path.insert(0, r"<副本>\scripts")
sys.path.insert(0, r"<副本>\utils")
```

- 两个 `sys.path.insert` 使 `utils`/`smilei`/`constant` 都从副本导入（`paths.pth` 指向原仓库，由 `sys.path` 顺序覆盖）。
- 打印 `utils.__file__` 与 `constant.idCase` 自证导入来源与算例。
- 用原仓库时只插 `r"C:\Users\shiha\Documents\Files\Python\scripts"` 到 `sys.path` 后 import。
- `Smilei2D(frame, fileDir=..., cacheDir=...)` 每帧构造一次；缺省缓存与零足迹见 SKILL.md 的硬约束，驱动位置见交付章节。

## 新物理量 / 新图型

- 同样只在工作副本（或交付副本）中做，不改原仓库。
- `get_reconnection_data` 加 `case "<名字>":`，按坐标约定从 `data` 取值并写 `strBar = r"\(...\)"`。
- 新派生量先在 `smilei.py` 补 `calc_*`，在分支调用；不在分支内滤波（统一经 `imgaussfilt` 出口）。
- 新图型在仓库 `scripts/` 按现有风格加脚本：flat import、`utils.*`、`__main__` 参数块、PDF+PNG。
- 本技能不补量清单；跑主技能要求的契约测试。仓库 README 若需同步，也改在副本或随 patch。
