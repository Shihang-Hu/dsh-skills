# SSH 故障排查对照（ssh-remote-ops）

`SKILL.md` §8 的完整对照表。按现象查「处理」列；文末为 `check` 状态与输出。

| 现象 | 处理 |
|---|---|
| 255 + `no such identity` | 私钥路径不存在：向用户报告，不得自动改 `~/.ssh/config` |
| 255 + `Permission denied` | 查认证方式是否含 `password`/`keyboard-interactive`，是则用 Track B（§3）；仅含 `publickey` 则确认公钥已加入 `authorized_keys` |
| 255 + `Permission denied`，私钥带口令 | BatchMode 无法输入口令：先启动 `ssh-agent`（Windows 服务默认禁用，需管理员 `Set-Service ssh-agent -StartupType Manual` + `Start-Service`；macOS/Linux 登录时通常已运行）再 `ssh-add`；也可用 Track B。口令不得写入文件 |
| 255 + `Too many authentication failures` | 候选密钥过多或反复探测触发 `MaxAuthTries`/fail2ban：立即停止，用 `-i` 指定私钥或请用户清理 agent 密钥，不反复 `check`/`run` |
| `Host key verification failed` | **立即停止并报告**：可能为系统重装或中间人攻击；绝不用 `StrictHostKeyChecking=no` |
| `Connection timed out` / `refused` / `Could not resolve` / `banner exchange` / `kex_exchange_identification` | 可能涉及网络、VPN、端口、DNS、fail2ban、sshd 过载或中间设备：请用户确认网络，停止且不重试 |
| **新连接认证后 0 字节挂起，已建立会话正常** | sshd 会话建立阻塞（故障主机见 `LOCAL_HOSTS.md`）：立即停止，保留既有会话并等健康窗口；记录时间窗、`check` 耗时与 `ssh -vvv` 时间戳并向管理员报修，不自行改 PAM 或 sshd 配置 |
| 常驻会话无提示符/卡住 | 可能处于故障窗口（§2.3），或远端在等 stdin/密码/TTY：按 §2.3 发 `SIGINT`，确认本地提示符恢复后在同一终端重跑并加 `--wait-healthy`，或按 §2.4 处理 |
| 桌面弹出 askpass 窗口（Windows「SSH 认证」/ macOS 对话框 / Linux zenity 等）而终端无 password 提示 | askpass 的预期行为（§3），在窗口输入，不要另开连接 |
| Track B 弹不出窗口：脚本报「找不到口令助手」或 ssh 提示 `ssh_askpass` 失败 | 状态行显示当前助手。未装先运行 `askpass_setup.py`；Linux 缺图形会话或 `zenity`/`kdialog`/`yad` 时安装对应组件，或用 `--askpass-helper` 指定系统 askpass；仍不可用按 §3 第 5 步人机接力 |
| `run` 命令挂起且无输出 | 远端在等 stdin/密码/TTY：用 `--tty`、`sudo -n`，加 `--timeout`，或改用常驻会话/tmux 启动 |
| `terminal_send`/`terminal_signal` 报 `The user has taken over this terminal` | 用户已接管侧边栏终端（§2.4）：只读等待，请用户点「交还给 Agent」；待 `terminal_list` 恢复 `control=agent` 后先 `terminal_read` 再发送。用户控制期间不得 `terminal_close`（仅从 agent 列表移除终端，shell 与进程继续为用户运行，此后无法交还，也不得借此抢占终端）。交还时若前台不是 shell，DSH 弹「把终端交还给 Agent？」确认框，请用户确认；能否发送依据远端屏幕，非本地前台状态 |

## `check` 的状态与输出

`check` 输出一行 JSON（字段 `host`/`status`/`exit`/`elapsed_s`/`hostname`/`user`/`stderr_tail`，stderr 只留末 3 行）与结论。退出码：`key_ok` 为 0，其他状态为 1（探测结果，非脚本异常）；本地错误（ssh 未找到或参数非法）为 2。`--connect-timeout` 默认 6（`run` 默认 10），本地总超时为该值 + 20 s。

| status | 含义 / 下一步 |
|---|---|
| `key_ok` | 密钥可用（Track A）：打开或复用常驻会话（§2） |
| `needs_interactive` | 需要密码或二次验证（Track B）：按 §3 操作 |
| `publickey_rejected` | 密钥被拒且无密码或键盘交互：确认公钥在远端 `authorized_keys`；带口令私钥且未启动 `ssh-agent` 也得到此状态（§8） |
| `missing_identity` | 配置的私钥文件不存在：请用户修复 `IdentityFile` |
| `hostkey` | 主机密钥与 `known_hosts` 不一致：**立即停止并报告**，可能为系统重装或中间人攻击 |
| `dns` / `network` | 解析或网络层失败：检查 VPN、DNS、端口、fail2ban |
| `timeout` | 本地超时；若 **stderr 为空**，更可能是 sshd 会话建立阻塞（§2.3），非网络问题 |
| `unknown` / `unknown_probe` | 无法归类或探测输出异常：用 `ssh -vv` 或 `ssh_run.py run` 人工确认 |
