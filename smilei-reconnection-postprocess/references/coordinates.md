# 坐标变换与符号（严格）

## 约定与基矢

- 模拟系 S：Smilei 网格的 x–y 平面，z 为不变维。
- 重联系 R：重联平面 x–z，面外 y（与 `input.py` 所称「论文坐标」同一约定）。
- 基矢：`e_x^R=e_x^S`、`e_y^R=−e_z^S`、`e_z^R=e_y^S`；即将 S 的基矢量绕 x 轴旋转 −90°（正常旋转，右手系，det=+1）。
- 同一矢量在 R 基下的分量：`(V_x,V_y,V_z)_R = (V_x,−V_z,V_y)_S`。
- 极矢量（E、v、J）与轴矢量（B）在正常旋转下同规则变换；标量（n、T、J·E、|B|）不变。

## 7 条分量恒等式

以下由变换式导出：

- `B_y^R=−B_z^S`
- `B_z^R=B_y^S`
- `E_z^R=E_y^S`
- `E_y^R=−E_z^S`
- `J_y^R=−J_z^S`
- `V_z^R=V_y^S`
- `V_y^R=−V_z^S`

## `input.py` 的 `vz`

`input.py` 头部将面外漂移记作 `vz`，按本约定对应 R 系 `v_y`（`V_y^R=−V_z^S`；`vez_drift=-Ve` 即模拟 z 分量反号）。读取 namelist 时以本页推导为准。

## 作图

- 横轴 `data.x`（=S_x=R_x），纵轴 `data.y`（=S_y=R_z）；数组不翻转、不转置。
- 负号只加在面外分量的取值上（如 `−B_z^S→B_y^R`、`−E_z^S→E_y^R`、`−J_z^S→J_y^R`）。
- 轴标 `\(x/d_\mathrm{i}\)`、`\(z/d_\mathrm{i}\)`，纵轴不标 y。
- 符号以 `get_reconnection_data` 为准；若与上述推导不一致，按 SKILL.md §0 停止操作并向用户报告差异（字段 / 期望 / 实测），经用户确认后再继续。
