---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、侧边栏常驻会话（命令均在会话中执行、被用户接管优先交还、无法交还时可重开、连接断开后自动重连）、非交互安全执行与输出治理、tmux/screen 长任务保活、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "2.15"
  updated: "2026-12-21"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作

流程：认证分类（`LOCAL_HOSTS.md` 已记录则跳过）→ 开/复用该主机常驻会话（用户接管时先请求交还，无法交还再另开，§2.4）→ **远端命令均在会话执行**（不可用采用 §4）→ 输出存文件 → 报告。

脚本仅用 Python 标准库，跨 Windows/macOS/Linux：`scripts/ssh_run.py`（`hosts`/`check`/`run`；`run` 为备用通道，§4）、`scripts/keepalive_ssh.py`（常驻会话，§2）、`scripts/askpass_setup.py`（安装 Track B 口令助手，§3）；自测见 §9。

**命令约定**：脚本目录记作 `S`。每个新 shell（每次工具调用、每个侧边栏终端）先设置一次，再于同一调用中使用：

```powershell
$S = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts"   # Windows（PowerShell 5.1 / 7.x，版本见 LOCAL_HOSTS.md）
```

```sh
S="$HOME/.dsh/skills/ssh-remote-ops/scripts"                   # macOS / Linux
```

两种 shell 下文写法相同；macOS/Linux 的 `python` 通常为 `python3`。远程命令一律用 Linux shell 语法。PowerShell 中脚本输出不得接 `Select-Object`：中文乱码，`-First` 提前终止脚本（见 `references/platform.md`）；需截断用脚本 `--tail`。

## 0. 硬约束

1. **终端优先，单会话优先**：远端命令均在侧边栏常驻会话执行（§2）；有可用会话即复用，一次性命令亦然；被用户接管时先请求交还并继续用同一终端（§2.4），无法交还才另开。`ssh_run.py run`、`scp`、隧道均为新建连接，仅在终端不可用或确需独立连接时用（§4）；故障窗口内不新建连接、不重试（§2.3）。
2. **认证归用户**：绝不代输密码/验证码；凭证不得进入命令、环境变量、脚本、聊天、日志；不用 `sshpass`/`expect`/UI 自动化。密码主机用 `--askpass` 弹窗（§3），不可用时才人机接力（§2.4）；sudo 密码由用户在终端输入，或先用 `sudo -n` 确认免密。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）可直接执行；`sudo`、`rm`、覆盖文件、`kill`、重启/停服务、`pip install`、`sbatch`/提交作业、改 `~/.bashrc` 或系统配置，须先展示具体命令与影响，确认后执行。
4. **写入边界**：服务器默认只读；写入仅限 `write_root`（该主机 `~/dsh-work`，见 `LOCAL_HOSTS.md`），其内路径不限。首次建目录 `umask 077 && mkdir -p`；写入前核对属主/权限与 `df -h`（超算查 `quota`/`mmlsquota`）；大文件或 I/O 密集任务用站点 scratch/work（`write_root` 外，先确认）。不写 home 根、系统 `/tmp`、`/etc`、系统目录、他人目录；产物回传后按清单只删本任务文件。
5. **不擅自改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 仅用户明确要求时改。唯一例外：`check`/会话/`run` 首连以 `StrictHostKeyChecking=accept-new` 记录**首次遇到**的主机密钥（不覆盖、不关闭校验；不一致按 §8 停止）。
6. **输出与失败**：大段输出先把完整内容写入远端日志，再用 `tail`/`grep` 查摘要，避免全量载入上下文；会话内命令以结束标记判完成（§2.2）。连接/认证/主机密钥异常立即停止，按 §8 报告；同一操作失败两次即停止。

先读同目录 `LOCAL_HOSTS.md`（不入库，`.gitignore` 已忽略）：其中记录 Python 使用规则，以及各主机的 `别名`、认证方式（Track A/B）、`write_root`、Python 环境，并附本机环境（客户端版本、`pwsh` 版本、口令助手）。不存在时复制 `LOCAL_HOSTS.example.md` 补全；新主机先 `check`（§1）。

## 1. 认证与主机（只读）

- `LOCAL_HOSTS.md` 已记录的主机无需 `check`，按记录开/复用常驻会话（§2）；`check` 仅用于未知主机、认证异常与连通性诊断。

```sh
python "$S/ssh_run.py" hosts                    # ~/.ssh/config 的 Host 别名（不跟进 Include）
python "$S/ssh_run.py" check <别名> --connect-timeout 10
```

- `check` 输出一行 JSON 和结论；**按输出操作**，末行与退出码给出下一步。status：`key_ok`、`needs_interactive`、`publickey_rejected`、`missing_identity`、`hostkey`、`dns`、`network`、`timeout`、`unknown_probe`、`unknown`（释义、JSON 字段与处置见 `references/troubleshooting.md`）。`hostkey` 立即停止并报告，绝不关闭主机密钥校验。
- 查看解析后的配置用 `ssh -G <别名>`（不连接）；多跳/跳板机在 config 配 `ProxyJump`/`ProxyCommand`，`ssh`、会话、`scp` 均使用，无需逐跳登录。下文 `<write_root>` 即该主机 `~/dsh-work`。
- **平台差异**：Windows 无 ControlMaster 与 `rsync`（用 `scp`/`sftp`），`ssh-agent` 默认停用；macOS/Linux 通常自带 `rsync`，本技能不配置 ControlMaster。完整对照、Track B 助手与机制见 `references/platform.md`；换机后将实测记入 `LOCAL_HOSTS.md`。

## 2. 常驻会话（远端命令主通道）

### 2.1 开 / 复用

1. `terminal_list` 查该主机 agent 终端：`control=agent` → 复用；`control=user` → 只读，按 §2.4 请求交还；无终端 → `terminal_open(type="shell", name="<别名>")`。`user_terminal_list` 只列用户控制终端，不能用于复用判断。`terminal_*` 是**持久终端**，跨调用保持状态且可接管，也是唯一能承载 `ssh -t` 的通道；一次性 shell 不能运行常驻连接。同一主机尽量只留一个 agent 终端（用户控制的也计入）：另开前告知用户，交还后关闭多余终端，最终只留一个。
2. 在该终端启动常驻连接：

   ```sh
   python "$S/keepalive_ssh.py" <别名>                        # Track A
   python "$S/keepalive_ssh.py" <别名> --wait-healthy         # 已知新连接间歇阻塞（§2.3）
   python "$S/keepalive_ssh.py" <别名> --askpass              # Track B（§3）
   ```

   `S` 只需在该终端设一次；中断后在**同一终端**重跑最后一条命令，不得新开终端。**以 `LOCAL_HOSTS.md` 记录的实测 shell 为准，打开终端后先核对版本**，本地命令按该版本语法写。
3. 脚本依次尝试远端 `tmux` → `screen` → 普通登录 shell；断线自动重连，连续失败指数退避。选项（`--session`、`--retry-seconds`、`--check-timeout`、`--max-auth-failures`、`--askpass`、`--askpass-helper`、`--wait-healthy`、`--dry-run`）、默认值与退出码见 `python "$S/keepalive_ssh.py" --help`。补充：`--wait-healthy` 仅 `timeout` 状态视为故障窗口并退避重试，其他状态立即停止；`--askpass` 连续快速失败达阈值即停止并请确认用户在场；`--askpass-helper` 仅与 `--askpass` 同用；`--askpass` 与 `--wait-healthy` 互斥。
4. 提示符出现后以 `terminal_send` 发 `echo __agent_probe__` 确认控制权；返回 `The user has taken over this terminal; ...` 按 §2.4 处理，交还后先 `terminal_read` 再重发。约 30 s 无提示符：新连接被服务端挂起（故障主机见 `LOCAL_HOSTS.md`），按 §2.3 中断后在同一终端重跑并加 `--wait-healthy`。

### 2.2 执行命令（结束标记协议）

- 每次只发一条命令，以开始/结束标记包裹；`terminal_read` 读到结束标记后再发下一条。不得并发或混用前后台任务。
- 模板（要退出码时取 `${PIPESTATUS[0]}`，即管道第一条命令的退出码，非 `tail`；短命令可省管道）：

  ```bash
  echo __DSH_BEGIN__; cd ~/dsh-work/<task> && make -j8 2>&1 | tail -n 40; echo __DSH_RC__=${PIPESTATUS[0]}; echo __DSH_END__
  ```
- 多行脚本：本地编写 → 按 §6 小文件方式存到 `<write_root>/tmp/x.sh` → 会话运行 `bash <write_root>/tmp/x.sh`；或会话内 heredoc（`bash <<'DSH_EOF'` … `DSH_EOF`，**整段顶格粘贴**，结束行不得缩进）。
- 大段输出/长等待：远端 `> <write_root>/logs/x.log 2>&1 &`，用短命令 `tail -n 40` 轮询；交互式长命令用 `terminal_send(..., run_in_background: true)` + `job_output`；`terminal_read` 只读最近若干行。不直接操作交互程序（vim、top 等），改用非交互等价命令（`sed`、`ps`、`top -b -n1`）。

### 2.3 断开、故障窗口与重连

- 断线后脚本自动重连；远端 tmux/screen 作业不受影响；远端 `exit` 仅结束本次会话，脚本继续运行。
- **故障窗口**（主机见 `LOCAL_HOSTS.md`）：新连接在 sshd 会话建立阶段阻塞，**已建立会话不受影响**。窗口内只操作既有会话；`run`、`scp`、新终端、新隧道均挂起，不重试、不试其他方式。
- **中断（Ctrl+C）**：已连接时仅中断远端前台命令、保留会话；需停止脚本（连接中/等健康窗口/倒计时）才用 `terminal_signal(SIGINT)`；按键差异与实测见 `references/platform.md`。卡住：发 `SIGINT` → 确认本地提示符恢复 → **同一终端**重跑（加 `--wait-healthy`）；仍在重连倒计时则再发 `SIGINT` 等提示符，循环运行期间不输入命令。脚本在 `--wait-healthy` 等待期间不操作终端，恢复后自动重连。
- 停止常驻会话：关闭该终端；用户控制期间不得关闭（§2.4）。远端无 tmux/screen 时普通 shell 随连接断开，长任务按 §5。

### 2.4 用户接管终端（交还优先）

- `control=agent` 正常用；`control=user` 只读等待（`terminal_read`/`user_terminal_read`），不 send/signal/close，请用户点终端右上角「交还给 Agent」。交还不自动通知，等用户告知或查一次 `terminal_list`，不轮询催促。交还仅对 agent 用 `terminal_open` 打开的终端有效；用户自开终端无此按钮。
- 交还后先 `terminal_read`：远端提示符在且输入为空 → 发 `echo __agent_probe__` 按 §2.2；输入行有残留 → 确认已回 shell（本地或远端）后 `terminal_send("\x03", submit=false)` 清行再探测；仍在重连倒计时 → 等待或按 §2.3 中断后同终端重跑；只剩本地提示符 → 同终端重跑 §2.1；显示密码/验证码或远端程序运行中 → 不发送、不操作，等用户处理，不回读可能含验证码的 scrollback。**按远端屏幕而非本地前台判断能否发送**；本技能终端前台通常是 ssh，非本地 shell。
- **用户控制期间不得 `terminal_close`**：该操作仅从 agent 列表移除终端，shell 与进程仍为用户运行且此后无法交还；不得借此抢占终端。
- 备选：用户需继续使用、无法交还或需并行时，`terminal_open(type="shell", name="<别名>-2")`。远端会话名必须更换（如 `--session dsh-agent`），否则 `tmux new -A`/`screen -xRR` 挂入同一会话，两边输入穿插。Track B 会再次要求密码+验证码，须先告知；有「新连接间歇挂起」的主机应加 `--wait-healthy`。交还后关闭多余终端只留一个；另开不可用且不在故障窗口 → §4。
- 人机接力为最后手段，仅终端与 `run` 均不可用时：每次给一个可直接粘贴的块，用户回车、见结束标记后回复「完成」，agent 再读输出；批量命令用 §2.2 heredoc。认证只在终端做，不得让用户在聊天发密码/验证码。

## 3. 密码 + 二次验证（Track B：GUI 弹窗认证）

`check` 返回 `needs_interactive` 时用：`SSH_ASKPASS_REQUIRE=force` 使 ssh 经本机 GUI 助手取口令（需 OpenSSH ≥ 8.4），按键不进入 DSH 终端；认证后按 §2。

1. 首次准备（每机一次；换机或助手源码更新后重跑）：

   ```sh
   python "$S/askpass_setup.py"
   ```
   自定义 `--out`、平台矩阵、默认位置与查找顺序见 `references/platform.md` 与 `--help`。
2. 按 §2.1 打开/复用终端，运行 `python "$S/keepalive_ssh.py" <别名> --askpass`。**优先用本仓库源码生成/编译的可信助手**；不存在时回退系统自带 askpass（macOS/Linux），回退同样获取口令，**发现回退立即告知用户**。指定助手不存在时直接以退出码 2 结束；助手不含凭证，不写日志。
3. 弹窗由**用户本人**输入密码与动态码；agent 不代输、不读回显、不记日志。提示符出现后 `echo __agent_probe__` 确认控制权；断线重连会再弹窗，告知用户只需再次登录一次。
4. **连续快速失败达阈值即停止**：`--askpass` 在 5 min 内连续失败达 `--max-auth-failures`（默认 3）次即停止并打印重跑命令。先确认用户在场；无人值守不得反复重试，接近 sshd/堡垒机次数限制前停止并询问用户。连接持续 ≥5 min 后断开不计失败。
5. 回退：无法弹窗、缺图形会话或助手启动失败 → §2.4 人机接力；用户已接管 → 先请求交还（§2.4，无需再次认证），无法交还再另开终端（会再次要求密码与验证码）。密码主机默认不用 `scp`/隧道，以免再次认证：小文件按 §6 经会话传，大文件先问用户方案。

## 4. 备用通道：`ssh_run.py run`（新建连接）

仅在终端不可用，或本就需要独立连接（探测新连接、故障对照、纯脚本化自动化）时用；边界见 §0.1、§2.3，故障窗口内不新建连接。

```sh
python "$S/ssh_run.py" run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python "$S/ssh_run.py" run <别名> --timeout 60 -- bash -lc 'cd <write_root>/proj && make -j8'
python "$S/ssh_run.py" run <别名> --dry-run -- bash -lc 'ls -l ~'
```

- 远端命令写在 `--` 后作为 argv（脚本用 `shlex.join` 转义，本地无需嵌套引号）；需登录环境用 `-- bash -lc '...'`，否则 `-- cmd args`。host 不得以 `-` 开头，防 `-oProxyCommand` 注入。一次连接执行一组相关命令；默认不申请 TTY，确需用 `--tty`，不得用于密码认证。
- 其余选项（`--log`、`--timeout`、`--tail`、`--full`、`--tty`、`--stdin-file`、`--stdin`、`--connect-timeout`、`--dry-run`）、默认值与互斥见 `python "$S/ssh_run.py" run --help`。补充：`run --connect-timeout` 默认 **10**，`check` 默认 6；`--timeout` 默认不设，本地超时退出码 `124`（远端可能仍在运行 → 改用 tmux/nohup，不重复执行）；`255` 为 ssh 自身失败；本地错误退出码 `2`。

## 5. 长任务与后台

- 远端长任务不依赖 SSH 连接存活。常驻会话在远端有 tmux/screen 时已处于其中（会话名见 `--session`）：前台任务断线不丢，重连回原会话，无需重启；并行任务用 `tmux new-window -d`、`tmux new -d`、`screen -dmS` 或 `nohup ... > log 2>&1 &`，无 tmux/screen 用 `nohup`。本地后台 job 仅维持本地 ssh 进程，`job_kill` 或宿主退出仍会断连。
- 会话中：`nohup ... &` 立即返回；交互式长命令用 `terminal_send(..., run_in_background: true)` + `job_output` 轮询；优先一条命令查看多项，如 `tail -n 20 <log>; ls -l <out>`。
- 超算/共享登录节点：Python 环境用于科学数据分析，通常在登录或测试节点运行；任务过重时先征得用户同意，再排队用计算节点（如 `sbatch`，分区/qos/`--mem` 按站点配置）。
- 结束/清理：确认退出码与产物后再删；`tmux kill-session` 属写操作，执行前须确认（§0 第 3 条）。

## 6. 文件传输

- **小文件经会话传输，不新建连接**：几十 KB 以内先在本地 base64 编码，再在会话执行 `base64 -d > <write_root>/tmp/x <<'EOF'` 并粘贴编码内容，结束标记 `EOF` 须顶格；下载用 `base64 -w0 <file>` 读输出。
- **大文件/二进制用 `scp`（新连接）**：先确认远端目录、权限与空间，远端路径须在 `<write_root>` 下；覆盖/删除先确认；传完比对哈希（本机 `Get-FileHash`、`shasum -a 256` 或 `sha256sum`，远端 `sha256sum`）；本地路径在前，递归目录用 `-r`。

```sh
scp -o BatchMode=yes ./local.csv <别名>:<write_root>/tmp/
scp -o BatchMode=yes <别名>:<write_root>/out/result.csv ./result.csv
```

- 故障窗口内 `scp`/`sftp` 会挂起（§2.3）：改用会话内 base64 或等健康窗口。Track B 主机不得用 `scp`（固定 `-o BatchMode=yes`，认证直接失败且不弹窗）：小文件经会话 base64，大文件先问用户方案。

## 7. 端口转发

- 隧道必为**新连接**：`ssh -N -o ExitOnForwardFailure=yes -L <本地端口>:localhost:<远端端口> <别名>`，经本机后台 job 运行并记 job id，用毕 `job_kill`；本技能不用 ControlMaster，每条隧道独立，不得用 `ssh -O`。
- 有故障窗口的主机应在健康窗口预先建立并保持隧道，窗口内不得新建；Track B 主机不得为隧道再建连接，以免再次认证；确有需要先说明风险。
- 不得用 `-R` 将内网/本机服务暴露到公网；确有需要先说明风险。

## 8. 故障排查

按现象查 `references/troubleshooting.md`（含 `check` status 释义与 JSON 字段）。**三项底线**：主机密钥不一致立即停止并报告，绝不用 `StrictHostKeyChecking=no`；连接/认证/主机密钥异常立即停止；同一操作失败两次即停止。

## 9. 脚本自测

修改脚本后：`python -m unittest discover -s "$S" -p "test_*.py"`。测试仅本地运行，不建连接；跳过条件与 `--dry-run` 核对见 `references/selftest.md`。
