---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、侧边栏常驻会话（命令均在会话中执行、被用户接管优先交还、无法交还时可重开、连接断开后自动重连）、非交互安全执行与输出治理、tmux/screen 长任务保活、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "2.14"
  updated: "2026-12-18"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作（常驻会话优先）

流程：认证分类（`LOCAL_HOSTS.md` 已知则跳过）→ 开 / 复用该主机常驻会话（被用户接管时先请用户交还，无法交还时才另开，§2.4）→ **远端命令均在会话中执行**（无法使用时采用 §4）→ 输出保存至文件 → 报告。

脚本仅使用 Python 标准库，Windows / macOS / Linux 通用：`scripts/ssh_run.py`（`hosts` / `check` / `run`；`run` 是备用通道，§4）、`scripts/keepalive_ssh.py`（常驻会话，§2）、`scripts/askpass_setup.py`（安装 Track B 口令助手，§3）；自测见 §9。

**命令约定**：脚本目录记作 `S`，每个新 shell 中先设置一次——agent 的每次工具调用、每个侧边栏终端都是新进程，同一次调用中先设置再使用：

```powershell
$S = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts"   # Windows（PowerShell 5.1 / 7.x 均可，版本见本机 LOCAL_HOSTS.md）
```

```sh
S="$HOME/.dsh/skills/ssh-remote-ops/scripts"                   # macOS / Linux
```

下文本机命令在两种 shell 中写法相同；macOS / Linux 上 `python` 通常名为 `python3`。远程命令一律使用 Linux shell 语法。PowerShell 中不得将这些脚本的输出再接 `Select-Object`：中文会出现乱码，`-First` 会提前终止脚本（见 `references/platform.md`）；需要截断时使用脚本自带的 `--tail`。

## 0. 硬约束

1. **终端始终最高优先级，且尽量只使用一个**：远端命令均在侧边栏常驻会话中执行（§2）。有可用会话时即复用，单条一次性命令也使用该会话；终端被用户接管时先请用户交还，继续使用同一终端（§2.4），无法交还时才另开，不因此改用新连接。`ssh_run.py run`、`scp`、隧道都是新建连接，仅在终端确实无法使用或明确需要独立连接时使用（§4）；故障窗口内不新建连接、不重试（§2.3）。
2. **认证归用户**：绝不代输密码 / 验证码，凭证不得进入命令、环境变量、脚本、聊天、日志；不使用 `sshpass` / `expect` / UI 自动化。密码主机采用 `--askpass` 弹窗（§3），无法使用时才采用人机接力（§2.4）；sudo 需要密码时同样由用户在终端输入，或先用 `sudo -n` 确认免密。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）可直接执行；`sudo`、`rm`、覆盖文件、`kill`、重启 / 停服务、`pip install`、`sbatch` / 提交作业、修改 `~/.bashrc` 或系统配置 → 先展示具体命令与影响，确认后执行。
4. **写入边界**：服务器默认只读；写入仅限 `write_root`（该主机 `~/dsh-work`，见 `LOCAL_HOSTS.md`），内部路径任意。首次创建目录 `umask 077 && mkdir -p`，写入前核对属主 / 权限与 `df -h`（超算查 `quota` / `mmlsquota`）；大文件或 I/O 密集任务用站点 scratch/work（属 `write_root` 之外，先确认）。不写入 home 根、系统 `/tmp`、`/etc`、系统目录、他人目录；产物回传后按清单只删除本任务文件。
5. **不擅自修改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 仅在用户明确要求时修改。唯一例外：`check` / 会话 / `run` 首连使用 `StrictHostKeyChecking=accept-new` 记录**首次遇到**的主机密钥（不覆盖、不关闭校验；不一致时按 §8 停止操作）。
6. **输出与失败**：大段输出应先将完整内容写入远端日志文件，再使用 `tail` / `grep` 查看摘要，避免将全部输出载入上下文；会话内命令使用结束标记判断是否完成（§2.2）。连接 / 认证 / 主机密钥异常时立即停止操作，按 §8 报告；同一操作失败两次即停止。

先阅读同目录的 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略、不入库）：它记录各主机的 `别名`、`用途`、`认证方式`、`write_root`、`已知故障 / 备注`，以及本机环境（客户端版本、侧边栏 shell、口令助手）。文件不存在时，复制 `LOCAL_HOSTS.example.md` 并补全；新主机先执行 `check`（§1）。

## 1. 认证与主机（只读）

- **`LOCAL_HOSTS.md` 已记录的主机** → 无需执行 `check`，直接按该行记录的方式打开或复用常驻会话（§2）。`check` 只用于未知主机、认证异常与连通性诊断。

```sh
python "$S/ssh_run.py" hosts                    # ~/.ssh/config 的 Host 别名（不跟进 Include）
python "$S/ssh_run.py" check <别名> --connect-timeout 10
```

- `check` 输出一行 JSON 和结论；**按输出内容操作**，末行与退出码给出下一步。status：`key_ok`、`needs_interactive`、`publickey_rejected`、`missing_identity`、`hostkey`、`dns`、`network`、`timeout`、`unknown_probe`、`unknown`（释义、JSON 字段与处置见 `references/troubleshooting.md`）。`hostkey` 异常时立即停止操作并报告，绝不关闭主机密钥校验。
- 查看解析后的配置使用 `ssh -G <别名>`（不连接）；多跳 / 跳板机在 config 中配置 `ProxyJump` / `ProxyCommand`，`ssh`、会话、`scp` 均会使用该配置，无需逐跳登录。下文 `<write_root>` 即该主机 `~/dsh-work`。
- **平台差异**：Windows 无 ControlMaster 与 `rsync`（用 `scp` / `sftp`），`ssh-agent` 默认停用；macOS / Linux 常自带 `rsync`，ControlMaster 本技能不配置。完整对照、Track B 助手与机制说明见 `references/platform.md`；换机后将实测结果记录到 `LOCAL_HOSTS.md`。

## 2. 常驻会话（远端命令的主通道）

### 2.1 开 / 复用

1. 使用 `terminal_list` 查看该主机的 agent 终端：`control=agent` → 复用；`control=user` → 只读，按 §2.4 请用户交还；无终端 → `terminal_open(type="shell", name="<别名>")`。`user_terminal_list` 只列用户控制的终端，不能用作复用判断。`terminal_*` 是**持久终端**，跨调用保持状态且可接管，也是唯一能承载 `ssh -t` 的通道；一次性 shell 无法运行常驻连接。同一主机尽量只保留一个 agent 终端，用户控制中的终端也计入：另开前先告知用户，交还后关闭多余的终端，最终只保留一个。
2. 在该终端中启动常驻连接：

   ```sh
   python "$S/keepalive_ssh.py" <别名>                        # Track A
   python "$S/keepalive_ssh.py" <别名> --wait-healthy         # 已知新连接间歇阻塞（§2.3）
   python "$S/keepalive_ssh.py" <别名> --askpass              # Track B（§3）
   ```

   `S` 只需在该终端中设置一次；中断后在**同一终端**重新运行最后一条命令，不得新开终端。**以 `LOCAL_HOSTS.md` 记录的实测 shell 为准，打开终端后先核对版本**，本地命令按该版本语法编写。
3. 脚本行为：远端依次尝试 `tmux` → `screen` → 普通登录 shell；连接断开后自动重连，连续失败时按指数退避。全部选项（`--session`、`--retry-seconds`、`--check-timeout`、`--max-auth-failures`、`--askpass`、`--askpass-helper`、`--wait-healthy`、`--dry-run`）、默认值与退出码以 `python "$S/keepalive_ssh.py" --help` 为准。另有三点说明：`--wait-healthy` 仅当状态为 `timeout` 时才可能处于故障窗口并退避重试，其他状态立即停止；`--askpass` 连续快速失败达到阈值即停止，并请用户确认在场；`--askpass-helper` 仅可与 `--askpass` 同用，`--askpass` 与 `--wait-healthy` 互斥。
4. 提示符出现后，使用 `terminal_send` 发送 `echo __agent_probe__` 确认控制权；若返回 `The user has taken over this terminal; ...`，按 §2.4 处理，交还后先执行 `terminal_read` 再重新发送。若约 30 s 后仍无提示符，说明新连接被服务端挂起（故障主机见 `LOCAL_HOSTS.md`）：按 §2.3 中断后，在同一终端重新运行并加 `--wait-healthy`。

### 2.2 执行命令（结束标记协议）

- 每次发送一条命令，用开始 / 结束标记包裹；`terminal_read` 读到结束标记后再发送下一条。不得并发，也不得在同一会话中混用前后台任务。
- 可复制的模板（需要退出码时取 `${PIPESTATUS[0]}`，即管道第一条命令的退出码，而非 `tail` 的退出码；短命令可省略管道）：

  ```bash
  echo __DSH_BEGIN__; cd ~/dsh-work/<task> && make -j8 2>&1 | tail -n 40; echo __DSH_RC__=${PIPESTATUS[0]}; echo __DSH_END__
  ```
- 多行脚本：在本地编写 → 按 §6 的小文件方式保存到 `<write_root>/tmp/x.sh` → 在会话中运行 `bash <write_root>/tmp/x.sh`；或在会话内使用 heredoc（`bash <<'DSH_EOF'` … `DSH_EOF`，**整段顶格粘贴**，结束行不能有缩进）。
- 大段输出 / 长时间等待：远端执行 `> <write_root>/logs/x.log 2>&1 &` 后，用短命令 `tail -n 40` 轮询；交互式长命令使用 `terminal_send(..., run_in_background: true)` + `job_output`；`terminal_read` 只读取最近若干行。不要直接操作交互式程序（vim、top 等），应改用非交互等价命令（`sed`、`ps`、`top -b -n1`）。

### 2.3 断开连接、故障窗口与重连

- 断开后脚本自动重连；远端 tmux/screen 作业不受影响；在远端 `exit` 只结束本次会话，脚本仍保持运行。
- **故障窗口**（有此类故障的主机见 `LOCAL_HOSTS.md`）：新连接在 sshd 会话建立阶段阻塞，**已建立会话完全不受影响**。窗口内只操作既有会话；`run`、`scp`、新终端、新隧道都会挂起——不重试、不尝试其他方式。
- **中断（Ctrl+C）**：已连接时只中断远端前台命令、保留会话；需要停止脚本（连接中 / 等待健康窗口 / 倒计时）时才使用 `terminal_signal(SIGINT)`；平台按键差异与实测见 `references/platform.md`。卡住：发送 `SIGINT` → 确认本地提示符恢复 → 在**同一终端**重新运行（加 `--wait-healthy`）；若仍在重连倒计时，期间再发送一次 `SIGINT` 并等待提示符，循环仍在运行时不要输入命令。脚本等待健康窗口（`--wait-healthy`）时不要操作终端，恢复后会自动重新连接。
- 停止常驻会话：关闭该终端即可；用户控制期间不得关闭（见 §2.4）。远端无 tmux/screen 时，普通 shell 随连接断开，长任务按 §5 处理。

### 2.4 用户接管终端（交还优先）

- `control=agent` → 正常使用；`control=user` → 只读等待（`terminal_read` / `user_terminal_read`），不执行 send / signal / close，并请用户点击终端右上角的「交还给 Agent」。交还不会自动通知，应等待用户告知或查询一次 `terminal_list`，不得轮询催促。交还只对 agent 使用 `terminal_open` 打开的终端有效；用户自行打开的终端没有交还按钮。
- 交还后先执行 `terminal_read`：若远端提示符存在且输入为空 → 执行 `echo __agent_probe__` 后按 §2.2 继续；若输入行有残留内容 → 确认已回到 shell（本地或远端）后，用 `terminal_send("\x03", submit=false)` 清除该行，再执行探测；若仍处于重连倒计时 → 等待，或按 §2.3 中断后在同一终端重新运行；若只剩本地提示符 → 在同一终端重新运行 §2.1 的 `keepalive_ssh.py`；若屏幕显示密码 / 验证码或远端程序正在运行 → 不发送、不操作，等待用户处理，不回读可能含验证码的 scrollback。**应依据远端屏幕判断，不要依据本地前台判断能否发送**；本技能终端的前台通常是 ssh，而非本地 shell。
- **用户控制期间不得使用 `terminal_close`**：该操作仅将终端从 agent 列表移除，shell 与进程会继续为用户运行，此后无法再交还；不得用它抢占终端。
- 备选方案：若用户需要继续使用、无法交还或确需并行，另开一个终端 → `terminal_open(type="shell", name="<别名>-2")`。远端会话名必须更换，例如 `--session dsh-agent`；否则 `tmux new -A` / `screen -xRR` 会挂入同一会话，导致两边输入穿插。Track B 会再次弹出密码 + 验证码，须先告知用户；对「新连接间歇挂起」的主机应添加 `--wait-healthy`。用户交还后关闭多余的终端，只保留一个；另开也无法使用且不在故障窗口 → §4。
- 人机接力是最后手段，仅在终端与 `run` 都无法使用时采用：每次提供**一个可直接粘贴的块**，用户按回车、看到结束标记后回复「完成」，agent 再读取输出；批量命令使用 §2.2 的 heredoc。需要认证时，只让用户在终端完成，不得让用户在聊天中发送密码 / 验证码。

## 3. 密码 + 二次验证（Track B：GUI 弹窗认证）

当 `check` 返回 `needs_interactive` 时使用本流程：`SSH_ASKPASS_REQUIRE=force` 会令 ssh 改用本机 GUI 助手读取口令（要求 OpenSSH ≥ 8.4），按键不会进入 DSH 终端；认证后同样按 §2 执行。

1. 首次准备：安装口令助手（每台机器一次；换机或助手源码更新后重新运行）：

   ```sh
   python "$S/askpass_setup.py"
   ```
   自定义 `--out`、平台矩阵、默认安装位置与查找顺序见 `references/platform.md` 与 `--help`。
2. 按 §2.1 打开或复用终端，运行 `python "$S/keepalive_ssh.py" <别名> --askpass`。**优先使用本仓库源码生成或编译的可信助手**；助手不存在时会回退到系统自带的 askpass（macOS / Linux），回退同样会获取口令，**发现回退时应立即告知用户**。指定的助手不存在时直接以退出码 2 结束；助手不含凭证，也不写入日志。
3. 桌面弹窗中由**用户本人**输入密码与动态码；agent 不代输、不读取回显、不记录日志。提示符出现后执行 `echo __agent_probe__` 确认控制权；连接断开并重连后会再次弹出窗口，应告知用户只需再次登录一次。
4. **连续快速失败达到阈值即停止**：`--askpass` 在 5 min 内连续失败达到 `--max-auth-failures`（默认 3）次即停止，并打印重新运行命令。应先确认用户在场；无人值守时不得反复重试，接近 sshd / 堡垒机次数限制前应停止操作并询问用户。连接持续 ≥5 min 后断开的不计入失败次数。
5. 回退：若无法弹出窗口、缺少图形会话或助手启动失败 → 按 §2.4 采用人机接力；若用户已接管 → 先请用户交还（§2.4，无需再次认证），无法交还时再另开终端，届时会再次要求输入密码与验证码。密码主机默认不使用 `scp` / 隧道，以免再次认证：小文件按 §6 通过会话传输，大文件先询问用户方案。

## 4. 备用通道：`ssh_run.py run`（新建连接）

仅在终端无法使用，或本就需要独立连接（探测新连接、故障对照、纯脚本化自动化）时使用；边界见 §0.1、§2.3，故障窗口内不新建连接。

```sh
python "$S/ssh_run.py" run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python "$S/ssh_run.py" run <别名> --timeout 60 -- bash -lc 'cd <write_root>/proj && make -j8'
python "$S/ssh_run.py" run <别名> --dry-run -- bash -lc 'ls -l ~'
```

- 远端命令写在 `--` 后作为 argv（脚本使用 `shlex.join` 转义，本地无需嵌套引号）；需要登录环境时使用 `-- bash -lc '...'`，否则使用 `-- cmd args`。host 不得以 `-` 开头，以防 `-oProxyCommand` 注入。一次连接执行一组相关命令；默认不申请 TTY，确需时使用 `--tty`，但不得用于密码认证。
- 其余选项（`--log`、`--timeout`、`--tail`、`--full`、`--tty`、`--stdin-file`、`--stdin`、`--connect-timeout`、`--dry-run`）、默认值与互斥关系以 `python "$S/ssh_run.py" run --help` 为准。补充说明：`run --connect-timeout` 默认 **10**，`check` 默认 6；`--timeout` 默认不设，本地超时退出码为 `124`（远端可能仍在运行 → 改用 tmux/nohup，不要重复执行）；`255` 表示 ssh 自身失败；本地错误退出码为 `2`。

## 5. 长任务与后台

- 远端长任务不依赖 SSH 连接存活。常驻会话在远端有 tmux/screen 时已处于其中（会话名见 `--session`）：前台任务在连接断开后不会丢失，重连后回到原会话，无需重新启动；并行任务使用 `tmux new-window -d`、`tmux new -d`、`screen -dmS` 或 `nohup ... > log 2>&1 &`，无 tmux/screen 时使用 `nohup`。本地后台 job 仅维持本地 ssh 进程，`job_kill` 或宿主退出仍会导致连接断开。
- 会话中：`nohup ... &` 立即返回；交互式长命令使用 `terminal_send(..., run_in_background: true)` + `job_output` 轮询；优先通过一条命令查看多项内容，例如 `tail -n 20 <log>; ls -l <out>`。
- 超算 / 共享登录节点：Python 环境一般用于科学数据分析，通常在登录节点或测试节点运行；判断任务量过重时，征得用户同意后排队使用计算节点，例如通过 `sbatch` 提交，分区 / qos / `--mem` 按站点配置。
- 结束 / 清理：确认退出码与产物后再删除；`tmux kill-session` 属写操作，执行前须确认（§0 第 3 条）。

## 6. 文件传输

- **小文件通过会话传输，不新建连接**：几十 KB 以内的文件先在本地进行 base64 编码，再在会话中执行 `base64 -d > <write_root>/tmp/x <<'EOF'` 并粘贴编码内容，结束标记 `EOF` 须顶格；下载侧用 `base64 -w0 <file>` 读取输出。
- **大文件 / 二进制文件使用 `scp`（新连接）**：先确认远端目录、权限与空间，远端路径须位于 `<write_root>` 下；覆盖 / 删除前先确认；传输完成后比对哈希（本机使用 `Get-FileHash`、`shasum -a 256` 或 `sha256sum`，远端使用 `sha256sum`）；本地路径在前，递归传输目录时使用 `-r`。

```sh
scp -o BatchMode=yes ./local.csv <别名>:<write_root>/tmp/
scp -o BatchMode=yes <别名>:<write_root>/out/result.csv ./result.csv
```

- 故障窗口内 `scp` / `sftp` 会挂起（§2.3）：应改用会话内 base64 传输，或等待健康窗口。Track B 主机不得使用 `scp`，因其固定使用 `-o BatchMode=yes`，认证会直接失败且不会弹窗：小文件通过会话内 base64 传输，大文件先询问用户方案。

## 7. 端口转发

- 隧道必然是**新连接**：`ssh -N -o ExitOnForwardFailure=yes -L <本地端口>:localhost:<远端端口> <别名>`，通过本机后台 job 运行并记录 job id，使用完毕后调用 `job_kill`；本技能不使用 ControlMaster，每条隧道均独立，不得使用 `ssh -O`。
- 有故障窗口的主机应在健康窗口内预先建立并保持隧道，窗口内不得新建；Track B 主机不得为隧道再建连接，以免再次认证；确有需要时先说明风险。
- 不得使用 `-R` 将内网 / 本机服务暴露到公网；确有需要时先说明风险。

## 8. 故障排查

按现象查阅 `references/troubleshooting.md` 的对照表（含 `check` status 释义与 JSON 字段）。**三项底线**：主机密钥不一致 → 立即停止操作并报告，绝不使用 `StrictHostKeyChecking=no`；连接 / 认证 / 主机密钥异常时立即停止操作；同一操作失败两次即停止。

## 9. 脚本自测

修改脚本后：`python -m unittest discover -s "$S" -p "test_*.py"`。测试仅在本地运行，不建立连接；跳过条件与 `--dry-run` 核对见 `references/selftest.md`。
