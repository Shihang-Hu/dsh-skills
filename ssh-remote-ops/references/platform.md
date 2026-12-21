# 平台差异（ssh-remote-ops）

`SKILL.md` §1 的完整对照与机制说明。Windows 依实测；macOS/Linux 依 OpenSSH 与桌面环境通行行为，未真机实测。换机后将实测记入 `LOCAL_HOSTS.md`，不改本文件。

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用；本技能脚本不配置 |
| `rsync` | 默认未装，用 `scp`/`sftp` | 多数发行版预装；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled`/`Stopped`（启用需管理员，见故障排查表） | 登录时通常已由桌面启动 |
| 侧栏/持久终端 shell | `terminal_*` 按 profile 的 `shellCandidates` 选择（默认 `zsh, bash, fish, pwsh, powershell, cmd`），未命中跳过。Store 版 PowerShell 7 只有 App Execution Alias，属此类；仅在 profile 写入带版本号的 MSIX 绝对路径才会选中，否则回退 `powershell.exe` 5.1 | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity`/`kdialog`/`yad`；或系统 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧一致：脚本每次 `ssh`/`scp` 调用均新建连接，**会话复用仅靠侧边栏常驻会话**；均支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（需 OpenSSH ≥ 8.4，§3）；相对路径 `./x` 通用。

## 持久终端 shell 的解析

终端对候选依次调 `resolveShell` → `subprocess.resolveExecutable`（据 DSH 0.2.2-rc.5 源码）。Store 版 PowerShell 7 仅有 App Execution Alias，被判未找到并跳过，回退 `powershell.exe` 5.1；`pwsh` 工具走 `lstat` 路径可识别该 alias，故可用 7.x。解决：在 profile `cordis.patch.yml` 为 `terminal-controller` 配置 `shellCandidates`，把带版本号的 MSIX 绝对路径置于 `powershell` 前。Store 升级改变目录版本号，旧路径失效时**静默回退 5.1**，打开终端后先核对版本。MSI 安装的 PowerShell 7（`C:\Program Files\PowerShell\7`）无需配置，终端直接用 7.x。各机实际版本、配置路径与核对日期记入 `LOCAL_HOSTS.md`；本地命令按实测 shell 语法编写。

**慎用 `Select-Object`**：脚本按 UTF-8 输出，PowerShell 管道按 `[Console]::OutputEncoding`（中文 Windows 为 gb2312，7.x 亦然）解码原生输出，接入后中文乱码；`-First` 提前停止管道会中止脚本，5.1 与 7.x 的退出码和报错不同。直接输出到控制台正常；需截断用脚本自带 `--tail`。

## Track B 口令助手

`askpass_setup.py` 每机安装一次；换机或助手源码更新后重跑，覆盖旧版。用 `--out PATH` 装到非默认位置时，`--askpass` 无法自动发现，须同时传 `--askpass-helper PATH`。

| 平台 | 助手 | 默认落点 |
|---|---|---|
| Windows | `scripts/askpass_gui.cs`，用系统自带 .NET Framework `csc` 编译 `askpass.exe`（WinForms 置顶窗，无需 SDK） | `%LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe` |
| macOS | `scripts/askpass_gui.sh`：`osascript` 对话框（系统自带） | `$XDG_DATA_HOME/dsh/ssh-askpass/askpass.sh`（默认 `~/.local/share/` 下） |
| Linux | 同一脚本：`zenity` → `kdialog` → `yad`，取首个已安装者 | 同上 |

助手不含凭证、不写日志；密码遮码，验证码不遮码。**优先用本仓库源码生成或编译的助手**，避免来源不明程序截获口令。本仓库助手不存在时 macOS/Linux 自动回退系统 askpass；回退同样获取口令，发现回退立即告知用户。Windows 助手已实测；macOS/Linux 助手尚未真机实测，单测仅以伪造 `osascript`/`zenity` 验证参数与失败路径。

查找顺序：`--askpass-helper <路径>` → 已有环境变量 `SSH_ASKPASS` → `askpass_setup.py` 安装的助手 → 系统 askpass（macOS/Linux：`ssh-askpass`、`ksshaskpass`、`lxqt-openssh-askpass` 等）。前两项程序不存在时以退出码 `2` 结束，不静默换助手。回退时同样由用户在弹窗输入密码/动态码；agent 不代输、不读回显、不记日志。

## 机制与实测记录

- 常驻脚本远端启动依次选 `tmux` → `screen` → 普通登录 shell；启动失败直接回退普通 shell，正常退出后由脚本重连。连续失败按 2 倍指数退避（起始 `--retry-seconds`，默认 10 s；上限 `max(120, --retry-seconds)`）。
- `--wait-healthy` 每次连接前循环执行 `ssh_run.py check`，探测间隔同样退避：窗口内每次 check 都会在服务端挂起会话，固定短间隔会向 sshd 堆积挂起连接。仅 `status=timeout` 可能为故障窗口，继续退避；其他状态（`hostkey`、`publickey_rejected`、`needs_interactive`、`missing_identity`、`dns`、`network`、`unknown` 等）立即停止，退出码 1。该选项依赖密钥探测，不能与 `--askpass` 同用。
- `--askpass` 快速失败：仅 ssh 以 255 退出且本次连接存活不足 5 min 才计数；长连接后断开虽返回 255 不计入，以免数次网络抖动终止常驻会话。达 `--max-auth-failures` 时以 255 退出并打印重跑命令。不区分弹窗取消、密码/验证码错误、主机密钥或网络失败。
- Ctrl+C（SIGINT）：已连接时信号仅转发至远端，脚本继续运行并等 ssh 退出；仅当 ssh 10 s 内退出，或中断发生在连接中、等健康窗口、重连倒计时期间，才视为停止脚本，退出码 130。
- Windows 侧边栏实测：连接中、等健康窗口或倒计时期间，`terminal_signal(SIGINT)` 与键入 `\x03` 等价，一并终止本地脚本并立即返回本地提示符；已连接且远端提示符可用时，ssh 仅将信号转发至远端，本地脚本不受影响。若 10 s 内 ssh 仍在运行，即视为已转发；此分支尚未在真实主机复测。
- macOS/Linux：`terminal_send("\x03", submit=false)` 模拟按键，ssh 原样转发至远端，本地脚本不受影响；仅在需停止脚本时（连接中、等健康窗口或倒计时期间）用 `terminal_signal(SIGINT)`。已连接时它与按键一样由 ssh 转发，脚本继续等待；此结论依 OpenSSH 信号语义与脚本契约推断，未真机实测。
- `LOCAL_HOSTS.md` 中记录「认证后挂起」的主机，该问题未能按需复现；按 Ctrl+C 后同样以本地提示符是否恢复为判断依据。
