# 脚本自测（ssh-remote-ops 参考资料）

改脚本后在技能目录运行，纯本地、不建立连接，Windows / macOS / Linux 都能跑：

```sh
python -m unittest discover -s "$S" -p "test_*.py"
python "$S/keepalive_ssh.py" testhost --dry-run
```

- 重连与退避用假 ssh / 假等待，不等真实间隔。
- 口令助手脚本用伪造的 `osascript` / `zenity` 等测，不弹窗；没有 `sh` / `bash` 的机器自动跳过这组（Windows 上用的是 Git for Windows 自带的 bash）。
- 单测不读 `LOCAL_HOSTS.md`、不连任何主机、不碰 `~/.ssh/config`。
