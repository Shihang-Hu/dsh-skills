# 平台差异（ssh-remote-ops 参考资料）

SKILL.md §1 仅提供结论摘要；本文件给出跨机通用对照表与机制说明。Windows 列依据实测行为整理；macOS / Linux 列依据 OpenSSH 与桌面环境的通行行为整理，尚未真机实测。更换机器后，应将实测结果记录到 `LOCAL_HOSTS.md`，不修改本文件。

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用，但本技能的脚本不配置它 |
| `rsync` | 默认未安装，使用 `scp` / `sftp` | 多数发行版预装；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled` / `Stopped`（启用需管理员，见故障排查表） | 登录时通常已由桌面启动 |
| 侧栏 / 持久终端 shell | agent 的 `terminal_*` 终端按 profile 的 `shellCandidates` 选择（默认 `zsh, bash, fish, pwsh, powershell, cmd`）；查找未命中的候选会被跳过。Microsoft Store 版 PowerShell 7 的 App Execution Alias 即属于此类，只有在 profile 中写入带版本号的 MSIX 绝对路径才会被选中，否则回退到 `powershell.exe` 5.1 | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity` / `kdialog` / `yad`；或系统自带 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧一致：脚本的每次 `ssh` / `scp` 调用都会新建连接，**会话复用仅通过侧边栏常驻会话实现**；两侧均支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（要求 OpenSSH ≥ 8.4，见 SKILL.md §3）；本地相对路径 `./x` 在两种 shell 中均可使用。

## 持久终端 shell 的解析

终端侧会对每个候选依次调用 `resolveShell` → `subprocess.resolveExecutable`（依据 DSH 0.2.2-rc.5 源码）。Microsoft Store 版 PowerShell 7 仅提供 App Execution Alias，会被判定为未找到并跳过，因此回退到 `powershell.exe` 5.1；`pwsh` 工具采用另一条解析路径（`lstat`），能够识别该 alias，因此可使用 7.x。解决方法：在 profile 的 `cordis.patch.yml` 中为 `terminal-controller` 配置 `shellCandidates`，并将带版本号的 MSIX 绝对路径置于 `powershell` 之前。Store 升级后目录名中的版本号会变化，旧路径失效时会**静默回退到 5.1**，因此打开终端后应先核对版本。通过 MSI 安装的 PowerShell 7（`C:\Program Files\PowerShell\7`）无需此配置，终端可直接使用 7.x。各机器的实际版本、配置路径与核对日期记入 `LOCAL_HOSTS.md`；本地命令按实测 shell 的语法编写。

**谨慎使用 `Select-Object`**：脚本按 UTF-8 输出，而 PowerShell 管道按 `[Console]::OutputEncoding`（中文 Windows 为 gb2312，7.x 亦然）解码原生输出，接入 `Select-Object` 会导致中文乱码；`-First` 提前停止管道时会中止脚本，PowerShell 5.1 与 7.x 的退出码和报错各不相同。直接输出到控制台时正常；需要截断时应使用脚本自带的 `--tail`。

## Track B 口令助手

`askpass_setup.py` 每台机器安装一次；更换机器或助手源码更新后重新运行，会覆盖旧版。使用自定义 `--out PATH` 安装到非默认位置时，`--askpass` 无法自动发现该助手，须同时传入 `--askpass-helper PATH`。

| 平台 | 助手 | 默认落点 |
|---|---|---|
| Windows | `scripts/askpass_gui.cs`，使用系统自带的 .NET Framework `csc` 编译为 `askpass.exe`（WinForms 置顶窗口，无需安装 SDK） | `%LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe` |
| macOS | `scripts/askpass_gui.sh`：`osascript` 对话框（系统自带） | `$XDG_DATA_HOME/dsh/ssh-askpass/askpass.sh`（默认 `~/.local/share/` 下） |
| Linux | 同一脚本：`zenity` → `kdialog` → `yad`，选择第一个已安装的 | 同上 |

助手不含凭证，也不写入日志；密码输入遮码，验证码不遮码。**优先使用由本仓库源码生成或编译的助手**，避免使用可能截获口令的来路不明程序。本仓库助手不存在时，macOS / Linux 会自动回退到系统自带的 askpass；回退同样会获取口令，发现回退时应立即告知用户。Windows 助手已实测可用；macOS / Linux 助手尚未真机实测，单元测试仅使用伪造的 `osascript` / `zenity` 验证参数与失败路径。

查找顺序：`--askpass-helper <路径>` → 已有的环境变量 `SSH_ASKPASS` → `askpass_setup.py` 安装的助手 → 系统自带的 askpass（macOS / Linux：`ssh-askpass`、`ksshaskpass`、`lxqt-openssh-askpass` 等）。前两项指定的程序不存在时直接以退出码 `2` 结束，不会静默改用其他助手。回退时同样由用户在弹窗中输入密码 / 动态码；agent 不代输、不读取回显、不记录日志。

## 机制与实测记录

- 常驻脚本的远端启动命令按安装情况依次选择 `tmux` → `screen` → 普通登录 shell；启动失败时直接回退到普通登录 shell，正常退出后交由脚本重连。连续失败按 2 倍指数退避（起始值 `--retry-seconds`，默认 10 s；上限 `max(120, --retry-seconds)`）。
- `--wait-healthy` 在每次连接前循环执行 `ssh_run.py check`，探测间隔同样退避：故障窗口内每次 check 都会在服务端挂起一个会话，固定短间隔会反复向 sshd 堆积挂起连接。仅 `status=timeout` 可能表示故障窗口，此时继续退避；其他状态（`hostkey`、`publickey_rejected`、`needs_interactive`、`missing_identity`、`dns`、`network`、`unknown` 等）立即停止，退出码为 1。该选项依赖密钥探测，不能与 `--askpass` 同时使用。
- `--askpass` 的快速失败判定：仅当 ssh 以 255 退出且本次连接存活不足 5 分钟时才计数。长时间连接后断开同样返回 255，但不计入失败次数，以免因数次网络抖动终止常驻会话。达到 `--max-auth-failures` 时以 255 退出，并打印重新运行命令。该判定不区分弹窗取消、密码 / 验证码错误、主机密钥或网络失败。
- Ctrl+C（SIGINT）：ssh 已连接时，信号仅转发至远端，脚本继续运行并等待 ssh 退出；仅当 ssh 在 10 s 内退出，或中断发生在连接中、等待健康窗口或重连倒计时期间时，才视为用户要求停止本脚本，此时退出码为 130。
- Windows 侧边栏实测：在连接中、等待健康窗口或倒计时期间，`terminal_signal(SIGINT)` 与键入 `\x03` 等价，会一并终止本地脚本并立即返回本地提示符；已连接且远端提示符可用时，ssh 仅将信号转发至远端，本地脚本不受影响。若 10 s 内 ssh 仍在运行，即视为已转发；此分支尚未在真实主机上复测。
- macOS / Linux：`terminal_send("\x03", submit=false)` 模拟按键，ssh 原样转发至远端，本地脚本不受影响；仅在需要停止脚本时（连接中、等待健康窗口或倒计时期间）使用 `terminal_signal(SIGINT)`。已连接时它与按键一样由 ssh 转发至远端，脚本继续等待；此结论依据 OpenSSH 信号语义与脚本契约推断，尚未真机实测。
- `LOCAL_HOSTS.md` 中记录了「认证后挂起」故障的主机，该问题未能按需复现；按下 Ctrl+C 后，同样以本地提示符是否恢复作为判断依据。
