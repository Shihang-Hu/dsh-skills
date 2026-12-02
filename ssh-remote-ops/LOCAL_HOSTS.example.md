# 本机 SSH 主机清单模板

> 复制为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，勿提交），按实际主机补全。
> 只写别名、用途、认证方式、`write_root`、排查备注；**不写密码、验证码、私钥内容**。
> 认证方式以 `python scripts/ssh_run.py check <别名>` 的实测结果为准。

| 别名 | 用途/备注 | 认证方式（实测 YYYY-MM-DD） | `write_root` |
|---|---|---|---|
| `myhost` | 密钥认证的服务器（Track A） | 密钥可用 | `~/dsh-work` |
| `myhost-2fa` | 密码 + 二次验证的服务器（Track B，见 SKILL.md §3） | `needs_interactive` | `~/dsh-work` |

`write_root` = 主机 home 下的 `dsh-work/`，即 `~/dsh-work`；站点 scratch/work 路径记在备注列备查，写入时按「`write_root` 之外」规则确认。home 路径未确认前按只读处理。

## 写入边界

1. 服务器默认可读；写入限定在 `write_root`（= `~/dsh-work`）之下，路径任意。
2. 用户明确要求时，可写 `write_root` 之外的指定路径，但须先展示具体路径与影响。
3. 创建与权限、空间/配额、清理等细则见 `SKILL.md` §0 第 4 条。

## 使用约定

- Track B 主机：按 SKILL.md §3 用 GUI askpass；默认只开一个终端。
- Track A 主机：用 `scripts/ssh_run.py run` 合并命令、减少连接次数。
- 主机状态变化（新增密钥、换机、home 路径确认）时更新本表。
