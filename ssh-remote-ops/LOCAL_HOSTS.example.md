# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机与本机补全。
> 只写别名、用途、认证方式、`write_root`、排查备注；**不写密码、验证码、私钥内容**。
> 认证方式以 `python "$S/ssh_run.py" check <别名>` 的实测结果为准（`S` 见 SKILL.md「命令约定」）。

| 别名 | 用途/备注 | 认证方式（实测 YYYY-MM-DD） | `write_root` |
|---|---|---|---|
| `myhost` | 密钥认证的服务器（Track A，见 SKILL.md §2） | 密钥可用 | `~/dsh-work` |
| `myhost-2fa` | 密码 + 二次验证的服务器（Track B，见 SKILL.md §3） | `needs_interactive` | `~/dsh-work` |

`write_root` = 主机 home 下的 `dsh-work/`，即 `~/dsh-work`；站点 scratch/work 路径记在备注列备查，写入时按「`write_root` 之外」规则确认。home 路径未确认前按只读处理。

## 本机环境（每台机器一份，实测后填；换机重验）

SKILL.md §1 的「平台差异」只列通行行为，本机的实际情况记在这里：

| 项目 | 本机实测 |
|---|---|
| 系统 / SSH 客户端 | 如 `Windows 11，OpenSSH_for_Windows_9.5p2` |
| 侧边栏 shell | 如 `PowerShell 7.7`（商店版：profile 给 terminal-controller 配 `shellCandidates` 绝对路径）/ `Windows PowerShell 5.1` / `zsh`；开终端后用 `$PSVersionTable.PSVersion` 或 `echo $SHELL` 核对 |
| Track B 口令助手 | 如 `askpass.exe`，YYYY-MM-DD 按 `<提交>` 的源码安装 |
| 其它 | ControlMaster、`rsync`、`ssh-agent` 状态；Linux 桌面装了 `zenity` / `kdialog` / `yad` 中的哪个 |

## 约定

- 流程、写入边界、认证细则全部见 SKILL.md（§0 / §2 / §3），本表只记主机事实；已知主机认证方式以本表为准，不必反复 `check`；主机状态变化（新增密钥、换机、home 路径确认、新故障）时更新本表。
- 会话命令（脚本只用 Python 标准库，侧边栏是什么 shell 都直接跑；`S` 按 SKILL.md「命令约定」设）：
  `python "$S/keepalive_ssh.py" <别名> [--wait-healthy | --askpass]`
