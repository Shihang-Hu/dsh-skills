---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、侧边栏常驻会话（命令都走会话、被用户接管优先交还、交还不了可重开、断线自动重连）、非交互安全执行与输出治理、tmux/screen 长任务保活、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "2.13"
  updated: "2026-12-18"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作（常驻会话优先）

流程：认证分类（`LOCAL_HOSTS.md` 已知则跳过）→ 开 / 复用该主机常驻会话（被用户接管先请交还，交还不了才另开，§2.4）→ **远端命令都在会话里执行**（走不通才用 §4）→ 输出落盘 → 报告。

脚本只用 Python 标准库，Windows / macOS / Linux 同一套：`scripts/ssh_run.py`（`hosts` / `check` / `run`；`run` 是备用通道，§4）、`scripts/keepalive_ssh.py`（常驻会话，§2）、`scripts/askpass_setup.py`（安装 Track B 口令助手，§3）；自测见 §9。

**命令约定**：脚本目录记作 `S`，每个新 shell 里先设一次——agent 的每次工具调用、每个侧边栏终端都是新进程，同一调用里先设再用：

```powershell
$S = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts"   # Windows（PowerShell 5.1 / 7.x 均可，版本见本机 LOCAL_HOSTS.md）
```

```sh
S="$HOME/.dsh/skills/ssh-remote-ops/scripts"                   # macOS / Linux
```

下文本机命令在两种 shell 里写法相同；macOS / Linux 上 `python` 通常叫 `python3`。远程命令一律是 Linux shell 语法。PowerShell 不要把这些脚本的输出再接 `Select-Object`：中文会乱码，`-First` 会提前掐断脚本（见 `references/platform.md`）；要截断用脚本自带的 `--tail`。

## 0. 硬约束（唯一完整清单，后文只引用）

1. **终端始终最高优先级，且尽量只用一个**：远端命令都走侧边栏常驻会话（§2）——有可用会话就复用（一次性的单条命令也走它）；被用户接管先请其交还、仍用同一个（§2.4），交还不了才另开，不因此改走新连接。`ssh_run.py run`、`scp`、隧道都是新建连接，只在终端确实走不通或明确需要独立连接时用（§4）；故障窗口内不新建连接、不重试（§2.3）。
2. **认证归用户**：绝不代输密码 / 验证码，凭证不进命令、环境变量、脚本、聊天、日志；不用 `sshpass` / `expect` / UI 自动化。密码主机用 `--askpass` 弹窗（§3），走不通才人机接力（§2.4）；sudo 需要密码时同样由用户在终端输入，或先用 `sudo -n` 确认免密。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）直接做；`sudo`、`rm`、覆盖文件、`kill`、重启 / 停服务、`pip install`、`sbatch` / 提交作业、改 `~/.bashrc` 或系统配置 → 先展示具体命令与影响，确认后执行。
4. **写入边界**：服务器默认只读；写入限 `write_root`（该主机 `~/dsh-work`，见 `LOCAL_HOSTS.md`），内部路径任意。首次建目录 `umask 077 && mkdir -p`，写前核对属主 / 权限与 `df -h`（超算查 `quota` / `mmlsquota`）；大文件或 I/O 密集任务用站点 scratch/work（属 `write_root` 之外，先确认）。不写 home 根、系统 `/tmp`、`/etc`、系统目录、他人目录；产物回传后按清单只删本任务文件。
5. **不擅自改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 仅在用户明确要求时改。唯一例外：`check` / 会话 / `run` 首连用 `StrictHostKeyChecking=accept-new` 记录**首次见到**的主机密钥（不覆盖、不关校验；不一致按 §8 停手）。
6. **输出与失败**：大输出先落远端日志再 `tail` / `grep`，不灌上下文；会话内命令用结束标记判完成（§2.2）。连接 / 认证 / 主机密钥异常立即停手，按 §8 报告；同一操作失败两次即停。

先读同目录 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略、不入库）：各主机的 `别名`、`用途`、`认证方式`、`write_root`、`已知故障 / 备注`，以及本机环境（客户端版本、侧边栏 shell、口令助手）；不存在时复制 `LOCAL_HOSTS.example.md` 补全，新主机先 `check`（§1）。

## 1. 认证与主机（只读）

- **已知主机**（`LOCAL_HOSTS.md` 有记录）→ 不必 `check`，直接按该行方式开 / 复用常驻会话（§2）。`check` 只用于未知主机、认证异常、连通性诊断。

```sh
python "$S/ssh_run.py" hosts                    # ~/.ssh/config 的 Host 别名（不跟进 Include）
python "$S/ssh_run.py" check <别名> --connect-timeout 10
```

- `check` 输出一行 JSON 和结论；**照输出行动**，末行与退出码给出下一步。status：`key_ok`、`needs_interactive`、`publickey_rejected`、`missing_identity`、`hostkey`、`dns`、`network`、`timeout`、`unknown_probe`、`unknown`（释义、JSON 字段与处置见 `references/troubleshooting.md`）。`hostkey` 异常立即停手报告，绝不关闭主机密钥校验。
- 看解析后的配置用 `ssh -G <别名>`（不连接）；多跳 / 跳板机在 config 配 `ProxyJump` / `ProxyCommand`，`ssh`、会话、`scp` 自动走，不要逐跳登录。下文 `<write_root>` 即该主机 `~/dsh-work`。
- **平台差异**：Windows 无 ControlMaster 与 `rsync`（用 `scp` / `sftp`），`ssh-agent` 默认停用；macOS / Linux 常自带 `rsync`，ControlMaster 本技能不配置。完整对照、Track B 助手与机制说明见 `references/platform.md`；换机后把实测结果记进 `LOCAL_HOSTS.md`。

## 2. 常驻会话（远端命令的主通道）

### 2.1 开 / 复用

1. `terminal_list` 查该主机的 agent 终端：`control=agent` → 复用；`control=user` → 只读，按 §2.4 请用户交还；没有 → `terminal_open(type="shell", name="<别名>")`。`user_terminal_list` 只列用户控制的终端，不能用作复用判断。`terminal_*` 是**持久终端**（跨调用保状态、可接管），也是唯一能承载 `ssh -t` 的通道；一次性 shell 跑不了常驻连接。同主机尽量只留一个 agent 终端（用户控制中的也算）：另开先告知，交还后关掉多开的，回到一个。
2. 在该终端里启动常驻连接：

   ```sh
   python "$S/keepalive_ssh.py" <别名>                        # Track A
   python "$S/keepalive_ssh.py" <别名> --wait-healthy         # 已知新连接间歇阻塞（§2.3）
   python "$S/keepalive_ssh.py" <别名> --askpass              # Track B（§3）
   ```

   `S` 只需在该终端里设一次；中断后在**同一终端**重跑最后一条（不要新开终端）。**以 `LOCAL_HOSTS.md` 记录的实测 shell 为准，开终端先核对版本**，本地命令按该版本语法写。
3. 脚本行为：远端尝试 `tmux` → `screen` → 普通登录 shell；断开自动重连、连续失败指数退避。全部选项（`--session`、`--retry-seconds`、`--check-timeout`、`--max-auth-failures`、`--askpass`、`--askpass-helper`、`--wait-healthy`、`--dry-run`）、默认值与退出码以 `python "$S/keepalive_ssh.py" --help` 为准。另记三条：`--wait-healthy` 只有 `timeout` 可能是故障窗口、才退避重试（其它状态立即停止）；`--askpass` 连续快速失败达阈值即停并请用户确认在场；`--askpass-helper` 仅随 `--askpass`，`--askpass` 与 `--wait-healthy` 互斥。
4. 提示符出现后 `terminal_send` 发 `echo __agent_probe__` 确认控制权；返回 `The user has taken over this terminal; ...` → §2.4（交还后先 `terminal_read` 再重发）。约 30 s 仍无提示符 = 新连接被服务端挂住（故障主机见 `LOCAL_HOSTS.md`）：按 §2.3 中断后在同一终端重跑（加 `--wait-healthy`）。

### 2.2 执行命令（结束标记协议）

- 一次一条，用开始 / 结束标记包住；`terminal_read` 读到结束标记再发下一条。不并发、不前后台混用同一会话。
- 可复制模板（要退出码取 `${PIPESTATUS[0]}`，即管道第一条命令、不是 `tail`；短命令去掉管道即可）：

  ```bash
  echo __DSH_BEGIN__; cd ~/dsh-work/<task> && make -j8 2>&1 | tail -n 40; echo __DSH_RC__=${PIPESTATUS[0]}; echo __DSH_END__
  ```
- 多行脚本：本地写好 → 按 §6 小文件方式落到 `<write_root>/tmp/x.sh` → 会话里 `bash <write_root>/tmp/x.sh`；或会话内 heredoc（`bash <<'DSH_EOF'` … `DSH_EOF`，**整段顶格粘贴**，结束行不能有缩进）。
- 大输出 / 长等待：远端 `> <write_root>/logs/x.log 2>&1 &` 后短命令 `tail -n 40` 轮询；交互式长命令 `terminal_send(..., run_in_background: true)` + `job_output`；`terminal_read` 只取最近若干行。交互式程序（vim、top 等）不要操作，改用非交互等价（`sed`、`ps`、`top -b -n1`）。

### 2.3 掉线、故障窗口、重连

- 断开后脚本自动重连；远端 tmux/screen 作业不受影响；在远端 `exit` 只结束本次会话，脚本仍在。
- **故障窗口**（有此类故障的主机见 `LOCAL_HOSTS.md`）：新连接在 sshd 会话建立阶段阻塞，**已建立会话完全不受影响**。窗口内只操作既有会话；`run`、`scp`、新终端、新隧道都会挂——不重试、不换花样试。
- **中断（Ctrl+C）**：已连接时只中断远端前台命令、保留会话；要停脚本（连接中 / 等健康窗口 / 倒计时）才用 `terminal_signal(SIGINT)`；平台按键差异与实测见 `references/platform.md`。卡住：发 `SIGINT` → 确认本地提示符回来 → 在**同一终端**重跑（加 `--wait-healthy`）；若还在重连倒计时，期间再发一次 `SIGINT` 后等提示符，循环活着时不要输入命令。脚本在等窗口（`--wait-healthy`）时别动终端，恢复后自动接上。
- 停止常驻会话：关闭该终端即可（用户控制中不要关，见 §2.4）；远端无 tmux/screen 时普通 shell 随连接断开，长任务按 §5。

### 2.4 用户接管终端（交还优先）

- `control=agent` → 正常用；`control=user` → 只读等待（`terminal_read` / `user_terminal_read`），不 send / signal / close，请用户点终端右上角的「交还给 Agent」；交还没有自动通知，等用户说一声或查一次 `terminal_list`，不轮询催促。交还只对 agent 用 `terminal_open` 开的终端有效（用户自己开的没有交还按钮）。
- 交还后先 `terminal_read`：远端提示符且输入为空 → `echo __agent_probe__` 后按 §2.2 继续；输入行有残留 → 确认回到 shell（本地或远端）后用 `terminal_send("\x03", submit=false)` 清行再 probe；仍是重连倒计时 → 等或按 §2.3 中断后同终端重跑；只剩本地提示符 → 同终端重跑 §2.1 的 `keepalive_ssh.py`；屏幕是密码 / 验证码或远端程序在跑 → 不发、不操作，等用户处理，不回读可能含验证码的 scrollback。**按远端屏幕判断，不用本地前台判断能否发送**（本技能终端前台通常是 ssh，不是本地 shell）。
- **用户控制期间不要 `terminal_close`**：它只把终端从 agent 列表移除，shell 和进程继续为用户跑，之后不能再交还；别用它抢终端。
- 备选：另开一个（用户要继续用、不能交还或确需并行）→ `terminal_open(type="shell", name="<别名>-2")`；远端会话名必须换（如 `--session dsh-agent`，否则 `tmux new -A` / `screen -xRR` 挂进同一会话、两边输入穿插）；Track B 会再弹一次密码 + 验证码，先告知；有「新连接间歇卡死」的主机加 `--wait-healthy`。用户交还后关掉多开的，回到一个；另开也走不通且不在故障窗口 → §4。
- 人机接力是最后手段（终端与 `run` 都走不通时）：每次给**一个可直接粘贴的块**，用户回车、看到结束标记后回复「完成」，agent 再读输出；批量命令用 §2.2 heredoc。需要认证时只让用户在终端完成，别让用户在聊天里发密码 / 验证码。

## 3. 密码 + 二次验证（Track B：GUI 弹窗认证）

`check` = `needs_interactive` 时用：`SSH_ASKPASS_REQUIRE=force` 让 ssh 改调本机 GUI 助手读口令（OpenSSH ≥ 8.4），按键不进 DSH 终端；认证后同样走 §2。

1. 首次准备：安装口令助手（每台机器一次；换机或助手源码更新后重跑）：

   ```sh
   python "$S/askpass_setup.py"
   ```
   自定义 `--out`、平台矩阵、默认落点与查找顺序见 `references/platform.md` 与 `--help`。
2. 按 §2.1 打开 / 复用终端，运行 `python "$S/keepalive_ssh.py" <别名> --askpass`。**优先用本仓库源码生成 / 编译的可信助手**；不存在时会回退系统自带 askpass（macOS / Linux），回退同样会拿到口令，**发现回退先告知用户**。点名的助手不存在直接退出 2；助手不含凭证、不写日志。
3. 桌面弹窗由**用户本人**输入密码与动态码；agent 不代输、不读回显、不记日志。提示符出现后 `echo __agent_probe__` 确认控制权；掉线重连会再次弹窗，告诉用户只需再登录这一次。
4. **连续快速失败达阈值即停**：`--askpass` 在 5 min 内连续失败达 `--max-auth-failures`（默认 3）次即停并打印重跑命令——先确认用户在场，无人值守不要反复重跑，接近 sshd / 堡垒机次数限制前停手问用户；存活 ≥5 min 后掉线不计入。
5. 回退：弹不出窗口、缺图形会话或助手启动失败 → 按 §2.4 人机接力；用户已接管 → 先请交还（§2.4，不用再认证），交还不了再另开（会再弹一次密码 + 验证码）。密码主机默认不用 `scp` / 隧道（会再认证）：小文件按 §6 走会话，大文件先问用户方案。

## 4. 备用通道：`ssh_run.py run`（新建连接）

只在终端走不通，或本就需要独立连接（探测新连接、故障对照、纯脚本化自动化）时用；边界见 §0.1、§2.3，故障窗口内不新建连接。

```sh
python "$S/ssh_run.py" run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python "$S/ssh_run.py" run <别名> --timeout 60 -- bash -lc 'cd <write_root>/proj && make -j8'
python "$S/ssh_run.py" run <别名> --dry-run -- bash -lc 'ls -l ~'
```

- 远端命令写在 `--` 后作为 argv（脚本用 `shlex.join` 转义，本地不用嵌套引号）；要登录环境用 `-- bash -lc '...'`，否则 `-- cmd args`。host 不能以 `-` 开头（防 `-oProxyCommand` 注入）。一次连接跑完一组相关命令；默认不申请 TTY（确需 `--tty`，不用于密码认证）。
- 其余选项（`--log`、`--timeout`、`--tail`、`--full`、`--tty`、`--stdin-file`、`--stdin`、`--connect-timeout`、`--dry-run`）、默认值与互斥以 `python "$S/ssh_run.py" run --help` 为准。另记：`run --connect-timeout` 默认 **10**（`check` 默认 6）；`--timeout` 默认不设，本地超时 `124`（远端可能仍在跑 → 改 tmux/nohup，别重复执行）；`255` = ssh 自身失败；本地错误 = `2`。

## 5. 长任务与后台

- 远端长任务不依赖 SSH 连接存活。常驻会话在远端有 tmux/screen 时已处于其中（名见 `--session`）：前台任务断线不丢、重连回到原处，不必再起；并行任务用 `tmux new-window -d`、`tmux new -d`、`screen -dmS` 或 `nohup ... > log 2>&1 &`，无 tmux/screen 时用 `nohup`。本地后台 job 只保住本地 ssh 进程，`job_kill` / 宿主退出仍会断。
- 会话里：`nohup ... &` 立即返回；交互式长命令 `terminal_send(..., run_in_background: true)` + `job_output` 轮询；优先一条命令看多项（`tail -n 20 <log>; ls -l <out>`）。
- 超算 / 共享登录节点：Python 环境一般用于科学数据分析，一般在登录节点或测试节点运行；判断任务量过重时，征得用户同意后排队使用计算节点（如 `sbatch`，分区 / qos / `--mem` 按站点）。
- 结束 / 清理：确认退出码与产物再删；`tmux kill-session` 属写操作，先确认（§0 第 3 条）。

## 6. 文件传输

- **小文件（几十 KB 内）走会话，不新建连接**：本地 base64 后在会话里粘贴 `base64 -d > <write_root>/tmp/x <<'EOF' ... EOF`（顶格）；下载侧用 `base64 -w0 <file>` 读输出。
- **大文件 / 二进制用 `scp`（新连接）**：先确认远端目录、权限与空间，远端一端在 `<write_root>` 下；覆盖 / 删除先确认；传完比对哈希（本机 `Get-FileHash`、`shasum -a 256` 或 `sha256sum`，对远端 `sha256sum`）；本地在前，`-r` 递归。

```sh
scp -o BatchMode=yes ./local.csv <别名>:<write_root>/tmp/
scp -o BatchMode=yes <别名>:<write_root>/out/result.csv ./result.csv
```

- 故障窗口内 `scp` / `sftp` 会挂（§2.3）：改会话内 base64，或等健康窗口。Track B 主机不要用 `scp`（固定 `-o BatchMode=yes`，认证会直接失败、不会弹窗）：小文件走会话内 base64，大文件先问用户方案。

## 7. 端口转发

- 隧道必然是**新连接**：`ssh -N -o ExitOnForwardFailure=yes -L <本地端口>:localhost:<远端端口> <别名>`，本机后台 job 运行并记 job id，用完 `job_kill`；本技能不用 ControlMaster，每条独立，不要 `ssh -O`。
- 有故障窗口的主机在健康窗口内先建好并保持，窗口内不要新建；Track B 主机不要为隧道再建连接（会再认证），确需时先说明。
- 不要 `-R` 暴露内网 / 本机服务到公网，确需先说明风险。

## 8. 故障排查

按现象查 `references/troubleshooting.md` 的对照表（含 `check` status 释义与 JSON 字段）。**三条不可让步**：主机密钥不一致 → 停手报告，绝不 `StrictHostKeyChecking=no`；连接 / 认证 / 主机密钥异常立即停手；同一操作失败两次即停。

## 9. 脚本自测

改脚本后：`python -m unittest discover -s "$S" -p "test_*.py"`（纯本地、不建连）。跳过条件与 `--dry-run` 核对见 `references/selftest.md`。
