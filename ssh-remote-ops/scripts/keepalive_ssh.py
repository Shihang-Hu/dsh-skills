#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""侧边栏常驻 SSH 会话：主通道，断线自动重连（失败退避）；可选等健康窗口 / GUI 认证。

在 DSH 侧边栏终端里运行本脚本，保持一条长连 `ssh -t`：远端按安装情况选
tmux / screen / 普通登录 shell（有 tmux/screen 时本地断线不丢远端工作），
本地连接断开后自动重连，直到用户 Ctrl+C 或关闭终端。

这是该主机远端命令的主通道（SKILL.md §2，始终优先）：命令都发进这个会话，包括单条
命令；会话被用户接管时另开一个（换 --session 名，SKILL.md §2.4），终端确实走不通才走
`ssh_run.py run`（SKILL.md §4）。连续连接失败时按指数退避（默认 10 s 起，上限 120 s，
避免反复重试打爆服务器）。

两种认证分支：
  1) Track A 密钥主机（SKILL.md §2）：默认用法；
  2) Track B 密码 + 二次验证主机（SKILL.md §3）：加 --askpass，认证走本机 GUI 口令助手
     （Windows 用 askpass.exe，macOS / Linux 用 askpass.sh 或系统自带的 askpass）。助手依次取
     --askpass-helper、环境变量 SSH_ASKPASS、askpass_setup.py 安装的那个、系统自带的 askpass；
     前两个指向不存在的程序时直接报错，不换别的助手。

--wait-healthy 用于"新连接会被服务端间歇挂起"的主机（LOCAL_HOSTS.md 记有此类故障，SKILL.md
§2.3）：每次连接前先用 ssh_run.py check 等到健康窗口，等待时状态行带出 check 的 status。
只有 status=timeout 可能是故障窗口、才退避重试；其它状态（hostkey、publickey_rejected、
needs_interactive、missing_identity、dns、network、unknown 等）立即停止并退出 1，按
SKILL.md §1 表处理。它依赖密钥探测，不能与 --askpass 同用。

Ctrl+C（SIGINT）会同时送到 ssh 和本脚本：已连接时 ssh 只把它转发给远端并继续运行，
本脚本照旧等 ssh 退出；ssh 在 CTRL_C_GRACE_SECONDS 内退出、或中断发生在连接 / 等健康窗口 /
倒计时期间，才视为用户要停掉本脚本（退出码 130）。

只用标准库，Windows / macOS / Linux 同一套：侧边栏是什么 shell（PowerShell、zsh、bash）都直接
`python keepalive_ssh.py ...` 调用（macOS / Linux 上解释器通常叫 python3），不依赖 PowerShell。

用法:
  python keepalive_ssh.py <别名>                    # Track A
  python keepalive_ssh.py <别名> --wait-healthy     # 已知新连接间歇阻塞（SKILL.md §2.3）
  python keepalive_ssh.py <别名> --askpass [--askpass-helper 助手]   # Track B（SKILL.md §3）
  python keepalive_ssh.py <别名> --dry-run          # 只打印 ssh 命令，不连接

退出码: 0 仅 --dry-run 正常结束；1 = --wait-healthy 的 check 返回 timeout 以外的状态后停止；
2 = 本地错误（参数非法 / 冲突、ssh 未找到、--askpass 找不到口令助手）；
130 = 用户 Ctrl+C 停止；255 = --askpass 连续快速失败达 --max-auth-failures。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from askpass_setup import default_output as askpass_helper_path
from ssh_run import STATUS_TEXT as CHECK_STATUS_TEXT

HERE = Path(__file__).resolve().parent
SSH_RUN = HERE / "ssh_run.py"

# 远端启动命令：tmux → screen → 普通登录 shell。
# 用 sh -lc 再 exec，避免登录 shell 的 .bashrc/.bash_profile 干扰启动；
# 按安装情况选层：tmux 未装才看 screen，都没有则普通 shell；启动失败直接落普通 shell。
# 正常退出（detach/退出）交给本脚本重连。
REMOTE_COMMAND = (
    "sh -lc 'if command -v tmux >/dev/null 2>&1; then tmux new -A -s {session} 2>/dev/null "
    "|| exec bash -l; elif command -v screen >/dev/null 2>&1; then screen -xRR {session} "
    "2>/dev/null || exec bash -l; else exec bash -l; fi'"
)

# 连接级保活参数（与 ssh_run.py 一致；不要加 ControlMaster：Windows OpenSSH 不支持）。
CONNECTION_OPTIONS = [
    "-o", "StrictHostKeyChecking=accept-new",
    "-o", "ConnectTimeout=10",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=4",
]
# 密钥主机用 BatchMode，ssh 不会卡在密码提示上；密码主机去掉它，交给 askpass 弹窗。
BATCH_MODE = ["-o", "BatchMode=yes"]

# macOS / Linux 上系统自带的 askpass 程序名（按序在 PATH 上找，取第一个）；Windows 不适用。
SYSTEM_ASKPASS_HELPERS = (
    "ssh-askpass", "ksshaskpass", "lxqt-openssh-askpass", "x11-ssh-askpass", "ssh-askpass-fullscreen",
)

SESSION_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")

# 认证失败判定窗口（仅 --askpass）：ssh 以 255 退出且本次连接存活不足该秒数才算认证失败；
# 长会话后掉线同样返回 255 但不计入，避免几次网络抖动就停掉常驻会话。
AUTH_FAIL_WINDOW_SECONDS = 300

# Ctrl+C 之后这么久 ssh 仍未退出，说明它已把中断转发给远端（已连接状态），不算停止本脚本。
CTRL_C_GRACE_SECONDS = 10

COLORS = {
    "gray": "\033[90m", "red": "\033[31m", "green": "\033[32m",
    "yellow": "\033[33m", "cyan": "\033[36m",
}
USE_COLOR = False

# 最近一次 Ctrl+C 的时刻（monotonic）；None = 未收到。只记时间、不抛 KeyboardInterrupt，
# 各等待处自行检查，避免 ssh 运行期间把本地脚本一起打断。
_interrupted_at: float | None = None


def _stdout_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - 控制台不支持时保持默认
            pass


def _can_color(stream: object) -> bool:
    """状态行要不要带 ANSI 颜色：非终端 / NO_COLOR 不用；Windows 旧版 conhost 需显式开启
    VT 处理（ConPTY、Windows Terminal 默认已开），开不了就降级为纯文本。"""
    isatty = getattr(stream, "isatty", None)
    if os.environ.get("NO_COLOR") or not callable(isatty) or not isatty():
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        kernel32.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel32.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not handle or not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:  # noqa: BLE001 - 颜色是锦上添花，开不了就不用
        return False


def status(text: str, color: str = "gray") -> None:
    line = f"[dsh {time.strftime('%H:%M:%S')}] {text}"
    if USE_COLOR:
        line = f"{COLORS.get(color, COLORS['gray'])}{line}\033[0m"
    print(line, flush=True)


def _remember_sigint(_signum: int, _frame: object) -> None:
    global _interrupted_at
    _interrupted_at = time.monotonic()


def interrupted() -> bool:
    return _interrupted_at is not None


def clear_interrupt() -> None:
    global _interrupted_at
    _interrupted_at = None


def stop_interrupted() -> int:
    status("已 Ctrl+C：停止重连，回到本地提示符（远端 tmux/screen 里的作业不受影响，重连后回到原处）",
           "yellow")
    return 130


def wait_seconds(seconds: float) -> bool:
    """可被 Ctrl+C 打断的等待；返回 True 表示用户已中断。"""
    deadline = time.monotonic() + seconds
    while not interrupted():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(remaining, 0.5))
    return True


def _check_status(output: str) -> str:
    """取 ssh_run.py check 输出里 JSON 行的 status；取不到返回 unknown。"""
    for line in output.splitlines():
        if line.startswith("{"):
            try:
                value = json.loads(line).get("status")
            except (AttributeError, ValueError):
                break
            return str(value) if value else "unknown"
    return "unknown"


def run_check(host: str, check_timeout: int) -> tuple[int, str]:
    """跑一次 ssh_run.py check，返回 (退出码, status)；退出码 0 = key_ok。

    只取 stdout 的 JSON 行，stderr 丢弃：调用方只关心"为什么还不可用"（故障窗口是 timeout，
    密钥 / 网络问题是别的 status），细节由调用方按需另跑 check。
    """
    proc = subprocess.run(
        [sys.executable, str(SSH_RUN), "check", host, "--connect-timeout", str(check_timeout)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", check=False)
    return proc.returncode, _check_status(proc.stdout or "")


def wait_healthy(host: str, check_timeout: int, retry_seconds: int,
                 delay_cap: int) -> tuple[bool, str | None, int]:
    """循环 check 直到主机可建立新会话。

    返回 (是否已中断, 停止时的 check status, 最近一次 check 的退出码)：健康返回
    (False, None, 0)，用户中断返回 (True, None, exit)，check 非 0 且状态不是 timeout 时
    返回 (False, status, exit) 并停止。

    探测间隔同样指数退避：故障窗口内每次 check 都会在服务端挂住一个会话，
    固定短间隔会反复向 sshd 堆积挂起连接。只有 check status=timeout 可能是故障窗口，
    其它状态（hostkey / publickey_rejected / needs_interactive / missing_identity /
    dns / network / unknown 等）按 SKILL.md §1 表立即停手，不再重试。
    """
    probe_delay = retry_seconds
    while True:
        # check 子进程与本脚本同在前台，Ctrl+C 会一起收到并退出；这里只看退出码与中断标记。
        exit_code, check_status = run_check(host, check_timeout)
        if interrupted():
            return True, None, exit_code
        if exit_code == 0:
            return False, None, exit_code
        if check_status != "timeout":
            return False, check_status, exit_code
        status(f"新连接仍不可用（check status={check_status}），{probe_delay}s 后重试", "yellow")
        if wait_seconds(probe_delay):
            return True, None, exit_code
        probe_delay = min(probe_delay * 2, delay_cap)


def run_ssh(argv: list[str]) -> tuple[int, bool, float]:
    """前台运行 ssh 直到它退出，返回 (退出码, 是否因 Ctrl+C 停止, 本次连接存活秒数)。

    Ctrl+C 会同时送到 ssh 和本脚本：已连接时 ssh 只把它转发给远端并继续运行，此时本脚本
    必须继续等 ssh 退出（否则终端里会留下一个没人管的 ssh）；ssh 在 CTRL_C_GRACE_SECONDS
    内退出，说明用户中断的是连接过程 / 本脚本。
    """
    proc = subprocess.Popen(argv)
    started_at = time.monotonic()
    while True:
        try:
            exit_code = proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            if (_interrupted_at is not None
                    and time.monotonic() - _interrupted_at > CTRL_C_GRACE_SECONDS):
                clear_interrupt()  # ssh 扛住了这次 Ctrl+C（已转发给远端），继续等它退出
            continue
        stopped = interrupted()
        clear_interrupt()
        return exit_code, stopped, time.monotonic() - started_at


def host_name(value: str) -> str:
    """argparse 用：主机别名不能为空、含空白或以 "-" 开头（会被 ssh 当作选项）。"""
    if not value or any(ch.isspace() for ch in value):
        raise argparse.ArgumentTypeError("主机名不能为空或含空白")
    if value.startswith("-"):
        raise argparse.ArgumentTypeError('主机名不能以 "-" 开头（避免被 ssh 当作选项，如 -oProxyCommand）')
    return value


def session_name(value: str) -> str:
    """argparse 用：会话名会嵌进远端 shell 命令，只允许字母、数字、下划线、点、连字符。"""
    if not SESSION_NAME.match(value):
        raise argparse.ArgumentTypeError("会话名只允许字母、数字、下划线、点和连字符")
    return value


def bounded_int(low: int, high: int) -> Callable[[str], int]:
    """argparse 用：只接受 [low, high] 内的整数。"""
    def convert(value: str) -> int:
        try:
            number = int(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"需要 {low}–{high} 的整数: {value!r}") from exc
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"需要 {low}–{high} 的整数: {value!r}")
        return number
    return convert


def is_windows() -> bool:
    """单独成函数便于测试替换（直接改 os.name 会让 pathlib 在 Windows 上选错路径类）。"""
    return os.name == "nt"


def _usable_executable(value: str) -> Path | None:
    """value 是现成的可执行文件时返回其路径（支持 `~`），否则 None。"""
    path = Path(value).expanduser()
    return path if path.is_file() and os.access(path, os.X_OK) else None


def resolve_askpass_helper(configured: str | None = None) -> tuple[Path | None, str]:
    """找出 --askpass 要用的口令助手，返回 (路径, 来源)；找不到返回 (None, 原因)。

    查找顺序：--askpass-helper 指定的 → 已有的环境变量 SSH_ASKPASS → askpass_setup.py 安装的
    → 系统自带的 askpass（仅 macOS / Linux）。前两项是用户点名的程序，不存在或不可执行时直接
    报错，不悄悄换别的助手（换一个等于把口令交给别的程序）。
    """
    for label, value in (("--askpass-helper", configured),
                         ("环境变量 SSH_ASKPASS", os.environ.get("SSH_ASKPASS"))):
        if not value:
            continue
        path = _usable_executable(value)
        if path is not None:
            return path, label
        found = shutil.which(value)
        if found is not None:
            return Path(found), label
        return None, f"{label} 指向的程序不存在或不可执行：{value}"
    managed = askpass_helper_path()
    if _usable_executable(str(managed)) is not None:
        return managed, "askpass_setup.py 安装的助手"
    if is_windows():
        return None, f"未找到口令助手 {managed}"
    for name in SYSTEM_ASKPASS_HELPERS:
        found = shutil.which(name)
        if found is not None:
            return Path(found), f"系统自带的 {name}"
    return None, f"未找到口令助手（{managed} 不存在，PATH 上也没有系统自带的 askpass）"


def build_ssh_argv(ssh: str, host: str, session: str, *, askpass: bool) -> list[str]:
    options = ([] if askpass else BATCH_MODE) + CONNECTION_OPTIONS
    return [ssh, *options, "-t", host, REMOTE_COMMAND.format(session=session)]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="侧边栏常驻 SSH 会话：断线自动重连（失败退避）；可选等健康窗口 / GUI 认证",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("host", metavar="别名", type=host_name,
                        help="~/.ssh/config 中的别名或主机名；不能以 - 开头")
    parser.add_argument("--session", type=session_name, default="dsh",
                        help="远端 tmux/screen 会话名，默认 dsh；与被接管的终端并行另开时必须换名"
                             "（tmux new -A / screen -xRR 遇同名会挂进同一个远端会话）")
    parser.add_argument("--askpass", action="store_true",
                        help="GUI 认证（密码 / 二次验证主机）：设置 SSH_ASKPASS 与"
                             " SSH_ASKPASS_REQUIRE=force，认证后终端仍归 agent 控制")
    parser.add_argument("--askpass-helper", metavar="路径", default=None,
                        help="仅 --askpass：口令助手程序的路径；默认依次找环境变量 SSH_ASKPASS、"
                             "askpass_setup.py 安装的助手、系统自带的 askpass（macOS / Linux）")
    parser.add_argument("--wait-healthy", action="store_true",
                        help="连接前循环 ssh_run.py check 直到主机可建立新会话；只用于已知会间歇"
                             "阻塞新连接的主机，不能与 --askpass 同用；check 状态不是 timeout"
                             "时立即停止（退出码 1）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将执行的 ssh 命令，不连接")
    parser.add_argument("--check-timeout", type=bounded_int(1, 300), default=8,
                        help="--wait-healthy 时 check 的连接超时秒数，默认 8（check 本地总超时 = 该值 + 20 s）")
    parser.add_argument("--retry-seconds", type=bounded_int(1, 3600), default=10,
                        help="断开 / 失败后的基础重试间隔秒数，连续失败按 2 倍指数退避（上限 max(120, 本值)），"
                             "默认 10；--wait-healthy 的探测间隔也从此值起退避")
    parser.add_argument("--max-auth-failures", type=bounded_int(0, 100), default=3,
                        help="仅 --askpass：连续快速失败达此次数后停止脚本（退出码 255）并打印重跑命令，"
                             "默认 3，0 = 不限。快速失败 = ssh 以 255 退出且本次连接存活不足 5 分钟")
    return parser


def rerun_command(argv: list[str]) -> str:
    """Format a terminal-ready re-run command for this platform's interactive shell."""
    parts = [str(part) for part in argv]
    if os.name == "nt":
        # The skill's Windows terminal is PowerShell (SKILL.md §2.1). A quoted
        # executable path at command position needs the call operator, and
        # single-quoted shlex output is not a command there; list2cmdline gives
        # the double-quoted argument form PowerShell accepts.
        return "& " + subprocess.list2cmdline(parts)
    return shlex.join(parts)


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR
    _stdout_utf8()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(raw_argv)
    USE_COLOR = _can_color(sys.stdout)

    # --askpass-helper 点名了助手，必须同时加 --askpass 才会用到。
    if args.askpass_helper is not None and not args.askpass:
        parser.error("--askpass-helper 需要同时加 --askpass")

    # --wait-healthy 用 check（BatchMode 密钥探测）判断窗口，密码主机永远判定失败。
    if args.askpass and args.wait_healthy:
        status("--askpass 与 --wait-healthy 不能同用：健康探测走密钥认证；去掉 --wait-healthy 后重试", "red")
        return 2

    if args.dry_run:
        # 只做参数/命令检查，不连接、不要求凭证；供测试与人工核对。
        status("DryRun（不连接）")
        print(" ".join(build_ssh_argv("ssh", args.host, args.session, askpass=args.askpass)))
        return 0

    ssh = shutil.which("ssh")
    if ssh is None:
        status("未找到 ssh 客户端（OpenSSH）", "red")
        return 2
    if args.wait_healthy and not SSH_RUN.is_file():
        status(f"缺少 {SSH_RUN.name}：--wait-healthy 需要 ssh_run.py check", "red")
        return 2
    if args.askpass:
        helper, source = resolve_askpass_helper(args.askpass_helper)
        if helper is None:
            status(f"找不到口令助手：{source}。先运行 python \"{HERE / 'askpass_setup.py'}\" 安装，"
                   "或用 --askpass-helper 指定；无图形环境时按 SKILL.md §3 人机接力", "red")
            return 2
        os.environ["SSH_ASKPASS"] = str(helper)
        os.environ["SSH_ASKPASS_REQUIRE"] = "force"
        status(f"口令助手：{helper}（{source}）", "cyan")

    ssh_argv = build_ssh_argv(ssh, args.host, args.session, askpass=args.askpass)
    delay_cap = max(120, args.retry_seconds)
    attempt = failures = auth_failures = 0
    previous_handler = signal.signal(signal.SIGINT, _remember_sigint)
    try:
        while True:
            attempt += 1
            if args.wait_healthy:
                status("等待健康窗口（ssh_run.py check）...", "cyan")
                interrupted_by_user, blocked_status, check_exit = wait_healthy(
                    args.host, args.check_timeout, args.retry_seconds, delay_cap)
                if interrupted_by_user:
                    return stop_interrupted()
                if blocked_status is not None:
                    status(f"--wait-healthy 停止：check status={blocked_status}，exit={check_exit}"
                           "（只有 timeout 可能是故障窗口），不再重试", "red")
                    if check_exit == 2:
                        status("check 本地错误（exit=2）：检查 ssh 客户端 / 参数（SKILL.md §1）；不重试", "yellow")
                    else:
                        status("处理（SKILL.md §1 表）：" + CHECK_STATUS_TEXT.get(
                            blocked_status, "按 §1 表对症处理，不要反复重试"), "yellow")
                    return 1
                status("健康窗口：开始连接", "green")

            status(f"连接 {args.host}（第 {attempt} 次）...", "green")
            try:
                exit_code, stopped, lifetime = run_ssh(ssh_argv)
            except OSError as exc:
                status(f"无法启动 ssh：{exc}", "red")
                return 2
            if stopped:
                return stop_interrupted()

            # 正常退出（用户 exit、tmux detach 等）不算失败，下轮恢复基础间隔。
            failures = 0 if exit_code == 0 else failures + 1
            if exit_code == 255:
                status("ssh 自身失败（连接/认证/主机密钥）：见 SKILL.md §8；known_hosts 不一致时停手报告", "red")
            if (args.askpass and args.max_auth_failures > 0 and exit_code == 255
                    and lifetime < AUTH_FAIL_WINDOW_SECONDS):
                auth_failures += 1
            else:
                auth_failures = 0
            if args.max_auth_failures > 0 and auth_failures >= args.max_auth_failures:
                status(f"连续快速失败 {auth_failures} 次（5 分钟内 ssh 以 255 退出，不区分具体原因）："
                       "停止重连，避免触发账号锁定", "red")
                rerun = rerun_command([sys.executable, str(Path(__file__).resolve()), *raw_argv])
                status(f"用户在场时在同一终端重跑：{rerun}", "yellow")
                return 255

            delay = args.retry_seconds
            if failures >= 2:
                delay = min(args.retry_seconds * 2 ** (failures - 2), delay_cap)
                status(f"连接结束 exit={exit_code}，连续失败 {failures} 次：{delay}s 后重连"
                       "（持续失败见 SKILL.md §8；Ctrl+C 或关闭该终端停止）", "red")
            else:
                status(f"连接结束 exit={exit_code}，{delay}s 后重连；关闭该终端停止", "red")
            if wait_seconds(delay):
                return stop_interrupted()
    finally:
        signal.signal(signal.SIGINT, previous_handler)


if __name__ == "__main__":
    raise SystemExit(main())
