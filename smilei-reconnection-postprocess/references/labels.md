# 标签约定（`strBar`）

`strBar` 以仓库原文为准；新增或修改标签前应先阅读本页。标签使用 LaTeX 数学文本：Python 使用 `r"..."` 原始串，仓库统一以 `\(...\)` 定界（usetex 下与 `$...$` 等价；关闭 usetex 会原样显示反斜杠）。

## 字体

- 下标按含义确定字体，并非整体使用正体：说明性下标粒子 `\mathrm{e}`/`\mathrm{i}`、Alfvén `\mathrm{A}`、Boltzmann `\mathrm{B}` 使用正体，如 `\(k_\mathrm{B}T_\mathrm{e}\)`。
- 坐标分量与流动指标 `x,y,z`、`i,j,k` 为变量，保持斜体，如 `\(R_{\mathrm{e}y}\)`（e 正体、y 斜体）。
- 数字下标 `B_{0}` 不区分正斜体。

## 写法与示例

- 归一化写 `\(X/X_0\)` 形式。
- 差量用 `\Delta`，如 `\(\Delta B_{y}/B_{0}\)`。
- 矢量用 `\bm{}`（粗斜体、不加箭头），如 `\(\bm{J}_\mathrm{e}\cdot\bm{E}\)`；标量分量仍普通斜体。
- 时间写 `\(\Omega_\mathrm{i}t\)`。
- 仓库的 `Te/Ti`、`J·E` 标签仅写符号、不写分母；单位以归一化来源为准，不得自造标签。
- `data.Bg` 与 B 同单位（`B_0`）；`dBy` 已扣引导场。

## 契约测试的检查范围

`scripts/test_repo_contract.py` 用 `ast` 检查：**除 `case _:` 默认分支外，每个 `case` 恰好为 `strBar` 赋值一次**，且值为 `\(...\)` 形式的字符串常量（约定使用 `r"..."`；`ast` 仅检查值，无法识别 raw 前缀）。接口与样式的检查范围、运行方式及跳过条件见 `references/testing.md`。

- 不锁定实现：`utils` 的 5 个绘图辅助函数允许新增可选参数、`**kwargs` 或位置参数改名；`set_colormap` 的调用约定见 `references/style.md`。
