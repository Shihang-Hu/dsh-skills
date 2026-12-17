# 标签约定（`strBar`）

`strBar` 原文为准；新增或修改标签时先读本页。标签是 LaTeX 数学文本：Python 写 `r"..."` 原始串，仓库统一用 `\(...\)` 定界（usetex 下与 `$...$` 等价；关闭 usetex 会原样显示反斜杠）。

## 字体

- 下标按含义定字体，不是整体正体：说明性下标粒子 `\mathrm{e}`/`\mathrm{i}`、Alfvén `\mathrm{A}`、Boltzmann `\mathrm{B}` 用正体，如 `\(k_\mathrm{B}T_\mathrm{e}\)`。
- 坐标分量与流动指标 `x,y,z`、`i,j,k` 是变量，保持斜体，如 `\(R_{\mathrm{e}y}\)`（e 正体、y 斜体）。
- 数字下标 `B_{0}` 无视正斜体。

## 写法与示例

- 归一化写 `\(X/X_0\)` 形式。
- 差量用 `\Delta`，如 `\(\Delta B_{y}/B_{0}\)`。
- 矢量用 `\bm{}`（粗斜体、不加箭头），如 `\(\bm{J}_\mathrm{e}\cdot\bm{E}\)`；标量分量仍普通斜体。
- 时间写 `\(\Omega_\mathrm{i}t\)`。
- 仓库的 `Te/Ti`、`J·E` 标签只写符号、不写分母；单位以归一化来源为准，勿自造标签。
- `data.Bg` 与 B 同单位（`B_0`）；`dBy` 已扣引导场。

## 契约测试的检查范围

`scripts/test_repo_contract.py` 用 `ast` 检查：**除 `case _:` 兜底外，每个 `case` 恰好给 `strBar` 赋一次值**，且值为 `\(...\)` 形式的字符串常量（约定写 `r"..."`；`ast` 只看值、看不出 raw 前缀）。测试还检查外部仓库函数签名、`rate.py`/`Recon2D.py` 源码字面量、`Smilei2D` 参数与常数名等接口契约。
