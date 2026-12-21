# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机与本机环境补全。仅记录主机与本机事实；不写密码、验证码、私钥。流程与写入边界见 `SKILL.md`。

## 网络环境

说明各主机网络及可用镜像：内网或受限网络按主机或分组列出镜像，如 PyPI `https://<镜像>/pypi/simple`、conda-forge `https://<镜像>/anaconda/cloud/conda-forge`；可直连公网的主机注明「可直连公网」。

## 主机

| 别名 | 用途/备注 | 认证方式 | `write_root` |
| --- | --- | --- | --- |
| `myhost` | 一句话用途；已知故障或备注（如「新连接间歇挂起」、站点 scratch 路径） | 密钥（Track A，见 `SKILL.md` §2） | `~/dsh-work` |
| `myhost-2fa` | 一句话用途 | 密码+验证码（Track B，见 `SKILL.md` §3，`--askpass`） | `~/dsh-work` |

各主机 `write_root` 为 home 下的 `dsh-work/`，即 `~/dsh-work`；home 路径未确认前按只读处理。认证方式以 `python "$S/ssh_run.py" check <别名>` 的核对结果为准，`S` 见 `SKILL.md`「命令约定」。

## Python 环境

- **定位**：用于科学数据分析，一般在登录节点或测试节点运行；任务量过重时，先征得用户同意，再排队使用计算节点。
- **通用约定**（新服务器同此）：统一建于 `~/dsh-work/py<版本>`，不建于任务目录；装包优先使用该主机可用镜像，见「网络环境」；安装时隔离 `HOME`、缓存和临时目录，不改系统 Python 及原环境；安装步骤、固定版本与注意事项记入对应主机条目。
- **`<主机别名>`**：`/home/<user>/dsh-work/py<版本>/bin/python`，**Python x.y.z**（环境类型，约 xxx MB）。
  - 主要包：……
  - 用法：直接执行 `/home/<user>/dsh-work/py<版本>/bin/python script.py`；若由 conda 创建，可使用 `source <conda>/etc/profile.d/conda.sh && conda activate <环境路径>`。无 GUI 时设 `MPLBACKEND=Agg`；注明是否存在 `bin/activate` 等激活限制。
  - 注意：默认 `python` 是否为其他版本、`conda` 命令的已知副作用等。
  - 安装记录：所用 conda / Python、镜像、创建与安装软件包的命令、构建隔离与清理要点。
  - 其它信息（按需）：存储配额与查询命令、交接文档、验证日志。
- **其它主机**：暂无通用 Python 环境记录；安装后在本节按主机追加。

## 本机环境

每台机器一份；更换机器后重新核对。`references/platform.md` 仅列通用行为，本机实际配置记录于此。

| 项目 | 说明 |
| --- | --- |
| 系统 / SSH 客户端 | 如 Windows 11、`OpenSSH_for_Windows_9.5p2`；版本按 `ssh -V` 填写 |
| 侧栏 / 持久终端 Shell | 如 PowerShell 7.x / Windows PowerShell 5.1 / zsh；打开终端后用 `$PSVersionTable.PSVersion` 或 `echo $SHELL` 核对 |
| Track B 口令助手 | 如 `askpass.exe` 的安装路径、编译所用源码版本 |
| 其它 | 如 ControlMaster、`rsync`、`ssh-agent` 状态；Linux 桌面可用的 `zenity` / `kdialog` / `yad`；DSH 版本；WSL 中可用的 Python |

## 其它约定

- 并行会话必须更换 `--session` 名称（同名远端 `dsh` 会共用输入）；不得终止其他 DSH 会话的 `keepalive_ssh.py`。
- 本表仅记录事实；流程、写入边界与认证细则见 `SKILL.md`。主机或本机环境变化时更新本表：新增密钥、更换机器、确认 `write_root`、发现新故障、新装通用 Python 环境。本机版本、配置路径与核对结果仅记于本文件，勿写入其他入库文件。
