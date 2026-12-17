# 零改动扩展：回正与工作副本

## 决策

- 仅修改 `__main__` 参数 → 回正 + patch。
- 需要修改 `constant.py`/`smilei.py`/`get_reconnection_data` 或新增脚本 → 使用工作副本。
- 默认回正，仅在用户明确要求保留时才保留；两种做法均不保留原仓库改动，并在交接文档记录处理方式与产物位置。

## 做法一：修改后立即回正

适用：仅修改原仓库 `Recon2D.py`/`rate.py` 的 `__main__` 参数。

- 生成图像后立即执行回正命令：`git checkout -- <文件>`；未跟踪的新增文件应删除或移入交付目录。
- 有保留价值时，先保存 `git diff > <交付目录>/repo-changes.patch`（或粘贴到交接文档），是否纳入版本控制由用户决定。
- 回正后核对外部仓库 `git status --short` 与使用前一致，且不执行 commit/push。

## 做法二：工作副本

适用于新增 `case`、修改 `constant.py`/`smilei.py`/`get_reconnection_data`、新增物理量或新图型/脚本。

- 复制原仓库的 `utils/`、`scripts/`、`colormap/`（排除 `__pycache__`）到 `.tmp/<task-slug>/`，作为临时副本并在结束后删除；或复制到 `HANDOVER/<topic>/` 作为交付副本。
- 仅在副本中修改 `constant.py`、`__main__`，或新增物理量 / 脚本。修改 `constant.py` 时按「Add a case block for each run」新增独立 `case`，不修改已有 `case`。整份复制后修改参数不属于「复写仓库函数」。
- 副本必须带 `colormap/`：`utils.set_colormap` 按 `utils.py` 上级目录查找它。

## 驱动导入与自证

用工作副本时，驱动开头：

```python
import sys
sys.path.insert(0, r"<副本>\scripts")
sys.path.insert(0, r"<副本>\utils")
```

- 两个 `sys.path.insert` 使 `utils`/`smilei`/`constant` 均从副本导入；`paths.pth` 指向原仓库，但会被 `sys.path` 的顺序覆盖。
- 打印 `utils.__file__` 与 `constant.idCase`，以验证导入来源与算例。
- 使用原仓库时，仅将 `r"C:\Users\shiha\Documents\Files\Python\scripts"` 插入 `sys.path`，再执行 import。
- `Smilei2D(frame, fileDir=..., cacheDir=...)` 每帧构造一次；缺省缓存与零足迹见 SKILL.md 的硬约束，驱动位置见交付章节。

## 新物理量 / 新图型

- 同样仅在工作副本或交付副本中进行，不修改原仓库。
- `get_reconnection_data` 新增 `case "<名字>":`，按坐标约定从 `data` 取值并写 `strBar = r"\(...\)"`。
- 新派生量先在 `smilei.py` 中补充 `calc_*`，再在分支中调用；不得在分支内滤波，统一经 `imgaussfilt` 出口。
- 新图型在仓库 `scripts/` 按现有风格新增脚本：flat import、`utils.*`、`__main__` 参数块、PDF+PNG。
- 本技能不补充物理量清单；运行主技能要求的契约测试。仓库 README 若需同步，也应在副本中修改或随 patch 一并更新。
