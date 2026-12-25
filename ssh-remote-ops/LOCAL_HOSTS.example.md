# SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（不入库、请勿提交），按实测结果填写；仅记录事实，不得写入密码、验证码或私钥。操作规范见 `SKILL.md`。

- **Python 规则**：远端 agent 仅使用 `~/dsh-work/py<version>` 下的环境；不得使用系统、Anaconda、oneAPI 等其它 Python；新环境统一创建于该目录；安装软件包或下载依赖时优先使用中科大内网镜像源。
- **别名与认证**：别名与 `~/.ssh/config` 一致，不再重复记录登录地址；认证方式以 `check` 结果为准（Track A：密钥；Track B：密码+二次验证，`--askpass`）。

| 别名 | 认证 | `write_root` | Python 环境 |
| --- | --- | --- | --- |
| `<别名>` | Track A：密钥 / Track B：密码+二次验证（`--askpass`） | `~/dsh-work`（`<实际绝对路径>`） | `~/dsh-work/py<version>/bin/python`（x.y.z；若默认 `python` 非该环境，注明「不得使用」）；未创建则填「未创建（需新建 `py<version>`）」 |

**本机环境**：操作系统；SSH 客户端版本；`pwsh` 版本；Track B 口令助手安装状态。
