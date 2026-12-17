# 脚本自测（ssh-remote-ops 参考资料）

修改脚本后，在技能目录中运行以下命令。测试仅在本地执行，不建立连接，适用于 Windows / macOS / Linux：

```sh
python -m unittest discover -s "$S" -p "test_*.py"
python "$S/keepalive_ssh.py" testhost --dry-run
```

- 重连与退避测试使用模拟的 ssh 与等待逻辑，不等待实际重试间隔。
- 口令助手脚本使用伪造的 `osascript` / `zenity` 等进行测试，不会弹出窗口。Windows 优先使用 Git for Windows 自带的 bash；若 PATH 中的 `bash.exe` 是 WSL 启动器则跳过该候选。未找到可用的 `sh` / `bash` 时，自动跳过该组测试。
- 单元测试不读取 `LOCAL_HOSTS.md`，不连接任何主机，既不读取也不修改 `~/.ssh/config`。
