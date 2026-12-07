# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机补全。
> 只写别名、用途、认证方式、`write_root`、排查备注；**不写密码、验证码、私钥内容**。
> 认证方式以 `python scripts/ssh_run.py check <别名>` 的实测结果为准。

| 别名 | 用途/备注 | 认证方式（实测 YYYY-MM-DD） | `write_root` |
|---|---|---|---|
| `myhost` | 密钥认证的服务器（Track A，见 SKILL.md §2） | 密钥可用 | `~/dsh-work` |
| `myhost-2fa` | 密码 + 二次验证的服务器（Track B，见 SKILL.md §3） | `needs_interactive` | `~/dsh-work` |

`write_root` = 主机 home 下的 `dsh-work/`，即 `~/dsh-work`；站点 scratch/work 路径记在备注列备查，写入时按「`write_root` 之外」规则确认。home 路径未确认前按只读处理。

## 约定

- 流程、写入边界、认证细则全部见 SKILL.md（§0 / §2 / §3），本表只记主机事实；已知主机认证方式以本表为准，不必反复 `check`；主机状态变化（新增密钥、换机、home 路径确认、新故障）时更新本表。
- 会话命令（侧边栏是 Windows PowerShell 5.1，需 `pwsh -File`）：
  `pwsh -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\keepalive_ssh.ps1" -HostName <别名> [-WaitHealthy | -Askpass]`
