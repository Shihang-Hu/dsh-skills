# 平台差异（ssh-remote-ops 参考资料）

SKILL.md §1 只给结论摘要；本文件是完整对照表。Windows 列按本机实测（2026-12-08），macOS / Linux 列按 OpenSSH 与桌面环境的通行行为写、未真机实测。换机后把实测结果记进 `LOCAL_HOSTS.md`，不要改本文件。

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH（本机 `OpenSSH_for_Windows_9.5p2`） | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用，但本技能的脚本不配置它 |
| `rsync` | 默认没有，用 `scp` / `sftp` | 多数发行版自带；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled` / `Stopped`（启用需管理员，见 `troubleshooting.md`） | 登录时通常已由桌面启动 |
| 侧栏 / 持久终端 shell | agent 的 `terminal_*` 终端按 profile 的 `shellCandidates` 选（默认 `zsh, bash, fish, pwsh, powershell, cmd`），查找未命中的候选被省略：商店版 PowerShell 7 的 App Execution Alias 即属此类，要在 profile 里写带版本号的 MSIX 绝对路径才会被选中（本机 2026-12-08 起 7.7.0），否则回落 `powershell.exe` 5.1。`pwsh` 工具：PowerShell 7.7 | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity` / `kdialog` / `yad`；或系统自带 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧相同：脚本的每次 `ssh` / `scp` 都是**新连接**，**会话复用只靠侧边栏常驻会话**；都支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（OpenSSH ≥ 8.4，SKILL.md §3）；本地相对路径写 `./x` 在两种 shell 里都可用。

**为什么 agent 终端默认是 5.1、本机又是 7.7**：终端侧逐个候选 `resolveShell` → `subprocess.resolveExecutable`（DSH 0.2.2-rc.5 源码），商店版 PowerShell 7 只有 App Execution Alias，被当作查找未命中而省略，于是落到 `powershell.exe` 5.1；`pwsh` 工具走另一条解析路径（`lstat`）能识别 alias，所以始终是 7.x。修法：在 profile 的 `cordis.patch.yml` 里给 `terminal-controller` 配 `shellCandidates`，把带版本号的 MSIX 绝对路径（如 `C:\Program Files\WindowsApps\Microsoft.PowerShell_7.7.0.0_x64__8wekyb3d8bbwe\pwsh.exe`）放在 `powershell` 之前（本机 2026-12-08 配置，实测 7.7.0）。Store 升级会换带版本号的目录名，旧路径失效后**静默回落 5.1**，开终端后先核对版本。MSI 安装的 PowerShell 7（`C:\Program Files\PowerShell\7`）无需配置，终端直接可用 7.x。

**`Select-Object` 的告诫（5.1 与 7.7 均实测）**：脚本按 UTF-8 输出，而管道按 `[Console]::OutputEncoding`（中文 Windows 为 gb2312，7.x 亦然）解码原生输出，接 `Select-Object` 会中文乱码；`-First` 停止管道时会掐断脚本（5.1 退出码 -1，7.7 退出码 1 并打印 `OSError: [Errno 22]` traceback）。直出控制台正常；要截断用脚本自带的 `--tail`。
