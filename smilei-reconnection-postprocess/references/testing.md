# 契约测试与 `SMILEI_REPO`

## 何时运行

修改 `get_reconnection_data` 的 `case`/`strBar`、`smilei.py` 接口、`utils.set_colormap` 等绘图辅助函数或本技能测试后，在技能仓库根目录 `C:\Users\shiha\.dsh\skills` 下运行：

```powershell
python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"
```

- 未设 `SMILEI_REPO` 时默认核对原仓库 `C:\Users\shiha\Documents\Files\Python`。
- 若该仓库不存在（缺少 `utils/smilei.py`），测试类会整体自动跳过；**跳过不等于断言通过**，汇报时须如实写出 skipped 数。

## 检查范围

- **接口**：仅检查存在与可调用性，不锁定实现。`utils` 的 5 个绘图辅助函数可绑定驱动现有调用（`set_colormap("rainbow2")`、`label_adjust`/`colorbar_adjust` 的关键字、`set_twinx(ax)`、`imgaussfilt(value)`；允许新增可选参数、`**kwargs`、位置参数改名）；`Smilei2D(...)` 可绑定带 `index`、`fileDir`、`cacheDir`、`useCache`、`moments` 的构造调用，`Smilei2D.iterations` 与 `constant` 的 11 个必要属性存在；`reconnection_rate` 可位置传参且 `point` 默认 `None`。不检查源码字面量、完整参数名/顺序或 `staticmethod` 写法。
- **标签**：除 `case _:` 默认分支外，每个 `case` 恰好赋一次 `strBar`，值为 `\(...\)` 形式的字符串常量；细则见 `references/labels.md`。
- **样式**：`utils.set_colormap()` 与 `utils.set_colormap("rainbow2")` 均将 `rcParams["image.cmap"]` 设为 `my_rainbow2`、`figure.dpi` 设为 300、`axes.formatter.use_mathtext` 设为 `True`、`axes.formatter.limits` 设为 `[-3, 3]`；已注册的 `my_rainbow2` 色表与仓库 `colormap/rainbow2.npy` 一致，未传 `cmap` 的 `pcolormesh` 默认取用 `my_rainbow2`。测试结束后恢复原 rcParams 与色图注册表。

## 指向工作副本

若使用工作副本修改了 `utils/` 或 `scripts/`，则应核对副本中的改动：将 `SMILEI_REPO` 指向直接包含 `utils/`、`scripts/` 的副本根目录（如 `.tmp/<task-slug>/`），而非其上级目录，再运行同一条命令。

POSIX：

```bash
SMILEI_REPO="<副本根>" python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"
```

PowerShell：

```powershell
$env:SMILEI_REPO = "<副本根>"; python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"; Remove-Item Env:SMILEI_REPO
```

PowerShell 末尾的 `Remove-Item Env:SMILEI_REPO` 用于清理本次环境变量，避免污染后续命令。
