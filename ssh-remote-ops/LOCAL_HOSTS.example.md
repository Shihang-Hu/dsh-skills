# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机与本机补全。
> 只写主机与本机事实；**不写密码、验证码、私钥内容**。流程与写入边界见 SKILL.md。

## 网络环境

装软件前先确认各主机所处网络与可用镜像源（此节放最前）：

- 内网 / 受限网络的主机：逐台或分组写明可用镜像，例如 PyPI `https://<镜像>/pypi/simple`、conda-forge `https://<镜像>/anaconda/cloud/conda-forge`，并注明哪台实测过、实测日期。
- 可直连公网的主机：注明「可直连公网」即可。

## 主机

| 别名 | 用途/备注 | 认证方式 | `write_root` |
|---|---|---|---|
| `myhost` | 用途一句话；已知故障 / 备注写这里（如「新连接间歇挂起」、站点 scratch 路径等） | 密钥（Track A，见 SKILL.md §2） | `~/dsh-work` |
| `myhost-2fa` | 用途一句话 | 密码+验证码（Track B，见 SKILL.md §3，`--askpass`） | `~/dsh-work` |

`write_root` = 主机 home 下的 `dsh-work/`，即 `~/dsh-work`；home 路径未确认前按只读处理。认证方式以 `python "$S/ssh_run.py" check <别名>` 的实测结果为准（`S` 见 SKILL.md「命令约定」）。

## Python 环境

- **定位**：Python 环境一般用于科学数据分析，一般在登录节点或测试节点运行；判断任务量过重时，征得用户同意后排队使用计算节点。
- **通用约定（各服务器适用，新服务器照此安装）**：
  - 通用环境统一放各主机 `~/dsh-work/py<版本>`，不建在任务目录。
  - 装包优先用该主机可用的镜像（见「网络环境」）。
  - 安装时隔离 `HOME`、缓存与临时目录，不动系统 Python 和原环境。
  - 安装步骤、固定版本与注意事项直接写在本表对应主机条目下。
- **`myhost`（YYYY-MM-DD 已装）**：`/home/<user>/dsh-work/py311/bin/python` = Python 3.x.y（独立环境，约 xxx MB）。
  - **主要包**：……
  - **用法**：直接 `/home/<user>/dsh-work/py311/bin/python script.py`；若由 conda 创建，另一种方式是 `source <conda>/etc/profile.d/conda.sh && conda activate <环境路径>`。无 GUI 时设 `MPLBACKEND=Agg`。
  - **注意**：默认 `python` 是否为其它版本、`conda` 命令的已知副作用等。
  - **安装记录**：所用 conda / Python、镜像、创建与装包命令、构建隔离与清理要点。
- **其它主机**：暂无通用 Python 环境记录，安装后在此按主机追加。

## 本机环境

每台机器一份，实测后填，换机重验。`references/platform.md` 只列通行行为，本机实际情况记在这里：

| 项目 | 实测 |
|---|---|
| 系统 / SSH 客户端 | 如 `Windows 11`，`OpenSSH_for_Windows_9.5p2`；版本按 `ssh -V` 实测填写 |
| 侧栏 / 持久终端 shell | 如 `PowerShell 7.x` / `Windows PowerShell 5.1` / `zsh`；开终端后用 `$PSVersionTable.PSVersion` 或 `echo $SHELL` 核对 |
| Track B 口令助手 | 如 `askpass.exe` 的安装路径、安装日期、按哪版源码编译 |
| 其它 | 如 ControlMaster、`rsync`、`ssh-agent` 状态；Linux 桌面装了 `zenity` / `kdialog` / `yad` 中的哪个；DSH 版本；WSL 中可用的 Python |

## 其它约定

- 并行会话必须换 `--session` 名（同名远端会话会共用输入）；勿 kill 其他 DSH 会话的 `keepalive_ssh.py`。
- 本表只记事实，流程 / 写入边界 / 认证细则见 SKILL.md。主机或本机环境变化（新增密钥、换机、`write_root` 确认、新故障、装好通用 Python 环境）时更新本表；本机版本、配置路径、实测日期与结果只记在本文件，不写进入库文件。
