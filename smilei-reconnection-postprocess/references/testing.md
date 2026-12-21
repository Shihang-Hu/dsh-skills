# 契约测试与 `SMILEI_REPO`

## 何时运行

修改 `get_reconnection_data` 的 `case`/`strBar`、`smilei.py` 接口、`utils.set_colormap` 等绘图辅助函数或本技能测试后，在技能仓库根 `C:\Users\shiha\.dsh\skills` 运行：

```powershell
python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"
```

- 未设 `SMILEI_REPO` 时核对原仓库 `C:\Users\shiha\Documents\Files\Python`。
- 仓库不存在（缺 `utils/smilei.py`）时测试类整体跳过；**跳过不等于通过**，汇报须写明 skipped 数。

## 检查范围

- **接口**：仅查存在与可调用，不锁实现。`utils` 的 5 个绘图辅助函数须可绑定驱动调用（`set_colormap("rainbow2")`，`label_adjust`/`colorbar_adjust` 的关键字，`set_twinx(ax)`，`imgaussfilt(value)`；允许新增可选参数、`**kwargs`、位置参数改名）；`Smilei2D(...)` 须可绑定含 `index`、`fileDir`、`cacheDir`、`useCache`、`moments` 的构造调用；`Smilei2D.iterations` 与 `constant` 的 11 个必要属性须存在；`reconnection_rate` 可位置传参且 `point` 默认 `None`。不查源码字面量、完整参数名/顺序或 `staticmethod` 写法。
- **标签**：除 `case _:` 外，每个 `case` 恰好赋一次 `strBar`，值为 `\(...\)` 字符串常量；见 `references/labels.md`。
- **样式**：`utils.set_colormap()` 与 `set_colormap("rainbow2")` 均使 `rcParams["image.cmap"]="my_rainbow2"`、`figure.dpi=300`、`axes.formatter.use_mathtext=True`、`axes.formatter.limits=[-3, 3]`；已注册 `my_rainbow2` 与仓库 `colormap/rainbow2.npy` 一致，未传 `cmap` 的 `pcolormesh` 默认取 `my_rainbow2`。测试后恢复原 rcParams 与色图注册表。

## 指向工作副本

工作副本改了 `utils/` 或 `scripts/` 时，`SMILEI_REPO` 指向直接含 `utils/`、`scripts/` 的副本根（如 `.tmp/<task-slug>/`），非其上级；再运行同一条命令。

POSIX：

```bash
SMILEI_REPO="<副本根>" python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"
```

PowerShell：

```powershell
$env:SMILEI_REPO = "<副本根>"; python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"; Remove-Item Env:SMILEI_REPO
```

末尾 `Remove-Item Env:SMILEI_REPO` 清理本次环境变量，避免污染后续命令。
