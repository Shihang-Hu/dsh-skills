# 平台差异（ssh-remote-ops 参考资料）

SKILL.md §1 只给结论摘要；本文件是跨机通用的对照表与机制说明。Windows 列按 Windows 上的实测行为写，macOS / Linux 列按 OpenSSH 与桌面环境的通行行为写、未真机实测。换机后把实测结果记进 `LOCAL_HOSTS.md`，不要改本文件。

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用，但本技能的脚本不配置它 |
| `rsync` | 默认没有，用 `scp` / `sftp` | 多数发行版自带；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled` / `Stopped`（启用需管理员，见故障排查表） | 登录时通常已由桌面启动 |
| 侧栏 / 持久终端 shell | agent 的 `terminal_*` 终端按 profile 的 `shellCandidates` 选（默认 `zsh, bash, fish, pwsh, powershell, cmd`），查找未命中的候选被省略：商店版 PowerShell 7 的 App Execution Alias 即属此类，要在 profile 里写带版本号的 MSIX 绝对路径才会被选中，否则回落 `powershell.exe` 5.1 | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity` / `kdialog` / `yad`；或系统自带 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧相同：脚本的每次 `ssh` / `scp` 都是**新连接**，**会话复用只靠侧边栏常驻会话**；都支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（OpenSSH ≥ 8.4，SKILL.md §3）；本地相对路径写 `./x` 在两种 shell 里都可用。

## 持久终端 shell 的解析

终端侧逐个候选 `resolveShell` → `subprocess.resolveExecutable`（DSH 0.2.2-rc.5 源码），商店版 PowerShell 7 只有 App Execution Alias，被当作查找未命中而省略，于是落到 `powershell.exe` 5.1；`pwsh` 工具走另一条解析路径（`lstat`）能识别 alias，所以是 7.x。修法：在 profile 的 `cordis.patch.yml` 里给 `terminal-controller` 配 `shellCandidates`，把带版本号的 MSIX 绝对路径放在 `powershell` 之前。Store 升级会换带版本号的目录名，旧路径失效后**静默回落 5.1**，开终端后先核对版本。MSI 安装的 PowerShell 7（`C:\Program Files\PowerShell\7`）无需配置，终端直接可用 7.x。各机实际版本、配置路径与核对日期记入 `LOCAL_HOSTS.md`；本地命令按实测 shell 的语法写。

**`Select-Object` 的告诫**：脚本按 UTF-8 输出，而 PowerShell 管道按 `[Console]::OutputEncoding`（中文 Windows 为 gb2312，7.x 亦然）解码原生输出，接 `Select-Object` 会中文乱码；`-First` 停止管道时会掐断脚本（PowerShell 5.1 与 7.x 的退出码与报错不同）。直出控制台正常；要截断用脚本自带的 `--tail`。

## Track B 口令助手

`askpass_setup.py` 每台机器一次，换机或助手源码更新后重跑会覆盖旧版。自定义 `--out PATH` 装到非默认位置时 `--askpass` 不会自动发现，需同时加 `--askpass-helper PATH`。

| 平台 | 助手 | 默认落点 |
|---|---|---|
| Windows | `scripts/askpass_gui.cs`，用系统自带 .NET Framework `csc` 编译成 `askpass.exe`（WinForms 置顶窗，无需装 SDK） | `%LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe` |
| macOS | `scripts/askpass_gui.sh`：`osascript` 对话框（系统自带） | `$XDG_DATA_HOME/dsh/ssh-askpass/askpass.sh`（默认 `~/.local/share/` 下） |
| Linux | 同一脚本：`zenity` → `kdialog` → `yad`，取第一个装了的 | 同上 |

助手不含凭证、不写日志，密码遮码、验证码不遮码。**优先用本仓库源码生成 / 编译的助手**（来路不明的可能截获口令）；本仓库助手不存在时会自动回退系统自带的 askpass（macOS / Linux），回退同样会拿到口令，发现回退先告知用户。Windows 助手实测可用；macOS / Linux 助手未真机实测（单测只用伪造的 `osascript` / `zenity` 验证参数与失败路径）。

查找顺序：`--askpass-helper <路径>` → 已有的环境变量 `SSH_ASKPASS` → `askpass_setup.py` 安装的助手 → 系统自带的 askpass（macOS / Linux：`ssh-askpass`、`ksshaskpass`、`lxqt-openssh-askpass` 等）。前两项点名的程序不存在时直接退出 `2`，不悄悄换别的助手。回退时同样由用户在弹窗里输入密码 / 动态码，agent 不代输、不读回显、不记日志。

## 机制与实测记录

- 常驻脚本的远端启动命令按安装情况选 `tmux` → `screen` → 普通登录 shell；启动失败直接落普通 shell，正常退出交给脚本重连。连续失败按 2 倍指数退避（起始 `--retry-seconds`，默认 10 s；上限 `max(120, --retry-seconds)`）。
- `--wait-healthy` 每次连接前循环 `ssh_run.py check`，探测间隔同样退避：故障窗口内每次 check 都会在服务端挂住一个会话，固定短间隔会反复向 sshd 堆积挂起连接。只有 `status=timeout` 可能是故障窗口并继续退避，其它状态（`hostkey`、`publickey_rejected`、`needs_interactive`、`missing_identity`、`dns`、`network`、`unknown` 等）立即停止（退出码 1）。它依赖密钥探测，不能与 `--askpass` 同用。
- `--askpass` 快速失败判定：ssh 以 255 退出且本次连接存活不足 5 分钟才计数（长会话后掉线同样 255 但不计入，避免几次网络抖动就停掉常驻会话）；达 `--max-auth-failures` 即退出 255 并打印重跑命令。该判定不区分弹窗取消、密码 / 验证码错误、主机密钥或网络失败。
- Ctrl+C（SIGINT）：ssh 已连接时只把信号转发给远端并继续运行，本脚本照旧等 ssh 退出；ssh 在 10 s 内退出，或中断发生在连接 / 等健康窗口 / 倒计时期间，才视为用户要停掉本脚本（退出码 130）。
- Windows 侧边栏实测：连接中 / 等健康窗口 / 倒计时时 `terminal_signal(SIGINT)` 与键入 `\x03` 等价，会连同本地脚本一起结束、本地提示符直接回来；已连接（远端提示符可用）时 ssh 只把它转发给远端，本地脚本不受影响（10 s 内 ssh 仍在运行即视为已转发；此分支未在真实主机上复测）。
- macOS / Linux：`terminal_send("\x03", submit=false)` 模拟按键，ssh 原样转发给远端，本地脚本不受影响；要停脚本（连接中 / 等窗口 / 倒计时）才用 `terminal_signal(SIGINT)`。已连接时它与按键一样被 ssh 转发给远端、脚本继续等（按 OpenSSH 信号语义与脚本契约推断，未真机实测）。
- 「认证后挂起」（`LOCAL_HOSTS.md` 记有此故障的主机）未能按需复现，Ctrl+C 后同样以「本地提示符回来」为准。
