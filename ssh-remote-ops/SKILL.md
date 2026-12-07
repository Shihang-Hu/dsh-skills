---
name: ssh-remote-ops
description: 通过 SSH 操作远程 Linux 服务器：认证方式判定（密钥/密码+二次验证）、侧边栏常驻会话（命令都走会话、被占用可重开、断线自动重连）、非交互安全执行与输出治理、tmux/screen 长任务保活、文件传输、端口转发、故障排查。当任务需要在远程服务器上运行命令、部署、传文件、开隧道或排查 SSH 连接问题时使用。
metadata:
  version: "2.5"
  updated: "2026-12-08"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# SSH 远程服务器操作（常驻会话优先）

流程：认证分类（`LOCAL_HOSTS.md` 已知则跳过）→ 开 / 复用该主机常驻会话（被占用就另开，§2.4）→ **远端命令都在会话里执行**（走不通才用 §4）→ 输出落盘 → 报告。

脚本只用 Python 标准库，Windows / macOS / Linux 同一套（各平台的实测范围见 §1「平台差异」）：`scripts/ssh_run.py`（`hosts` / `check` / `run`；`run` 是备用通道，§4）、`scripts/keepalive_ssh.py`（常驻会话，§2）、`scripts/askpass_setup.py`（安装 Track B 口令助手：Windows 编译 `askpass.exe`，macOS / Linux 安装 `scripts/askpass_gui.sh`，§3）；自测见 §9。

**命令约定**：脚本目录记作 `S`，每个新 shell 里先设一次——agent 的每次工具调用、每个侧边栏终端都是新进程，同一调用里先设再用：

```powershell
$S = "$env:USERPROFILE\.dsh\skills\ssh-remote-ops\scripts"   # Windows（侧边栏是 PowerShell）
```

```sh
S="$HOME/.dsh/skills/ssh-remote-ops/scripts"                   # macOS / Linux
```

下文本机命令在两种 shell 里写法相同；macOS / Linux 上 `python` 通常叫 `python3`。在会话里执行的远程命令一律是 Linux shell 语法，与本机平台无关。PowerShell 里不要把这些脚本的输出再接 `Select-Object`：5.1 按 ANSI 码页解码，中文会变乱码，`-First` 还会提前掐断脚本（实测退出码 -1）；要截断用脚本自带的 `--tail`。

## 0. 硬约束

1. **终端始终最高优先级，且尽量只用一个**：远端命令都走侧边栏常驻会话（§2）——有可用会话就复用（一次性的单条命令也走它），被用户接管就另开一个（§2.4），不因此改走新连接。`ssh_run.py run`、`scp`、隧道都是新建连接，只在终端确实走不通或明确需要独立连接时用（§4）；故障窗口内不新建连接、不重试（§2.3）。人机接力（§2.4）是最后手段。
2. **认证归用户**：绝不代输密码 / 验证码，凭证不进命令、环境变量、脚本、聊天、日志；不用 `sshpass` / `expect` / UI 自动化。密码主机用 `--askpass` 弹窗（§3），走不通才人机接力（§2.4）；sudo 需要密码时同样由用户在终端输入，或先用 `sudo -n` 确认免密。
3. **动作分级**：只读探测（`hostname`、`ls`、`df`、`nvidia-smi`、`tail`）直接做；`sudo`、`rm`、覆盖文件、`kill`、重启 / 停服务、`pip install`、`sbatch` / 提交作业、改 `~/.bashrc` 或系统配置 → 先展示具体命令与影响，确认后执行。
4. **写入边界**：服务器默认只读；写入限 `write_root`（该主机 `~/dsh-work`，见 `LOCAL_HOSTS.md`），内部路径任意。首次建目录 `umask 077 && mkdir -p`，写前核对属主 / 权限与 `df -h`（超算查 `quota` / `mmlsquota`）；大文件或 I/O 密集任务用站点 scratch/work（属 `write_root` 之外，先确认）。不写 home 根、系统 `/tmp`、`/etc`、系统目录、他人目录；产物回传后按清单只删本任务文件。
5. **不擅自改 ssh 配置**：`~/.ssh/config`、`known_hosts`、远端 `authorized_keys` 仅在用户明确要求时改。唯一例外：`check` / 会话 / `run` 首连用 `StrictHostKeyChecking=accept-new` 记录**首次见到**的主机密钥（不覆盖、不关校验；不一致按 §8 停手）。
6. **输出与失败**：大输出先落远端日志再 `tail` / `grep`，不灌上下文；会话内命令用结束标记判完成（§2.2）。连接 / 认证 / 主机密钥异常立即停手，按 §8 报告；同一操作失败两次即停。

先读同目录 `LOCAL_HOSTS.md`（已被 `.gitignore` 忽略、不入库）：各别名认证方式、`write_root`、已知故障，以及本机环境（客户端版本、侧边栏 shell、口令助手）；不存在时复制 `LOCAL_HOSTS.example.md` 补全，新主机先 `check`（§1）。

## 1. 认证与主机（只读）

- **已知主机**（`LOCAL_HOSTS.md` 有记录）→ 不必 `check`，直接按该行方式开 / 复用常驻会话（§2）。`check` 只用于未知主机、认证异常、连通性诊断。

```sh
python "$S/ssh_run.py" hosts                    # ~/.ssh/config 的 Host 别名（不跟进 Include）
python "$S/ssh_run.py" check <别名> --connect-timeout 10
```

`check` 输出一行 JSON（`host` / `status` / `exit` / `elapsed_s` / `hostname` / `user` / `stderr_tail`，stderr 只留末 3 行）与结论；退出码：`key_ok` = 0，其它状态 = 1（探测结果，不是脚本异常），本地错误（ssh 未找到 / 参数非法）= 2。`--connect-timeout` 默认 6，本地总超时 = 该值 + 20 s。

| status | 含义 / 下一步 |
|---|---|
| `key_ok` | 密钥可用（Track A）→ 开 / 复用常驻会话（§2） |
| `needs_interactive` | 需密码 / 二次验证（Track B）→ §3 |
| `publickey_rejected` | 密钥被拒且无密码 / 键盘交互：确认公钥在远端 `authorized_keys`；带口令私钥 + 未启 `ssh-agent` 也会落这里（§8） |
| `missing_identity` | 配置的私钥文件不存在：让用户修复 `IdentityFile` |
| `hostkey` | 主机密钥与 `known_hosts` 不一致：**停止**报告（重装或中间人） |
| `dns` / `network` | 解析 / 网络层失败：查 VPN、DNS、端口、fail2ban |
| `timeout` | 本地超时；**stderr 为空**更像 sshd 会话建立阻塞（§2.3），不是网络 |
| `unknown` / `unknown_probe` | 无法归类 / 探测输出异常：`ssh -vv` 或 `ssh_run.py run` 人工确认 |

看解析后的配置用 `ssh -G <别名>`（不连接）；多跳 / 跳板机在 config 配 `ProxyJump` / `ProxyCommand`，`ssh`、会话、`scp` 自动走，不要逐跳登录。下文的 `<write_root>` 是该主机 `~/dsh-work`，执行时替换。

**平台差异**（Windows 列为本机实测，换机后把结果记进 `LOCAL_HOSTS.md`；macOS / Linux 列按 OpenSSH 与桌面环境的通行行为写，未实测）：

| 项目 | Windows | macOS / Linux |
|---|---|---|
| 客户端 | 系统自带 OpenSSH（本机 `OpenSSH_for_Windows_9.5p2`） | 系统自带 OpenSSH |
| 连接复用 | 不支持 ControlMaster（`-o ControlMaster=yes` 报 `getsockname failed: Not a socket`） | OpenSSH 支持多路复用，但本技能的脚本不配置它 |
| `rsync` | 默认没有，用 `scp` / `sftp` | 多数发行版自带；本文不依赖 |
| `ssh-agent` | 服务默认 `Disabled` / `Stopped`（启用需管理员，§8） | 登录时通常已由桌面启动 |
| 侧边栏 shell | Windows PowerShell（本机 5.1，原因见 §2.1） | 用户默认 shell（`$SHELL`） |
| Track B 口令助手 | `askpass.exe`（WinForms 置顶窗） | `askpass.sh`：macOS 用 `osascript`，Linux 用 `zenity` / `kdialog` / `yad`；或系统自带 askpass |
| 校验下载文件 | `Get-FileHash .\x` | `shasum -a 256 ./x`（macOS）/ `sha256sum ./x`（Linux） |

两侧相同：脚本的每次 `ssh` / `scp` 都是**新连接**，**会话复用只靠侧边栏常驻会话**；都支持 `SSH_ASKPASS` + `SSH_ASKPASS_REQUIRE=force`（OpenSSH ≥ 8.4，§3）；本地相对路径写 `./x` 在两种 shell 里都可用。

## 2. 常驻会话（远端命令的主通道）

### 2.1 开 / 复用

1. `terminal_list` / `user_terminal_list` 查该主机终端：有 → 复用（`terminal_read` / `terminal_send`）；没有 → `terminal_open(type="shell", name="<别名>")`。同主机尽量只留一个 agent 终端（用户接管的那个不算）：要另开先告知，接管结束后关掉自己开的那个，回到一个。
2. 在该终端里启动常驻连接（脚本只依赖 Python 标准库，侧边栏是什么 shell 都直接 `python` 跑）：

   ```sh
   python "$S/keepalive_ssh.py" <别名>                        # Track A
   python "$S/keepalive_ssh.py" <别名> --wait-healthy         # 已知新连接间歇阻塞（§2.3）
   python "$S/keepalive_ssh.py" <别名> --askpass              # Track B（§3）
   ```

   `S` 只需在该终端里设一次；中断后在**同一终端**重跑最后一条即可（不要新开终端）。侧边栏的 shell 因平台而异，对脚本无影响，手敲命令时注意语法：Windows 是 Windows PowerShell（本机实测 5.1；装了商店版 PowerShell 7 也可能落到 5.1——DSH 的终端控制器用 `stat` 解析可执行文件，认不出商店版的别名，于是退回 `powershell`），macOS / Linux 是用户默认 shell（`$SHELL`，按 DSH 源码，未实测）。
3. 脚本行为：远端依次尝试 `tmux` → `screen` → 普通登录 shell（有 tmux/screen 时本地断线不丢远端工作）；断开自动重连，连续失败按指数退避（上限 120 s）；`--wait-healthy` 先用 `check` 等健康窗口（探测间隔同样退避，不在故障窗口内反复向 sshd 堆积挂起连接；状态行带 `check status=<状态>`：只有 `timeout` 可能是故障窗口，出现其它状态即认证 / 网络问题（§1 表），等不出结果，Ctrl+C 停掉后对症处理）；状态行 `[dsh HH:mm:ss] ...`。可选参数：`--session <名>`（远端 tmux/screen 会话名，默认 `dsh`）、`--retry-seconds N`（重连 / 探测起始间隔秒数，默认 10）、`--check-timeout N`（`--wait-healthy` 的 check 连接超时，默认 8）、`--max-auth-failures N`（仅 `--askpass`：连续认证失败 N 次即停止，默认 3，0 = 不限，§3）、`--askpass-helper <路径>`（仅 `--askpass`：指定口令助手程序；默认自动查找，顺序见 §3）。退出码：`0` 仅 `--dry-run`；`2` 本地错误（参数非法 / 冲突、未找到 ssh、找不到口令助手）；`130` 用户 Ctrl+C 停止；`255` 认证失败达上限。
4. 提示符出现后 `terminal_send` 发 `echo __agent_probe__` 确认控制权；返回 `The user has taken over this terminal; ...` → §2.4。约 30 s 仍无提示符 = 新连接被服务端挂住（`LOCAL_HOSTS.md` 记有此类故障的主机）：按 §2.3 中断后在同一终端重跑（加 `--wait-healthy`）。

### 2.2 执行命令（结束标记协议）

- 一次一条，用开始 / 结束标记包住；`terminal_read` 读到结束标记再发下一条。不并发、不前后台混用同一会话。
- 短命令：`echo __DSH_BEGIN__; hostname; whoami; echo __DSH_END__`
- 要退出码（管道取 `${PIPESTATUS[0]}`）：

  ```
  echo __DSH_BEGIN__; cd ~/dsh-work/<task> && make -j8 2>&1 | tail -n 40; echo __DSH_RC__=${PIPESTATUS[0]}; echo __DSH_END__
  ```

- 多行脚本：本地写好 → 按 §6 小文件方式落到 `<write_root>/tmp/` → 会话里 `bash <write_root>/tmp/x.sh`；或会话内 heredoc（**整段顶格粘贴**，`DSH_EOF` 行不能有缩进）：

  ```bash
  bash <<'DSH_EOF'
  set -e
  cd ~/dsh-work/<task>
  ...
  DSH_EOF
  ```

- 大输出 / 长等待：远端 `> <write_root>/logs/x.log 2>&1 &` 后短命令 `tail -n 40` 轮询；交互式长命令 `terminal_send(..., run_in_background: true)` + `job_output`。`terminal_read` 只取最近若干行，别整屏灌入。
- 交互式程序（vim、top 等）agent 不要操作：改用非交互等价（`sed`、`ps`、`top -b -n1`）。

### 2.3 掉线、故障窗口、重连

- 断开后脚本自动重连并打印 `[dsh ...] 连接结束 ... 后重连`；远端 tmux/screen 作业不受影响。在远端 `exit` 只结束本次会话，脚本仍在（10 s 后重连）。
- **故障窗口**（有此类故障的主机见 `LOCAL_HOSTS.md`）：新连接在 sshd 会话建立阶段阻塞，**已建立会话完全不受影响**。窗口内只操作既有会话；`run`、`scp`、新终端、新隧道都会挂——不重试、不换花样试。
- **中断（Ctrl+C）**：脚本在 Ctrl+C 后 10 s 内 ssh 退出才停止（退出码 130）。已连接时只想中断**远端**的前台命令、保留会话，做法因平台而异：
  - **macOS / Linux**：用 `terminal_send("\x03", submit=false)`——模拟按键，ssh 原样转发给远端，本地脚本不受影响。`terminal_signal(SIGINT)` 发的是真信号，会连同本地 ssh 一起结束（已连接时也一样），只在连接中 / 等健康窗口 / 倒计时时用它停掉脚本。（按 tty 规范与 OpenSSH 信号语义推断，未实测。）
  - **Windows**：`terminal_signal(SIGINT)` 与键入 `\x03` 等价。**连接中 / 等健康窗口 / 倒计时**时会连同本地脚本一起结束（2026-12-08 三种情况在侧边栏实测，本地提示符直接回来）；**已连接**（远端提示符可用）时 ssh 只把它转发给远端，本地脚本不受影响（10 s 内 ssh 仍在运行即视为已转发；此分支未在真实主机上复测）。
- 会话卡在连接 / 长时间无提示符：发 `SIGINT` → 确认本地提示符回来 → 在**同一终端**重跑（加 `--wait-healthy`）。若看到的不是本地提示符而是 `[dsh ...] 连接结束 ... 后重连`（循环还在），倒计时期间再发一次 `SIGINT`，提示符回来后再重跑；循环活着时不要输入命令。「认证后挂起」（见 `LOCAL_HOSTS.md` 记有此故障的主机）未能按需复现，Ctrl+C 后同样以「本地提示符回来」为准。脚本正在等窗口（`--wait-healthy`）时保持终端别动，恢复后自动接上。
- 停止常驻会话：关闭该终端即可；远端无 tmux/screen 时普通 shell 随连接断开，长任务按 §5。

### 2.4 用户接管终端

- `terminal_send` 返回 `The user has taken over this terminal; ...`，或用户已手敲输入后，被接管的终端归用户：agent 只能 `terminal_read` / `user_terminal_read`，不往里发命令、不抢回。
- **默认做法：同主机另开一个侧边栏终端**（`terminal_open(type="shell", name="<别名>-2")`），照常走 §2.1–2.2。远端会话名必须换（如 `--session dsh-agent`）：脚本用 `tmux new -A` / `screen -xRR`，同名会挂进被接管终端正在用的那个远端会话，两边输入互相穿插。有「新连接间歇卡死」故障的主机照常加 `--wait-healthy`；Track B 主机另开要再弹一次密码 + 验证码，先告诉用户「只需再登录这一次」。接管结束后关掉自己开的那个，回到一个。
- 另开走不通且不在故障窗口（无终端工具等）→ `ssh_run.py run`（§4）。
- **人机接力是最后手段**，只在终端与 `run` 都走不通时用（故障窗口内新连接挂住、Track B 用户不想再认证、用户主动要求）：每次给**一个可直接粘贴的块**，用户粘贴回车、看到结束标记后回复「完成」，agent 再读输出；批量命令用 §2.2 的 heredoc。需要重新认证时也只让用户在终端做这一次，别让用户在聊天里发密码 / 验证码。

## 3. 密码 + 二次验证（Track B：GUI 弹窗认证）

`check` = `needs_interactive` 时用。原理：`SSH_ASKPASS_REQUIRE=force` 让 ssh 改调本机 GUI 助手读口令（OpenSSH ≥ 8.4），按键不进 DSH 终端；认证后同样走 §2。每多开一次终端就多一次密码 + 验证码，默认只开一个。

1. 首次准备：安装口令助手（每台机器一次；换机或助手源码更新后重跑，会覆盖旧版）：

   ```sh
   python "$S/askpass_setup.py"
   ```

   | 本机 | 助手 | 默认落点 |
   |---|---|---|
   | Windows | `scripts/askpass_gui.cs`，用系统自带 .NET Framework `csc` 编译成 `askpass.exe`（WinForms 置顶窗，无需装 SDK） | `%LOCALAPPDATA%\dsh\ssh-askpass\askpass.exe` |
   | macOS | `scripts/askpass_gui.sh`：`osascript` 对话框（系统自带） | `$XDG_DATA_HOME/dsh/ssh-askpass/askpass.sh`（默认 `~/.local/share/` 下） |
   | Linux | 同一脚本：`zenity` → `kdialog` → `yad`，取第一个装了的 | 同上 |

   助手不含凭证、不写日志，密码遮码、验证码不遮码。**只用本仓库源码生成 / 编译的助手**（来路不明的可能截获口令）。Windows 实测可用；macOS / Linux 的助手未真机实测（单测只用伪造的 `osascript` / `zenity` 验证参数与失败路径）。
2. 按 §2.1 复用 / 打开终端，运行 `python "$S/keepalive_ssh.py" <别名> --askpass`：自动查找助手，设置 `SSH_ASKPASS` / `SSH_ASKPASS_REQUIRE=force`，状态行打印用的是哪个。查找顺序：`--askpass-helper <路径>` → 已有的环境变量 `SSH_ASKPASS` → 上一步安装的助手 → 系统自带的 askpass（macOS / Linux：`ssh-askpass`、`ksshaskpass`、`lxqt-openssh-askpass` 等）。前两项点名的程序不存在时直接退出 `2`，不悄悄换别的助手。
3. 桌面弹出口令窗口（Windows「SSH 认证」窗 / macOS 对话框 / Linux 的 zenity 等）：请用户输入密码与动态码（agent 不代输；输错会重弹或失败，接近 sshd / 堡垒机次数限制前停手问用户）。
4. 提示符出现后 `echo __agent_probe__` 确认控制权；掉线重连会再次弹窗，告诉用户只需再登录这一次。连续认证失败（弹窗被取消、密码 / 验证码错、登录宽限期超时）达 `--max-auth-failures`（默认 3）次时脚本停止并打印重跑命令——无人值守时不要反复重跑，先确认用户在场，避免触发账号锁定；长会话（≥5 min）后掉线不计入。
5. 回退：弹不出窗口（Linux 无图形会话，即 `DISPLAY` / `WAYLAND_DISPLAY` 未设；缺 `zenity` / `kdialog` / `yad`；助手启动失败）→ §2.4 最后手段的人机接力；用户已接管终端 → 按 §2.4 另开（再认证一次）。密码主机默认不用 `scp` / 隧道（新连接会再认证）：小文件按 §6 走会话，大文件先问用户方案。

## 4. 备用通道：`ssh_run.py run`（新建连接）

终端始终优先（§0.1）：能用会话就用会话，包括单条命令。只在两种情况用 `run`：**终端走不通**（无终端工具、被接管且另开失败，§2.4）；**本来就需要独立连接**（探测 / 验证新连接 / 故障对照、纯脚本化自动化要干净退出码）。故障窗口内仍不新建连接（§2.3）。

```sh
python "$S/ssh_run.py" run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'
python "$S/ssh_run.py" run <别名> --timeout 60 -- bash -lc 'cd <write_root>/proj && make -j8'
python "$S/ssh_run.py" run <别名> --dry-run -- bash -lc 'ls -l ~'
```

- 远端命令放 `--` 后作为 **argv**：脚本用 `shlex.join` 拼远端命令（`$HOME`、空格、引号、通配符安全转义），本地不用手写嵌套引号；要登录环境（`module load`、conda）用 `-- bash -lc '...'`，否则 `-- cmd args`。host 不能以 `-` 开头（防 `-oProxyCommand` 注入）。
- 一次连接跑完一组相关命令（`bash -lc 'cd x && cmd1 && cmd2'`）；默认不申请 TTY（确需 `--tty`，不用于密码认证）。
- 退出码：远端原样；`124` = 本地超时（远端进程可能仍在跑 → 改 tmux/nohup，别重复执行）；`255` = ssh 自身失败（附中文提示）；`2` = 本地错误（参数 / ssh 未找到 / `--stdin-file` 读不到）。
- 默认不设本地超时；`--log` 记完整 stdout/stderr + exit / 耗时；`--tail N`（默认 120）控打印行数，`--full` 覆盖；`--stdin-file` 同连接喂数据，`--stdin` 继承 stdin（可能阻塞，慎用）。

## 5. 长任务与后台

- 远端长任务不依赖 SSH 连接存活。常驻会话在远端有 tmux/screen 时已处于其 tmux/screen 会话内（名见 `--session`）：前台跑的任务断线不丢、重连后回到原处，不必再起 tmux/screen；并行任务用 `tmux new-window -d -n <job>`、`tmux new -d -s <job>`、`screen -dmS <job>` 或 `nohup ... > log 2>&1 &`。远端无 tmux/screen 时用 `nohup`。tmux 内不带 `-d` 的 `tmux new` 会报 `sessions should be nested with care`（标准行为，`TMUX=` 前缀可绕过）。本地后台 job 只保住本地 ssh 进程，`job_kill` / 宿主退出仍会断。
- 会话里：`nohup ... &` 立即返回；交互式长命令 `terminal_send(..., run_in_background: true)` + `job_output` 轮询；优先一条命令看多项（`tail -n 20 <log>; ls -l <out>`）。
- 超算 / 共享登录节点（USTC 瀚海、NSCC）：登录节点禁止跑计算，必须 `sbatch`（按站点指定分区 / qos / `--mem`）；登录节点只做文件操作、看队列（`sinfo`、`squeue -u $USER`）。
- 结束 / 清理：确认退出码与产物再删；`tmux kill-session` 属写操作，先确认（§0 第 3 条）。

## 6. 文件传输

**小文件（脚本、配置、几十 KB 内）走会话，不新建连接**：本地 base64 后会话内粘贴 `base64 -d > <write_root>/tmp/x <<'EOF' ... EOF`（顶格）；下载侧用 `base64 -w0 <file>` 读输出。**大文件 / 二进制用 `scp`（新连接）**：先确认远端目录、权限与空间，远端一端在 `<write_root>` 下。

```sh
scp -o BatchMode=yes ./local.csv <别名>:<write_root>/tmp/
scp -o BatchMode=yes <别名>:<write_root>/out/result.csv ./result.csv
```

- 覆盖 / 删除远端文件先确认；大文件传完比对哈希（本机 `Get-FileHash .\result.csv` / `shasum -a 256 ./result.csv` / `sha256sum ./result.csv`，对远端 `sha256sum`）；方向别写反（本地在前），`-r` 递归。
- 故障窗口内 `scp` / `sftp` 会挂（§2.3）：改会话内 base64，或等健康窗口。
- Track B 主机 `scp` 会再触发密码 + 验证码：小文件走会话；大文件先问用户（确需时就再认证一次）。

## 7. 端口转发

- 隧道必然是**新连接**：`ssh -N -L 8888:localhost:8888 <别名>`，本机后台 job 运行并记 job id，加 `-o ExitOnForwardFailure=yes`，用完 `job_kill`；本技能不用 ControlMaster，每条独立，不要 `ssh -O`。
- 有故障窗口的主机在健康窗口内先建好并保持，窗口内不要新建；Track B 主机不要为隧道再建连接（会再认证），确需时先说明。
- 不要 `-R` 暴露内网 / 本机服务到公网，确需先说明风险。

## 8. 故障排查

| 现象 | 处理 |
|---|---|
| 255 + `no such identity` | 私钥路径不存在：报告用户，不要自动改 `~/.ssh/config` |
| 255 + `Permission denied` | 看是否列 `password` / `keyboard-interactive` → Track B（§3）；仅 `publickey` 则确认公钥在 `authorized_keys` |
| 255 + `Permission denied`，私钥带口令 | BatchMode 无法输口令：启 `ssh-agent`（Windows 服务默认禁用，需管理员 `Set-Service ssh-agent -StartupType Manual` + `Start-Service`；macOS / Linux 登录时通常已在跑）再 `ssh-add`，或走 Track B；口令不进文件 |
| 255 + `Too many authentication failures` | 候选密钥过多或反复探测触发 `MaxAuthTries` / fail2ban：停手，`-i` 指定私钥或让用户清理 agent 密钥，别反复 `check` / `run` |
| `Host key verification failed` | **停止**报告：可能重装或中间人；绝不 `StrictHostKeyChecking=no` |
| `Connection timed out` / `refused` / `Could not resolve` / `banner exchange` / `kex_exchange_identification` | 网络、VPN、端口、DNS、fail2ban、sshd 过载或中间设备：让用户确认网络，停手不重试 |
| **新连接认证后 0 字节挂起，已建立会话正常** | sshd 会话建立阻塞（有此故障的主机见 `LOCAL_HOSTS.md`）：停手，保留既有会话等健康窗口；记录时间窗 / `check` 耗时 / `ssh -vvv` 时间戳向管理员报修，不自行改 PAM/sshd |
| 常驻会话无提示符 / 卡住 | 故障窗口（§2.3）或远端在等 stdin / 密码 / TTY：按 §2.3 发 `SIGINT`、确认本地提示符回来后同一终端重跑 `--wait-healthy`，或按 §2.4 |
| 桌面弹出口令助手窗口（Windows「SSH 认证」/ macOS 对话框 / Linux 的 zenity 等）而终端无 password 提示 | askpass 的预期行为（§3），窗口里输入即可，不要另开连接 |
| Track B 弹不出窗口：脚本报「找不到口令助手」，或 ssh 提示 `ssh_askpass` 失败 | 状态行会打印用的是哪个助手。没装先跑 `askpass_setup.py`；Linux 无图形会话、缺 `zenity` / `kdialog` / `yad` 就装上，或用 `--askpass-helper` 指定系统自带的 askpass；仍不行按 §3 第 5 步人机接力 |
| `run` 命令挂住无输出 | 远端在等 stdin / 密码 / TTY：`--tty`、`sudo -n`、加 `--timeout`，或改常驻会话 / tmux 启动 |

## 9. 脚本自测

纯本地、不建立连接，Windows / macOS / Linux 都能跑（重连与退避用假 ssh / 假等待，不等真实间隔；口令助手脚本用伪造的 `osascript` / `zenity` 等测，不弹窗，没有 `sh` / `bash` 的机器自动跳过这组——Windows 上它用的是 Git for Windows 自带的 bash）：

```sh
python -m unittest discover -s "$S" -p "test_*.py"
python "$S/keepalive_ssh.py" testhost --dry-run
```
