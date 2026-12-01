---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、非交互安全执行与输出治理、终端与连接尽量复用、tmux 长任务保活与断线恢复、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "1.4"
  updated: "2026-12-02"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作（协议 + 确定性执行器）

先把「怎么做」定死，再动手：**认证方式分类 → 选 Track → 单连接执行 → 输出落盘 → 报告**。
执行器只用标准库：`scripts/ssh_run.py`（本机 OpenSSH 客户端即可）；单元测试 `scripts/test_ssh_run.py`。

## 0. 硬约束（不可商量）

1. **连接与终端尽量复用**：同一主机优先复用已有会话/连接，不要为图省事重复开终端。
   Track A 每次 `run` 都是新连接（本机无 ControlMaster，见 §1），复用方式是**把相关命令合并进一次 `run`**；
   需要持久 shell 时在终端里常驻 ssh（配合远端 tmux）。
   任务确实需要（并行盯日志、同时交互多个作业、隧道与 shell 并存等）时可以多开，说明理由即可。
   **密码/二次验证主机每多开一次连接就多一次密码 + 验证码**：默认只开一个，确需多开先告知用户。
2. **认证归用户**：绝不代输密码/验证码，不把凭证写进命令、环境变量、脚本、聊天或日志；
   不用 `sshpass`/`expect`/自动化填表。密码主机只能走人工认证：§3 的 GUI askpass（推荐），
   或回退时由用户在本终端手输。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）可直接做；
   `sudo`、`rm -rf`、覆盖文件、`kill`、重启/停服务、`pip install`、`sbatch`/提交作业、
   改 `~/.bashrc` 或系统配置 → 先把**具体命令与影响**给用户看，得到确认再执行。
4. **写入边界（默认只读）**：任何创建/修改/删除/覆盖，只允许写在该主机 `LOCAL_HOSTS.md` 里
   **已确认的 `write_root`** 之下。**`write_root` 内任意路径都可以写**；`tmp/`、`logs/`、`out/`、
   `<task-slug>/` 只是推荐约定（临时文件/日志/产物/单任务目录），不是强制子目录。
   未确认 `write_root` 的主机只能读。不得写 home 根、`/tmp`、`/etc`、系统目录或他人目录；
   要写 `write_root` 之外，必须由用户明确要求，并先展示具体路径与影响。
5. **不擅自改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 只在用户明确要求时修改。
   唯一例外是 §1/§3.2 的 `check`：用 `StrictHostKeyChecking=accept-new` 记录**首次见到的**主机密钥，
   不覆盖已有条目、不关闭校验；已有条目不一致仍按 §7 停止。
6. **输出治理**：远端输出写日志再 `tail`，不把整段日志灌进上下文；大输出在远端用 `grep`/`tail` 收窄。
7. **失败先停**：连接/认证/主机密钥异常时停止重试，按 §7 向用户报告，不要反复试错。

先读同目录的 `LOCAL_HOSTS.md`（本机清单，已被 `.gitignore` 忽略、不入库）：里面有各别名已实测的
认证方式与 `write_root`。文件不存在时，复制同目录的 `LOCAL_HOSTS.example.md` 为 `LOCAL_HOSTS.md`
再补全；未覆盖目标主机时先跑探测再决定 Track；`write_root` 未确认前按只读处理。

## 0.5 快速判断

- 只读查看/调试：`check` 确认认证方式 → Track A 用 `run`；写文件前先看该主机 `write_root`。
- 写操作、sudo、删文件、提交作业：先给用户看命令与影响，得到确认再执行。
- 密码/二次验证：Track B 用 GUI askpass（§3），认证后先 `echo __agent_probe__` 确认控制权。
- 长任务：远端 `tmux`/`nohup`，超算用 `sbatch`；不要占用前台连接等它跑完。

## 1. 侦察：别名、认证方式（只读）

```powershell
$ssh = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\ssh_run.py"
python $ssh hosts                       # 列出 ~/.ssh/config 的 Host 别名
python $ssh check myserver              # 探测认证方式（不会写任何东西）
python $ssh check gpu01 --connect-timeout 10
```

`check` 输出 JSON + 结论，`status` 取值：

| status | 含义 | 下一步 |
|---|---|---|
| `key_ok` | 密钥认证可用 | Track A |
| `needs_interactive` | 需要密码/二次验证 | Track B |
| `publickey_rejected` | 只拒绝密钥，未开放密码 | 确认公钥是否已加入远端 `authorized_keys` |
| `missing_identity` | 配置里的私钥文件不存在 | 让用户修复 `IdentityFile` 路径或补回密钥 |
| `hostkey` | 主机密钥与 `known_hosts` 不一致 | **停止**，报告用户（重装或中间人） |
| `dns` / `network` / `timeout` | 网络/解析问题 | 检查 VPN、DNS、端口、fail2ban |

`check` 的退出码：`key_ok` 返回 0；其它状态返回 1——**这是探测结果，不是脚本异常**，按 `status` 处理即可。

需要看别名解析后的配置（不连接）时：`ssh -G myserver`（看 HostName/User/Port/IdentityFile）。
`hosts` 只读 `~/.ssh/config` 本体，不跟进 `Include`。
多跳/跳板机：在 `~/.ssh/config` 里写 `ProxyJump`（或 `ProxyCommand`），`ssh`/`ssh_run.py`/`scp` 会自动走，
不要手动逐跳登录或逐跳传文件；主机密钥按最终目标主机校验。

下文示例里的 `/data/work` 是占位符，执行前替换成 `LOCAL_HOSTS.md` 中该主机**已确认的 `write_root`**。
约定：`write_root` = 该主机 home 下的 `dsh-work/`（如 home 为 `/data/user` → `/data/user/dsh-work`）；
示例里的 `<write_root>` 也按此替换。它是**写入根目录**，内部子目录划分只是推荐约定。

**本机实测环境（2026-12-02，换机器需重新验证）**：OpenSSH_for_Windows 9.5p2；**不支持 ControlMaster 连接复用**
（报 `getsockname failed: Not a socket`）——不要尝试 `-o ControlMaster`，每次 `ssh` 都是新连接；
无 rsync，`scp` 可用；`ssh-agent` 服务存在但默认 `Disabled`（启用需管理员，见 §7）；
支持 `SSH_ASKPASS`/`SSH_ASKPASS_REQUIRE=force`（§3）。

## 2. Track A：密钥主机（非交互执行）

```powershell
python $ssh run gpu01 --log .tmp\job\ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python $ssh run myserver --timeout 60 -- bash -lc 'cd /data/work/proj && make -j8'
python $ssh run myserver --dry-run -- bash -lc 'ls -l ~'      # 打印将执行的 ssh 命令行（POSIX 引号，仅供核对）
```

规则：

- 远端命令一律放在 `--` 之后，作为 **argv** 传入。本地 PowerShell 不要手写嵌套引号：
  脚本用 `shlex.join` 生成远端命令，`$HOME`、空格、单引号、通配符都会安全转义。
  需要登录环境（`module load`、conda）时用 `-- bash -lc '...'`，否则直接 `-- cmd args`。
- 一次连接跑完一组相关命令（`bash -lc 'cd x && cmd1 && cmd2'`），不要为每一步开新连接。
- 默认不申请 TTY；确需 TTY 的命令加 `--tty`（不要用它做密码认证）。
- 退出码：远端命令的退出码原样返回；`124` = 本地超时（**远端进程可能仍在运行**，改用 tmux/nohup）；
  `255` = ssh 自身失败（连接/认证/主机密钥），脚本会打印中文提示。
- `--log` 写完整 stdout/stderr；`--tail N`（默认 120）控制打印行数；`--full` 打印全部。
- 需要从本地喂数据：`--stdin-file <本地文件>`（如 `cat > <write_root>/tmp/x.csv`）；
  `--stdin` 继承本地 stdin，可能阻塞，非必要不用。
- 并发：同一主机避免无目的的重复并发调用；确需并行（一边 `tail` 日志、一边跑命令）可以多开连接，
  保持每条连接目的单一。

## 3. Track B：密码 + 二次验证主机（GUI 认证，DSH 保持控制）

触发：`check` 返回 `needs_interactive`（stderr 含 `password`/`keyboard-interactive`）。
**目标：认证在独立置顶窗口完成，认证后侧栏终端仍归 agent 控制。**
默认一次连接、一个终端；2FA 主机每多开一次就多一次密码+验证码，确需多开先告知用户。

### 3.1 首次准备：编译 GUI 口令助手（Windows，一次）

```powershell
python "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts\askpass_setup.py"
# 输出 %LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe（本机 2026-12-02 已编译，路径固定）
```

原理：本机 OpenSSH 9.5p2 支持 `SSH_ASKPASS` / `SSH_ASKPASS_REQUIRE`（实测）。设为 `force`
后 ssh 不再从终端读密码，而是调用该助手弹窗；用户按键只进弹窗、不进 DSH 终端，
因此终端控制权不会转移（实测：认证后仍能 `terminal_send`）。助手不含凭证、不写日志。
窗口标题为「SSH 认证」：密码提示会遮码，验证码提示不遮码；输错/取消会由 ssh 重新请求或判定认证失败。
**只使用本仓库源码编译出的 `askpass.exe`**：不要用来源不明或他人拷贝的助手（同用户权限下可被替换截获口令）；
若 `askpass.exe` 不存在，先重跑本脚本编译。

### 3.2 推荐流程（GUI 认证，agent 保持控制）

1. 先 `check <别名>` 一次：接受并记录主机密钥，避免首次连接时在终端里回答 host key 问题。
2. `terminal_list` / `user_terminal_list` 查是否已有该主机的会话；有则**复用**，没有才
   `terminal_open(type="shell", name="<host>")`（同一主机默认只留一个；确需并行先告知用户）。
3. 在该终端里执行（PowerShell）：

   ```powershell
   $env:SSH_ASKPASS = "$env:LOCALAPPDATA\dsh\ssh-askpass\askpass.exe"
   $env:SSH_ASKPASS_REQUIRE = "force"
   ssh <别名>
   ```

4. 桌面会弹出置顶「SSH 认证」窗口，先后要求密码与 Authenticator 验证码；请用户在弹窗里输入
   （不要发到聊天、不要代输）。窗口内容不落盘、不进日志。
5. 登录后提示符出现在终端里；`terminal_send` 发 `echo __agent_probe__` 确认控制权仍在 agent。
   若返回 `The user has taken over this terminal; ...`，说明用户曾在该终端里敲键（或走了手工输入），
   转 §3.3 回退流程。
6. 若是超算/共享登录节点：登录节点只做文件操作与查看队列，计算任务按 §4 用作业系统提交。
7. 收尾：确认没有仍在前台跑的作业；关闭终端只断开连接，远端 tmux/作业不受影响。

### 3.3 回退：手动在终端输入（用户接管 → 人机接力）

若 askpass 不可用（非 Windows、缺 csc、ssh 版本不支持），或用户已在终端里输入导致控制权转移：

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

断线与恢复：连接断了不要新开终端；在同一终端重新 `ssh` 或 `tmux attach -t work`。
若必须重新认证，告诉用户只需再登录这一次，且之后继续用同一终端。

禁止：把密码/验证码写进任何命令或文件；用 `sshpass`/`expect`/UI 自动化；为图方便反复开终端
（确需多开时先说明会多一次认证）。
进阶（需用户明确同意，默认不做）：安装 WSL 后用 WSL 的 ssh + ControlMaster 可做到「一次认证、多条自动复用」，
这属于系统级改动，必须先征得用户同意。

## 4. 长任务与后台

- 远端长任务永远放进 `tmux`（或 `nohup ... > log 2>&1 &`），不要依赖 SSH 连接存活。
- Track B 终端里的长命令不要在前台死等：`terminal_send(..., run_in_background: true)` 后用
  `job_output` 轮询；或远端 `nohup`/`tmux` 后立刻返回，再用短命令查日志。
- **超算/共享登录节点**（如 USTC 瀚海、NSCC 等）：禁止在登录节点跑计算，必须用 `sbatch` 提交作业；
  提交时按集群要求指定分区/qos/`--mem`；登录节点只做文件操作、看队列（`sinfo`、`squeue -u $USER`）。
- Track A 启动长任务（**避免嵌套引号**，推荐 nohup 或先落远端脚本）：
  `run HOST -- bash -lc 'nohup python <write_root>/proj/run.py > <write_root>/logs/run.log 2>&1 & echo $!'`
  需要可 attach 时：先把启动逻辑写成远端脚本 `<write_root>/proj/run.sh`，再
  `run HOST -- bash -lc 'tmux new -d -s job <write_root>/proj/run.sh'`。
- 轮询：`run HOST -- bash -lc 'tail -n 20 <write_root>/logs/run.log; ls -l <write_root>/proj/out'`，一次连接查多项。
- 结束/清理：确认退出码与产物再删临时文件；`tmux kill-session -t job` 属于写操作，按 §0.3 确认。

## 5. 文件传输

本机只有 `scp`（无 rsync）。**传之前先确认远端目录存在、有权限、空间足够**；
**上传/下载的远端一端必须位于该主机的 `write_root` 之下**：

```powershell
python $ssh run myserver -- bash -lc 'df -h /data/work; ls -ld /data/work/tmp'
scp -o BatchMode=yes .\local.csv myserver:/data/work/tmp/
# 下载
scp -o BatchMode=yes myserver:/data/work/out/result.csv .\result.csv
```

- 覆盖已有文件、删除远端文件前先确认；大文件传完用 `Get-FileHash` 与远端 `sha256sum` 对比。
- 小文件不新开连接：`run HOST --stdin-file .\data.csv -- bash -lc 'cat > <write_root>/tmp/data.csv'`。
- 方向别写反：`scp 本地 宿主:远端路径`；`-r` 递归。
- 密码/二次验证主机**默认不用** scp/新连接：会再触发一次密码 + 验证码。小文件用 Track B 会话内的
  `base64 -d > file <<'EOF' ... EOF` 粘贴块；大文件先问用户方案（确需 scp 时在已认证终端里
  再认证一次，先征得用户同意）。

## 6. 端口转发

- Track A 主机：`ssh -N -L 8888:localhost:8888 myserver`，用 `pwsh` 后台任务跑，记录 job id；
  加 `-o ExitOnForwardFailure=yes`；用完 `job_kill` 结束后台任务（本机无 mux，不要用 `ssh -O`）。
- 本机无 ControlMaster：每条隧道都是独立连接；Track B 主机不要为此再建连接。
- 不要 `-R` 把内网/本机服务暴露到公网；确需反向隧道先向用户说明风险。

## 7. 故障排查

| 现象 | 处理 |
|---|---|
| 255 + `no such identity: ...` | 配置的私钥路径不存在；报告用户，不要自动改 `~/.ssh/config` |
| 255 + `Permission denied (publickey,...)` | 密钥不可用；看是否列了 `password`/`keyboard-interactive` → Track B |
| 255 + `Permission denied`，但私钥带口令 | BatchMode 无法输入口令：启用 `ssh-agent`（Windows OpenSSH Authentication Agent 服务默认 `Disabled`，需管理员：`Set-Service ssh-agent -StartupType Manual`、`Start-Service ssh-agent`，再 `ssh-add` 私钥），或改走 Track B 交互终端；不要把口令写进文件 |
| `Host key verification failed` | **停止**并报告：可能重装系统或中间人；绝不 `StrictHostKeyChecking=no` |
| `Connection timed out` / `refused` / `Could not resolve` | 网络、VPN、端口、DNS、fail2ban；先让用户确认网络/VPN 状态，不要盲目重试 |
| 终端没有出现 password 提示，桌面弹出置顶「SSH 认证」窗口 | 这是 §3.2 的预期行为（GUI askpass），在弹窗输入即可；不要因此另开连接 |
| 弹窗里输错密码/验证码 | ssh 会重新弹窗或判定失败；连续失败累计到 sshd/堡垒机限制前停手，向用户确认 |
| 命令挂住无输出 | 远端在等 stdin/密码/TTY；`--tty`、`sudo -n`、加 `--timeout`，或改用 tmux 启动 |
| 中文乱码 | 远端 `LANG=C.UTF-8`；PowerShell 侧输出用 UTF-8（脚本已处理） |
| 连接很慢 | 首次连接慢/网络差；`check` 的 `elapsed_s` 可作参考，别据此判断故障 |

## 8. 自检清单

- [ ] 目标主机认证方式已确定（`LOCAL_HOSTS.md` 或 `check`），Track 选择正确
- [ ] 密码/2FA 主机：认证走 GUI askpass（或已转人机接力）；认证后用 `echo __agent_probe__` 确认驱动权；
      终端数已尽量少，多开有明确理由且已告知用户
- [ ] 所有远端写入都在该主机已确认的 `write_root` 之下；没有确认时未做任何写入
- [ ] 写操作、sudo、删文件、提交作业都先向用户确认并展示命令
- [ ] 远端长任务在 tmux/nohup 中，输出写文件，轮询读取
- [ ] 完整输出已落盘（`--log`），上下文只保留 tail
- [ ] 失败/超时/主机密钥异常已如实报告，未强行重试

## 9. 脚本自测

在本技能目录运行（纯本地、不建立连接）：

```powershell
python -m unittest discover -s scripts -p "test_*.py"
```
