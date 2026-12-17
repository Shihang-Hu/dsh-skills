# SSH 故障排查对照（ssh-remote-ops 参考资料）

SKILL.md §8 的完整对照表：先按现象定位，再按处理列操作；文末是 `check` 的状态与输出释义。

| 现象 | 处理 |
|---|---|
| 255 + `no such identity` | 私钥路径不存在：报告用户，不要自动改 `~/.ssh/config` |
| 255 + `Permission denied` | 看是否列 `password` / `keyboard-interactive` → Track B（§3）；仅 `publickey` 则确认公钥在 `authorized_keys` |
| 255 + `Permission denied`，私钥带口令 | BatchMode 无法输口令：启 `ssh-agent`（Windows 服务默认禁用，需管理员 `Set-Service ssh-agent -StartupType Manual` + `Start-Service`；macOS / Linux 登录时通常已在跑）再 `ssh-add`，或走 Track B；口令不进文件 |
| 255 + `Too many authentication failures` | 候选密钥过多或反复探测触发 `MaxAuthTries` / fail2ban：停手，`-i` 指定私钥或让用户清理 agent 密钥，别反复 `check` / `run` |
| `Host key verification failed` | **停止**报告：可能重装或中间人；绝不 `StrictHostKeyChecking=no` |
| `Connection timed out` / `refused` / `Could not resolve` / `banner exchange` / `kex_exchange_identification` | 网络、VPN、端口、DNS、fail2ban、sshd 过载或中间设备：让用户确认网络，停手不重试 |
| **新连接认证后 0 字节挂起，已建立会话正常** | sshd 会话建立阻塞（有此故障的主机见 `LOCAL_HOSTS.md`）：停手，保留既有会话等健康窗口；记录时间窗 / `check` 耗时 / `ssh -vvv` 时间戳向管理员报修，不自行改 PAM/sshd |
| 常驻会话无提示符 / 卡住 | 故障窗口（§2.3）或远端在等 stdin / 密码 / TTY：按 §2.3 发 `SIGINT`、确认本地提示符回来后同一终端重跑 `--wait-healthy`，或按 §2.4 |
| 桌面弹出口令助手窗口（Windows「SSH 认证」/ macOS 对话框 / Linux 的 zenity 等）而终端无 password 提示 | askpass 的预期行为（§3），窗口里输入即可，不要另开连接 |
| Track B 弹不出窗口：脚本报「找不到口令助手」，或 ssh 提示 `ssh_askpass` 失败 | 状态行会打印用的是哪个助手。没装先跑 `askpass_setup.py`；Linux 无图形会话、缺 `zenity` / `kdialog` / `yad` 就装上，或用 `--askpass-helper` 指定系统自带的 askpass；仍不行按 §3 第 5 步人机接力 |
| `run` 命令挂住无输出 | 远端在等 stdin / 密码 / TTY：`--tty`、`sudo -n`、加 `--timeout`，或改常驻会话 / tmux 启动 |
| `terminal_send` / `terminal_signal` 报 `The user has taken over this terminal` | 用户接管了侧边栏终端（§2.4）：只读等待；请用户点「交还给 Agent」，`terminal_list` 恢复 `control=agent` 后先 `terminal_read` 再发；用户控制期间不要 `terminal_close`（它只把终端从 agent 列表移除，shell 和进程继续为用户跑，之后不能再交还），也不要用它抢终端。再看：交还时若前台不是 shell，DSH 会弹「把终端交还给 Agent？」确认框，请用户确认；不要用本地前台判断能否发送，按远端屏幕判断 |

## `check` 的状态与输出

`check` 输出一行 JSON（`host` / `status` / `exit` / `elapsed_s` / `hostname` / `user` / `stderr_tail`，stderr 只留末 3 行）与结论；退出码：`key_ok` = 0，其它状态 = 1（探测结果，不是脚本异常），本地错误（ssh 未找到 / 参数非法）= 2。`--connect-timeout` 默认 6（`run` 默认 10），本地总超时 = 该值 + 20 s。

| status | 含义 / 下一步 |
|---|---|
| `key_ok` | 密钥可用（Track A）→ 开 / 复用常驻会话（§2） |
| `needs_interactive` | 需密码 / 二次验证（Track B）→ §3 |
| `publickey_rejected` | 密钥被拒且无密码 / 键盘交互：确认公钥在远端 `authorized_keys`；带口令私钥 + 未启 `ssh-agent` 也会落这里（§8） |
| `missing_identity` | 配置的私钥文件不存在：让用户修复 `IdentityFile` |
| `hostkey` | 主机密钥与 `known_hosts` 不一致：**停止**报告（重装或中间人） |
| `dns` / `network` | 解析 / 网络层失败：查 VPN、DNS、端口、fail2ban |
| `timeout` | 本地超时；**stderr 为空**更像 sshd 会话建立阻塞（§2.3），不是网络 |
| `unknown` / `unknown_probe` | 无法归类 / 探测输出异常：`ssh -vv` 或 `ssh_run.py run` 人工确认 |
