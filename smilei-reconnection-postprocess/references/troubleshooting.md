# 故障排查

- `FileNotFoundError: field diagnostic not found: ...` → 当前 `idCase` 的 `fileDir` 不可用或与数据不符（如 Y 盘未挂载）。核对 namelist 后，在**工作副本**中新增匹配的 `case`，不修改已有 `case`，原仓库保持零改动；不要猜测目录。缺少 `Fields0.h5` 与常数错误属于两类不同问题。
- `KeyError`/`RuntimeError` 提示 binning 缺失或物种名无法识别 → 对照 namelist 检查 `MOMENTS`、`ElectronName`/`IonName`、`nstep_dump` 与 binning 输出是否同步。
- `usetex` 失败（找不到 `latex`/`dvipng`）→ 使用 `Get-Command latex,dvipng` 核对 PATH；最终本地图不得通过关闭 usetex 绕过，除非用户同意；仅允许主技能所述的远端预览例外。
- `reconnection_rate` 抛出 `ValueError` → 帧时间不递增/不等间隔/不同网格/少于 3 帧，或 `point` 越界（合法节点索引 `0..nx`、`0..ny`）；检查 `frameStep`、`point`、数据来源与常数是否一致。
