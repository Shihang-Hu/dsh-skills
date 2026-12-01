# 本机 SSH 主机清单模板

> 复制本文件为 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略，内含内网信息，**勿提交**），按实际主机补全。
> 只写别名、用途、认证方式、`write_root`、排查备注；**不写密码、验证码、私钥内容**。
> 认证方式以 `python scripts/ssh_run.py check <别名>` 的实测结果为准；新增主机后补录一行。

| 别名 | 用途/备注 | 认证方式（实测 YYYY-MM-DD） | `write_root` |
|---|---|---|---|
| `myhost` | 这台机器做什么（登录节点/计算/存储等） | 密钥可用（Track A） | `/home/<user>/dsh-work`（已确认） |
| `my2fahost` | 需密码 + 二次验证的主机 | `needs_interactive`（Track B，见 SKILL.md §3） | 未确认（只读） |

> 约定：`write_root` 一般取该主机 home 下的 `dsh-work/`；未确认前该主机只能读。
> 目录内部 `tmp/`（临时）、`logs/`（日志）、`out/`（产物）、`<task-slug>/`（单任务）只是推荐约定。

## 写入边界（硬规则）

1. 未经用户确认 `write_root` 的主机：**只读**，不做任何创建/修改/删除。
2. 确认后，远端写入可在 `write_root` 内**任意路径**；`tmp/`、`logs/`、`out/` 只是推荐子目录。
3. 不写 home 根、`/tmp`、`/etc`、系统目录、他人目录；确需写外面时先由用户明确要求并确认。
4. 大文件写入前先 `df -h <write_root>` 看剩余空间；大文件传完用 `sha256sum` 与本地 `Get-FileHash` 对比。

## 使用约定

- Track B 主机：按 SKILL.md §3 走 GUI askpass（密码/验证码只在独立窗口输入），默认只开一个终端。
- Track A 主机：用 `scripts/ssh_run.py run` 合并命令、减少连接次数；写入仍受 `write_root` 约束。
- 主机状态变化（新增密钥、换机、确认 `write_root`）时更新本文件。
