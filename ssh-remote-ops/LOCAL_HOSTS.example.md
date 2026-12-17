# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机与本机补全。
> 只写主机与本机事实：别名、用途、认证方式、`write_root`、已知故障 / 备注、本机环境；**不写密码、验证码、私钥内容**。
> 认证方式以 `python "$S/ssh_run.py" check <别名>` 的实测结果为准（`S` 见 SKILL.md「命令约定」）。

| 别名 | 用途 | 认证方式（实测 YYYY-MM-DD） | `write_root` | 已知故障 / 备注 |
|---|---|---|---|---|
| `myhost` | 密钥认证的服务器（Track A，见 SKILL.md §2） | 密钥可用 | `~/dsh-work` | 无；或记「新连接间歇挂起」等 |
| `myhost-2fa` | 密码 + 二次验证的服务器（Track B，见 SKILL.md §3） | `needs_interactive` | `~/dsh-work` | 站点 scratch/work 路径等 |

`write_root` = 主机 home 下的 `dsh-work/`，即 `~/dsh-work`；站点 scratch/work 路径记在「已知故障 / 备注」列备查，写入时按「`write_root` 之外」规则确认。home 路径未确认前按只读处理。

## 本机环境（每台机器一份，实测后填；换机重验）

`references/platform.md` 只列通行行为，本机的实际情况记在这里：

| 项目 | 本机实测 |
|---|---|
| 系统 / SSH 客户端 | 如 `Windows 11，系统自带 OpenSSH`；版本按 `ssh -V` 实测填写 |
| 侧边栏 shell | 如 `PowerShell 7.x`（商店版：profile 给 terminal-controller 配 `shellCandidates` 绝对路径）/ `Windows PowerShell 5.1` / `zsh`；开终端后用 `$PSVersionTable.PSVersion` 或 `echo $SHELL` 核对 |
| Track B 口令助手 | 如 `askpass.exe`，YYYY-MM-DD 按 `<提交>` 的源码安装 |
| 其它 | ControlMaster、`rsync`、`ssh-agent` 状态；Linux 桌面装了 `zenity` / `kdialog` / `yad` 中的哪个；DSH 版本 |

## 约定

- 流程、写入边界、认证细则全部见 SKILL.md，本表只记事实。已知主机认证方式以本表为准，不必反复 `check`；主机状态变化（新增密钥、换机、home 路径确认、新故障）时更新本表。
- 本机版本、配置路径、实测日期与结果（含 sidebar shell 实测版本、口令助手安装记录）记在本文件，不写进入库文件。
