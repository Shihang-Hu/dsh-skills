# 故障排查

- `FileNotFoundError: field diagnostic not found: ...` → 当前 `idCase` 的 `fileDir` 不可用或与数据不符（例如 Y 盘未挂载）。核对 namelist 后，在**工作副本**中新增匹配的 `case`，不修改已有 `case`，原仓库保持零改动；不得猜测目录。缺少 `Fields0.h5` 与常数错误属于两类不同问题。
- `KeyError`/`RuntimeError` 提示 binning 缺失或物种名无法识别 → 对照 namelist 检查 `MOMENTS`、`ElectronName`/`IonName`、`nstep_dump` 与 binning 输出是否同步。
- `usetex` 失败（找不到 `latex`/`dvipng`）→ 使用 `Get-Command latex,dvipng` 核对 PATH；最终本地图不得通过关闭 usetex 绕过，除非用户同意；仅允许主技能所述的远端预览例外。
- `reconnection_rate` 抛出 `ValueError` → 帧时间不递增、不等间隔、不同网格或少于 3 帧，或 `point` 越界（合法节点索引 `0..nx`、`0..ny`）；检查 `frameStep`、`point`、数据来源与常数是否一致。
- `ValueError: 'rainbow2' is not a valid value for cmap` → 仓库自定义色图注册名为 `my_rainbow2`，`rainbow2` 不是合法 `cmap` 值。调用 `utils.set_colormap("rainbow2")` 后，`pcolormesh` 不传 `cmap=`，由 `image.cmap` 提供色图。
- 图面或色条呈 `viridis`、`jet` 等非 `rainbow2` 色序 → 未调用 `utils.set_colormap("rainbow2")`，或调用后被显式 `cmap=`、`plt.rcdefaults()`、`plt.style.use(...)` 等覆盖。恢复基线调用顺序并移除覆盖；核对 `plt.rcParams["image.cmap"] == "my_rainbow2"` 与 `references/style.md`。
- `FileNotFoundError` 指向 `colormap/rainbow2.npy` → 导入的 `utils` 不在包含 `colormap/` 的仓库或工作副本中，或副本遗漏 `.npy` 文件。按 `utils.__file__` 核对来源并原样复制 `colormap/`（含 `rainbow2.npy`）；不修改原仓库，不运行 `python utils/utils.py`。
