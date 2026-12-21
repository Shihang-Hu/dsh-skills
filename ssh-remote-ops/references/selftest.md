# 脚本自测（ssh-remote-ops）

修改脚本后在技能目录运行；测试仅在本地执行，不建立连接，适用于 Windows/macOS/Linux：

```sh
python -m unittest discover -s "$S" -p "test_*.py"
python "$S/keepalive_ssh.py" testhost --dry-run
```

- 重连与退避测试用模拟 ssh 与等待逻辑，不等待实际重试间隔。
- 口令助手以伪造 `osascript`/`zenity` 等测试，不弹窗。Windows 优先用 Git for Windows 自带 bash；PATH 中 `bash.exe` 若为 WSL 启动器则跳过该候选。未找到可用 `sh`/`bash` 时自动跳过该组。
- 单测不读 `LOCAL_HOSTS.md`，不连接主机，不读写 `~/.ssh/config`。
