# 脚本自测（ssh-remote-ops 参考资料）

改脚本后在技能目录运行，纯本地、不建立连接，Windows / macOS / Linux 都能跑：

```sh
python -m unittest discover -s "$S" -p "test_*.py"
python "$S/keepalive_ssh.py" testhost --dry-run
```

- 重连与退避用假 ssh / 假等待，不等真实间隔。
- 口令助手脚本用伪造的 `osascript` / `zenity` 等测，不弹窗；Windows 优先用 Git for Windows 自带的 bash（PATH 上的 `bash.exe` 若是 WSL 启动器则跳过它），找不到可用的 `sh` / `bash` 就自动跳过这组。
- 单测不读 `LOCAL_HOSTS.md`、不连任何主机、不碰 `~/.ssh/config`。
