# 契约测试与 `SMILEI_REPO`

## 何时运行

修改 `get_reconnection_data` 的 `case`/`strBar` 或 `smilei.py` 接口后，在技能仓库根目录 `C:\Users\shiha\.dsh\skills` 下运行：

```powershell
python -m unittest discover -s smilei-reconnection-postprocess/scripts -p "test_*.py"
```

- 未设 `SMILEI_REPO` 时默认核对原仓库 `C:\Users\shiha\Documents\Files\Python`。
- 若该仓库不存在（缺少 `utils/smilei.py`），测试类会整体自动跳过；**跳过不等于断言通过**，汇报时须如实写出 skipped 数。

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
