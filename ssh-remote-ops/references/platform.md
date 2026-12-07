# 平台差异（ssh-remote-ops 参考资料）

SKILL.md §1 只给结论摘要；本文件是完整对照表。Windows 列按本机实测（2026-12-08），macOS / Linux 列按 OpenSSH 与桌面环境的通行行为写、未真机实测。换机后把实测结果记进 `LOCAL_HOSTS.md`，不要改本文件。

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH（本机 `OpenSSH_for_Windows_9.5p2`） | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用，但本技能的脚本不配置它 |
| `rsync` | 默认没有，用 `scp` / `sftp` | 多数发行版自带；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled` / `Stopped`（启用需管理员，见 `troubleshooting.md`） | 登录时通常已由桌面启动 |
| 侧栏 / 持久终端 shell | agent 的 `terminal_*` 终端：Windows PowerShell 5.1（本机）；`pwsh` 工具：PowerShell 7.7（另一条解析路径） | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity` / `kdialog` / `yad`；或系统自带 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧相同：脚本的每次 `ssh` / `scp` 都是**新连接**，**会话复用只靠侧边栏常驻会话**；都支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（OpenSSH ≥ 8.4，SKILL.md §3）；本地相对路径写 `./x` 在两种 shell 里都可用。

**为什么 agent 终端是 5.1**：商店版 PowerShell 7 只有 App Execution Alias，终端侧的可执行文件校验（`stat`）判为不可用而退到 `powershell.exe` 5.1；`pwsh` 工具用 `lstat` 能识别 alias，所以是 7.7。若 PowerShell 7 为 MSI 安装（`C:\Program Files\PowerShell\7`），终端可直接用 7.x（DSH 0.2.2-rc.5 源码 + 本机实测）。
