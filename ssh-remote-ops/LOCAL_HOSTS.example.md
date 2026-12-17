# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），并根据实际主机与本机环境补全。
> 仅记录主机与本机事实；**不写入密码、验证码或私钥内容**。流程与写入边界见 SKILL.md。

## 网络环境

安装软件前，应先确认各主机所处网络与可用镜像源：

- 内网 / 受限网络的主机：逐台或分组写明可用镜像，例如 PyPI `https://<镜像>/pypi/simple`、conda-forge `https://<镜像>/anaconda/cloud/conda-forge`，并注明实际验证的主机及实测日期。
- 可直连公网的主机：注明「可直连公网」即可。

## 主机

| 别名 | 用途/备注 | 认证方式 | `write_root` |
|---|---|---|---|
| `myhost` | 一句话用途；已知故障或备注（例如「新连接间歇挂起」、站点 scratch 路径） | 密钥（Track A，见 SKILL.md §2） | `~/dsh-work` |
| `myhost-2fa` | 一句话用途 | 密码+验证码（Track B，见 SKILL.md §3，`--askpass`） | `~/dsh-work` |

`write_root` 为各主机 home 下的 `dsh-work/`，即 `~/dsh-work`；home 路径未确认前按只读处理。认证方式以 `python "$S/ssh_run.py" check <别名>` 的实测结果为准，`S` 见 SKILL.md「命令约定」。

## Python 环境

- **定位**：Python 环境一般用于科学数据分析，通常在登录节点或测试节点运行；判断任务量过重时，征得用户同意后排队使用计算节点。
- **通用约定**：适用于各服务器，新服务器按此安装：
  - 通用环境统一安装在各主机 `~/dsh-work/py<版本>`，不创建在任务目录中。
  - 安装依赖包时优先使用该主机可用的镜像，见「网络环境」。
  - 安装时隔离 `HOME`、缓存与临时目录，不修改系统 Python 和原有环境。
  - 安装步骤、固定版本与注意事项记录在本表对应主机条目下。
- **`myhost`（YYYY-MM-DD 已安装）**：`/home/<user>/dsh-work/py311/bin/python` = Python 3.x.y（独立环境，约 xxx MB）。
  - **主要包**：……
  - **用法**：直接运行 `/home/<user>/dsh-work/py311/bin/python script.py`；若由 conda 创建，也可使用 `source <conda>/etc/profile.d/conda.sh && conda activate <环境路径>`。无 GUI 时设置 `MPLBACKEND=Agg`。
  - **注意**：默认 `python` 是否为其他版本、`conda` 命令的已知副作用等。
  - **安装记录**：所用 conda / Python、镜像、创建与安装软件包的命令、构建隔离与清理要点。
- **其他主机**：暂无通用 Python 环境记录，安装后按主机在此追加。

## 本机环境

每台机器各一份，实测后填写，更换机器后重新验证。`references/platform.md` 仅列通用行为，本机实际情况记录于此：

| 项目 | 实测 |
|---|---|
| 系统 / SSH 客户端 | 如 `Windows 11`，`OpenSSH_for_Windows_9.5p2`；版本按 `ssh -V` 实测填写 |
| 侧栏 / 持久终端 shell | 如 `PowerShell 7.x` / `Windows PowerShell 5.1` / `zsh`；打开终端后使用 `$PSVersionTable.PSVersion` 或 `echo $SHELL` 核对 |
| Track B 口令助手 | 如 `askpass.exe` 的安装路径、安装日期、按哪版源码编译 |
| 其他 | 如 ControlMaster、`rsync`、`ssh-agent` 状态；Linux 桌面已安装 `zenity` / `kdialog` / `yad` 中的哪一个；DSH 版本；WSL 中可用的 Python |

## 其他约定

- 并行会话必须更换 `--session` 名称，因为同名远端会话会共用输入；不要终止其他 DSH 会话的 `keepalive_ssh.py`。
- 本表仅记录事实；流程、写入边界与认证细则见 SKILL.md。主机或本机环境发生变化时应更新本表，包括新增密钥、更换机器、确认 `write_root`、发现新故障或安装通用 Python 环境。本机版本、配置路径、实测日期与结果仅记录在本文件中，不写进入库文件。
