---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、非交互安全执行与输出治理、终端与连接尽量复用、tmux 长任务保活与断线恢复、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "1.8"
  updated: "2026-12-04"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作（协议 + 确定性执行器）

流程：**认证方式分类 → 选 Track → 单连接执行 → 输出落盘 → 报告**。执行器只用标准库 `scripts/ssh_run.py`（本机 OpenSSH 客户端即可）；测试 `scripts/test_ssh_run.py`。

## 0. 硬约束（必须遵守）

1. **复用优先**：同一主机复用已有会话/连接，不重复开终端。Track A 每次 `run` 都是新连接（无 ControlMaster，见 §1），相关命令应合并进一次 `run`；需持久 shell 时在终端常驻 ssh（配合远端 tmux）。确需多开（并行盯日志、多作业、隧道与 shell 并存）时说明理由即可；密码/二次验证主机每多开一次多一次密码 + 验证码，默认只开一个，确需多开先告知用户。
2. **认证归用户**：绝不代输密码/验证码，不把凭证写入命令、环境变量、脚本、聊天或日志；不用 `sshpass`/`expect`/自动化填表。密码主机只能人工认证：§3 的 GUI askpass（推荐），或回退由用户在本终端手输。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）可直接做；`sudo`、`rm -rf`、覆盖文件、`kill`、重启/停服务、`pip install`、`sbatch`/提交作业、改 `~/.bashrc` 或系统配置 → 先展示**具体命令与影响**，确认后执行。
4. **写入边界**：服务器默认可读；写入限定在 `write_root`（= 该主机 home 下的 `dsh-work/`，即 `~/dsh-work`，见 `LOCAL_HOSTS.md`），内部路径任意（`tmp/`、`logs/`、`out/`、`<task-slug>/` 仅为约定）。写 `write_root` 之外的路径须用户明确要求，并先展示路径与影响；未经要求不写 home 根、`/tmp`、`/etc`、系统目录或他人目录。
   - **创建与权限**：首次创建先 `umask 077` 再 `mkdir -p ~/dsh-work/{tmp,logs,out}`；已存在则先 `ls -la ~/dsh-work` 核对属主与内容，权限过宽用 `chmod -R go-rwx ~/dsh-work` 收紧。共享集群上避免日志/数据对同组或他人可读。
   - **存储分层**：home 只放脚本、日志与小产物；大文件或 I/O 密集任务改用站点 scratch/work（如 `$SCRATCH`/`$WORK`），属 `write_root` 之外的路径，先经用户确认再写；常用路径记入 `LOCAL_HOSTS.md` 备注列。
   - **空间与清理**：写入前 `df -h`；超算另查配额（gpfs 的 `df` 是整盘，用 `quota`/`mmlsquota` 或站点命令）。任务目录 `<task-slug>/` 自包含；产物先回传本地，再列清单清理远端 `tmp/` 与任务目录（只删本任务创建的）。
5. **不擅自改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 仅在用户明确要求时修改。唯一例外是 `check` 与 `run` 的首次连接：都会用 `StrictHostKeyChecking=accept-new` 把**首次见到的**主机密钥记录到 `known_hosts`（不覆盖已有条目、不关闭校验；不一致仍按 §7 停止）。
6. **输出治理**：远端输出写日志再 `tail`，不把整段日志灌进上下文；大输出在远端用 `grep`/`tail` 收窄。
7. **失败先停**：连接/认证/主机密钥异常时停止重试，按 §7 向用户报告，不要反复试错。

先读同目录的 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略、不入库）：内有各别名实测的认证方式与 `write_root`（= `~/dsh-work`）。不存在时复制 `LOCAL_HOSTS.example.md` 补全；未覆盖的主机先探测再决定 Track。

## 0.5 快速判断

- 只读查看/调试：`check` 确认认证方式 → Track A 用 `run`；写文件限 `~/dsh-work`。
- 写操作、sudo、删文件、提交作业：先展示命令与影响，确认后执行。
- 密码/二次验证：Track B 用 GUI askpass（§3），认证后先 `echo __agent_probe__` 确认控制权。
- 长任务：远端 `tmux`/`nohup`，超算用 `sbatch`；不要占用前台连接等它跑完。

## 1. 侦察：别名、认证方式（只读）

```powershell
$ssh = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\ssh_run.py"
python $ssh hosts                       # 列出 ~/.ssh/config 的 Host 别名
python $ssh check myserver              # 探测认证方式（只读远端；首次连接会记录 known_hosts）
python $ssh check gpu01 --connect-timeout 10
```

`check` 输出 JSON + 结论，`status` 取值：

| status | 含义 | 下一步 |
|---|---|---|
| `key_ok` | 密钥认证可用 | Track A |
| `needs_interactive` | 需要密码/二次验证 | Track B |
| `publickey_rejected` | 密钥被拒且服务器未提供密码/键盘交互 | 确认公钥已加入远端 `authorized_keys`；私钥带口令但 `ssh-agent` 未启用也会落到该状态（见 §7） |
| `missing_identity` | 配置里的私钥文件不存在 | 让用户修复 `IdentityFile` 路径或补回密钥 |
| `hostkey` | 主机密钥与 `known_hosts` 不一致 | **停止**，报告用户（重装或中间人） |
| `dns` / `network` / `timeout` | 网络/解析问题 | 检查 VPN、DNS、端口、fail2ban |
| `unknown` / `unknown_probe` | 无法归类或探测输出异常 | 用 `ssh -vv` 或 `run HOST -- bash -lc 'hostname'` 人工确认 |

`check` 退出码：`key_ok` 为 0，其它状态为 1——**这是探测结果而非脚本异常**，按 `status` 处理；本地无法启动 ssh（PATH 中未找到 OpenSSH 客户端）或参数非法时返回 2，属本地错误而非探测结果。

需要看别名解析后的配置（不连接）用 `ssh -G myserver`（HostName/User/Port/IdentityFile）；`hosts` 只读 `~/.ssh/config` 本体，不跟进 `Include`。多跳/跳板机在 config 里配 `ProxyJump`（或 `ProxyCommand`），`ssh`/`ssh_run.py`/`scp` 自动走，不要逐跳登录或传文件；主机密钥按最终目标校验。

下文示例的 `<write_root>` 指该主机写入根（= home 下的 `dsh-work/`，如 `/data/user/dsh-work`），执行前替换为实际路径；站点 scratch/work 属 `write_root` 之外，写入前先确认。内部子目录划分仅为约定。

**本机实测（2026-12-02，换机需重验）**：OpenSSH_for_Windows 9.5p2；**不支持 ControlMaster**（报 `getsockname failed: Not a socket`）——不要用 `-o ControlMaster`，每次 `ssh` 都是新连接；无 rsync，`scp` 可用；`ssh-agent` 默认 `Disabled`（启用需管理员，见 §7）；支持 `SSH_ASKPASS`/`SSH_ASKPASS_REQUIRE=force`（§3）。

## 2. Track A：密钥主机（非交互执行）

```powershell
python $ssh run gpu01 --log .tmp\job\ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python $ssh run myserver --timeout 60 -- bash -lc 'cd <write_root>/proj && make -j8'
python $ssh run myserver --dry-run -- bash -lc 'ls -l ~'      # 打印将执行的 ssh 命令行（POSIX 引号，仅供核对）
```

规则：

- 远端命令放在 `--` 之后作为 **argv** 传入；本地 PowerShell 不要手写嵌套引号——脚本用 `shlex.join` 生成远端命令，`$HOME`、空格、单引号、通配符都会安全转义。需要登录环境（`module load`、conda）用 `-- bash -lc '...'`，否则 `-- cmd args`。
- host 不能以 `-` 开头（脚本会拒绝，防 `-oProxyCommand` 类注入）；`--timeout` 必须为正数。
- 一次连接内跑完一组相关命令（如 `bash -lc 'cd x && cmd1 && cmd2'`）。
- 默认不申请 TTY；确需 TTY 的命令加 `--tty`（不要用它做密码认证）。
- 退出码：远端命令原样返回；`124` = 本地超时（**远端进程可能仍在运行**，改用 tmux/nohup）；`255` = ssh 自身失败（连接/认证/主机密钥），脚本会打印中文提示。
- `--log` 写完整 stdout/stderr；`--tail N`（默认 120）控行数；`--full` 全量。
- 本地喂数据：`--stdin-file <本地文件>`（如 `cat > <write_root>/tmp/x.csv`）；`--stdin` 继承 stdin，可能阻塞，非必要不用。
- 并发：同一主机避免无目的的重复并发；确需并行（一边 `tail` 日志、一边跑命令）可多开连接，保持每条连接目的单一。

## 3. Track B：密码 + 二次验证主机（GUI 认证，DSH 保持控制）

触发：`check` 返回 `needs_interactive`（stderr 含 `password`/`keyboard-interactive`）。**目标：认证在独立置顶窗口完成，终端仍归 agent 控制。** 默认一次连接、一个终端；多开代价见 §0 第 1 条。

### 3.1 首次准备：编译 GUI 口令助手（Windows，一次）

```powershell
python "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\askpass_setup.py"
# 输出 %LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe（本机已编译；换机重跑）
```

原理：OpenSSH 9.5p2 支持 `SSH_ASKPASS` / `SSH_ASKPASS_REQUIRE`（实测），设 `force` 后 ssh 改用助手弹窗读密码，按键只进弹窗、不进 DSH 终端，控制权不转移（认证后仍能 `terminal_send`）。助手不含凭证、不写日志；窗口标题「SSH 认证」，密码遮码、验证码不遮码，输错或取消时 ssh 会重新请求或判定失败。**只用本仓库源码编译的 `askpass.exe`**：来源不明或他人拷贝的助手可被替换截获口令；不存在、源码更新或来源可疑时，先重跑本脚本重编译（会覆盖）。

### 3.2 推荐流程（GUI 认证，agent 保持控制）

1. 先 `check <别名>` 一次：接受并记录主机密钥，避免首次连接时在终端里回答 host key 问题。
2. `terminal_list` / `user_terminal_list` 查该主机会话；有则**复用**，没有才 `terminal_open(type="shell", name="<host>")`（同一主机默认只留一个；并行先告知）。
3. 在该终端里执行（PowerShell）：

   ```powershell
   $env:SSH_ASKPASS = "$env:LOCALAPPDATA\dsh\ssh-askpass\askpass.exe"
   $env:SSH_ASKPASS_REQUIRE = "force"
   ssh <别名>
   ```

4. 桌面弹出置顶「SSH 认证」窗口，依次要求密码与动态验证码（TOTP）；请用户在弹窗输入（不要发到聊天、不要代输）。内容不落盘、不进日志。
5. 登录后提示符出现在终端；`terminal_send` 发 `echo __agent_probe__` 确认控制权仍在 agent。若返回 `The user has taken over this terminal; ...`，说明用户曾在该终端输入，转 §3.3。
6. 超算/共享登录节点：只做文件操作与看队列，计算任务按 §4 提交作业。
7. 收尾：确认没有前台作业；关闭终端只断开连接，远端 tmux/作业不受影响。

### 3.3 回退：手动在终端输入（用户接管 → 人机接力）

若 askpass 不可用（非 Windows、缺 csc、ssh 版本不支持），或用户已在终端输入导致控制权转移：

- agent 每次给出**一个可直接粘贴的块**，用户粘贴回车，看到结束标记后回复「完成」。
- agent 用 `terminal_read <sessionId>`（或 `user_terminal_read`）读取输出，再决定下一步。
- 批量命令用 heredoc 一次粘贴：

  ```bash
  bash <<'REMOTE_EOF'
  set -e
  cd <write_root>
  ls -l
  df -h .
  REMOTE_EOF
  ```

断线恢复：不新开终端；在同一终端重新 `ssh` 或 `tmux attach -t work`。若必须重新认证，告诉用户只需再登录这一次，之后继续用同一终端。

禁止：凭证进命令或文件；用 `sshpass`/`expect`/UI 自动化；为省事反复开终端（多开代价见 §0 第 1 条）。进阶（需用户同意，默认不做）：装 WSL 后用其 ssh + ControlMaster 可一次认证、多条复用；属系统级改动，须先征得同意。

## 4. 长任务与后台

- 远端长任务永远放进 `tmux`（或 `nohup ... > log 2>&1 &`），不依赖 SSH 连接存活。
- Track B 终端里的长命令不要前台死等：`terminal_send(..., run_in_background: true)` 后用 `job_output` 轮询；或远端 `nohup`/`tmux` 后立刻返回，再短命令查日志。
- **超算/共享登录节点**（如 USTC 瀚海、NSCC）：禁止在登录节点跑计算，必须 `sbatch` 提交；按集群要求指定分区/qos/`--mem`；登录节点只做文件操作、看队列（`sinfo`、`squeue -u $USER`）。
- Track A 启动长任务（**避免嵌套引号**，推荐 nohup 或先落远端脚本）：`run HOST -- bash -lc 'nohup python <write_root>/proj/run.py > <write_root>/logs/run.log 2>&1 & echo $!'`；需 attach 时先写远端脚本 `<write_root>/proj/run.sh`，再 `run HOST -- bash -lc 'tmux new -d -s job <write_root>/proj/run.sh'`。
- 轮询：`run HOST -- bash -lc 'tail -n 20 <write_root>/logs/run.log; ls -l <write_root>/proj/out'`，一次连接查多项。
- 结束/清理：确认退出码与产物再删临时文件；`tmux kill-session -t job` 属于写操作，按 §0 第 3 条确认。

## 5. 文件传输

本机只有 `scp`（无 rsync）。传输前确认远端目录存在、权限与空间充足；**远端一端位于 `<write_root>` 之下**：

```powershell
python $ssh run myserver -- bash -lc 'df -h <write_root>; ls -ld <write_root>/tmp'
scp -o BatchMode=yes .\local.csv myserver:<write_root>/tmp/
# 下载
scp -o BatchMode=yes myserver:<write_root>/out/result.csv .\result.csv
```

- 覆盖或删除远端文件前先确认；大文件传完用 `Get-FileHash` 与远端 `sha256sum` 对比。
- 小文件不新开连接：`run HOST --stdin-file .\data.csv -- bash -lc 'cat > <write_root>/tmp/data.csv'`。
- 方向不要写反：`scp 本地 宿主:远端路径`；`-r` 递归。
- 密码/二次验证主机**默认不用** scp（会再触发一次密码 + 验证码）。小文件在 Track B 会话内用 `base64 -d > file <<'EOF' ... EOF` 粘贴块；大文件先问用户方案（确需 scp 时在已认证终端再认证一次）。

## 6. 端口转发

- Track A 主机：`ssh -N -L 8888:localhost:8888 myserver`，用 `pwsh` 后台任务运行并记 job id；加 `-o ExitOnForwardFailure=yes`；用完 `job_kill`。本机无 ControlMaster，每条隧道独立，不要用 `ssh -O`。
- Track B 主机不要为隧道再建连接。
- 不要 `-R` 把内网/本机服务暴露到公网；确需反向隧道先向用户说明风险。

## 7. 故障排查

| 现象 | 处理 |
|---|---|
| 255 + `no such identity: ...` | 私钥路径不存在；报告用户，不要自动改 `~/.ssh/config` |
| 255 + `Permission denied (publickey,...)` | 密钥不可用；看是否列出 `password`/`keyboard-interactive` → Track B |
| 255 + `Permission denied`，但私钥带口令 | BatchMode 无法输口令：启用 `ssh-agent`（Windows 服务默认 `Disabled`，需管理员：`Set-Service ssh-agent -StartupType Manual`、`Start-Service ssh-agent`，再 `ssh-add` 私钥），或走 Track B 交互终端；不要把口令写进文件 |
| `Host key verification failed` | **停止**并报告：可能重装系统或中间人；绝不 `StrictHostKeyChecking=no` |
| `Connection timed out` / `refused` / `Could not resolve` | 网络、VPN、端口、DNS、fail2ban；先让用户确认网络/VPN，不要盲目重试 |
| 终端没有出现 password 提示，桌面弹出置顶「SSH 认证」窗口 | §3.2 的预期行为（GUI askpass），在弹窗输入即可；不要另开连接 |
| 弹窗里输错密码/验证码 | ssh 会重新弹窗或判定失败；接近 sshd/堡垒机限制前停手并问用户 |
| 命令挂住无输出 | 远端在等 stdin/密码/TTY；`--tty`、`sudo -n`、加 `--timeout`，或改用 tmux 启动 |
| 中文乱码 | 远端 `LANG=C.UTF-8`；PowerShell 侧输出用 UTF-8（脚本已处理） |
| 连接很慢 | 首次连接或网络慢；`elapsed_s` 可参考，不要仅凭它判断故障 |

## 8. 自检清单

- [ ] 目标主机认证方式已确定（`LOCAL_HOSTS.md` 或 `check`），Track 选择正确
- [ ] 密码/二次验证主机：认证走 GUI askpass（或转人机接力）；认证后用 `echo __agent_probe__` 确认控制权；终端数尽量少，多开有理由且已告知用户
- [ ] 远端写入都在 `write_root`（= `~/dsh-work`）之下（或在用户明确要求的指定路径）
- [ ] 首次写入前核对目录属主/权限（必要时 `umask 077`/`chmod`），并确认 `df`/配额充足
- [ ] 写操作、sudo、删文件、提交作业都先向用户确认并展示命令
- [ ] 远端长任务在 tmux/nohup 中，输出写文件，轮询读取
- [ ] 完整输出已落盘（`--log`），上下文只保留 tail
- [ ] 失败/超时/主机密钥异常已如实报告，未强行重试

## 9. 脚本自测

在本技能目录运行（纯本地、不建立连接）：

```powershell
python -m unittest discover -s scripts -p "test_*.py"
```
