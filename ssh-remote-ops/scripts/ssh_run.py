#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ssh-remote-ops 执行器：列主机别名、只读认证探测、以新建连接非交互执行远端命令。

只用标准库和系统 OpenSSH。常驻会话是主通道（keepalive_ssh.py）；run 是备用通道。
用法与退出码见 --help。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

SSH = shutil.which("ssh") or "ssh"

# 连接级保活参数。不要在这里加 ControlMaster：Windows OpenSSH 不支持连接复用，
# 会话复用只能靠侧边栏常驻会话（SKILL.md §2）。
CONNECTION_OPTIONS = [
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=4",
]

PROBE_COMMAND = "printf 'SSH_PROBE_OK\\n'; hostname; id -un"

FAILURE_HINTS = [
    ("no such identity",
     "IdentityFile 指向的私钥不存在：检查 ~/.ssh/config 的 IdentityFile 路径"),
    ("host key verification failed",
     "远端主机密钥与 known_hosts 不一致：停止操作并向用户报告，切勿关闭校验"),
    ("could not resolve hostname",
     "主机名解析失败：检查 ~/.ssh/config 的 HostName、DNS、VPN"),
    ("permission denied",
     "认证被拒：若含 password/keyboard-interactive，说明该主机需要密码/二次验证 → 走 Track B"),
    ("too many authentication failures",
     "认证失败次数过多：检查 ssh-agent 已加载的密钥/口令与远端 authorized_keys，或用 -i 指定私钥"),
    ("connection refused",
     "连接被拒：检查端口、sshd 是否运行、防火墙"),
    ("connection timed out",
     "连接超时：检查网络、VPN、fail2ban"),
    ("banner exchange",
     "握手异常：中间网络设备或 sshd 配置问题"),
]

STATUS_TEXT = {
    "key_ok": "密钥认证可用 → 开/复用侧边栏常驻会话（终端始终优先，被占用可重开；run 为备用，见 SKILL.md §4）",
    "needs_interactive": "主机会拒绝密钥，需要密码/二次验证 → Track B：常驻会话 + --askpass（SKILL.md §3）",
    "publickey_rejected": "密钥被拒且未开放密码/键盘交互：确认公钥已加入该主机 authorized_keys",
    "missing_identity": "配置里的私钥不存在：让用户修复 ~/.ssh/config 或密钥文件后重试",
    "hostkey": "主机密钥不匹配：停止，向用户报告（可能重装系统或中间人）",
    "dns": "别名解析失败：检查 ~/.ssh/config 的 HostName 与网络",
    "network": "网络层失败：检查端口、sshd、防火墙",
    "timeout": "连接超时：检查网络/VPN/防火墙",
    "unknown_probe": "登录成功但探测输出异常：改用 ssh_run.py run HOST -- bash -lc 'hostname' 人工确认",
    "unknown": "未知失败：用 ssh -vv 复核",
}


class ExecutionResult(NamedTuple):
    """execute() 的结果。

    ``timed_out`` 用来区分「本地超时」与「远端命令自身以 124 退出」（如远端
    使用 GNU timeout），两者都会把退出码 124 原样传给调用方。
    """
    stdout: bytes
    stderr: bytes
    exit_code: int
    elapsed: float
    timed_out: bool = False


def _stdout_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - 控制台不支持时保持默认
            pass


def ssh_config_path() -> Path:
    return Path.home() / ".ssh" / "config"


def _strip_inline_comment(line: str) -> str:
    """去掉引号外的行尾注释：ssh_config 中引号内的 # 不算注释。"""
    in_quotes = False
    for index, char in enumerate(line):
        if char == '"':
            in_quotes = not in_quotes
        elif char == "#" and not in_quotes:
            return line[:index]
    return line


def list_hosts(config_path: Path | None = None) -> list[str]:
    """列出 ~/.ssh/config 中的 Host 别名。

    支持 ``Host alias`` 与 ``Host=alias`` 两种写法（ssh_config 允许空白或一个 = 分隔），
    忽略引号外的行尾注释、通配符与 ! 否定项；不跟进 Include。
    """
    path = config_path or ssh_config_path()
    if not path.is_file():
        return []
    aliases: list[str] = []
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = _strip_inline_comment(raw_line)
        match = re.match(r"^\s*Host(?:\s*=\s*|\s+)(.+)$", line, re.IGNORECASE)
        if not match:
            continue
        for token in match.group(1).split():
            if token.startswith(("*", "?", "!")):
                continue
            if token not in aliases:
                aliases.append(token)
    return aliases


def validate_host(host: str) -> str:
    """校验主机名/别名，防止其被 ssh 当作选项；返回原值便于链式调用。"""
    if not host:
        raise ValueError("主机名不能为空")
    if host.startswith("-"):
        raise ValueError('主机名不能以 "-" 开头（避免被 ssh 当作选项，如 -oProxyCommand）')
    return host


def build_ssh_argv(host: str, remote: str | list[str], *,
                   tty: bool = False, connect_timeout: int = 10) -> list[str]:
    """构造 ssh 调用。

    remote 为 list 时按 argv 语义处理：用 shlex.join 拼成一条远端 shell 命令，
    再由 ssh 作为单个参数交给远端登录 shell。这样本地 shell（PowerShell / bash / zsh）
    无需处理嵌套引号。
    """
    command = shlex.join(remote) if isinstance(remote, (list, tuple)) else remote
    return [
        SSH,
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", f"ConnectTimeout={connect_timeout}",
        *CONNECTION_OPTIONS,
        "-tt" if tty else "-T",
        host,
        command,
    ]


def failure_hint(stderr_text: str) -> str:
    low = stderr_text.lower()
    for needle, hint in FAILURE_HINTS:
        if needle in low:
            return hint
    return "SSH 自身失败（连接/认证）：用 ssh -vv 复核，或检查网络与 sshd 日志"


def classify(exit_code: int, stdout_text: str, stderr_text: str) -> str:
    """把一次探测/执行结果归类为状态码，供 check 命令与人工判断使用。"""
    if exit_code == 0 and "SSH_PROBE_OK" in stdout_text:
        return "key_ok"
    if exit_code == 124:
        return "timeout"
    low = stderr_text.lower()
    if "host key verification failed" in low:
        return "hostkey"
    if "could not resolve hostname" in low:
        return "dns"
    if "no such identity" in low:
        return "missing_identity"
    if "permission denied" in low:
        if "password" in low or "keyboard-interactive" in low:
            return "needs_interactive"
        return "publickey_rejected"
    if ("connection refused" in low or "timed out" in low
            or "connection timed out" in low or "no route to host" in low):
        return "network"
    if exit_code == 0:
        return "unknown_probe"
    return "unknown"


def bounded(text: str, tail: int = 120, full: bool = False) -> tuple[str, int]:
    """返回 (要打印的文本, 省略的行数)。full=True 时不省略。"""
    if full or not text:
        return text, 0
    lines = text.splitlines()
    if len(lines) <= tail:
        return text, 0
    return "\n".join(lines[-tail:]), len(lines) - tail


_TEXT_ENCODINGS = ("utf-8", "mbcs") if os.name == "nt" else ("utf-8",)
_OCTAL_ESCAPE = re.compile(rb"(?:\\[0-7]{3})+")
_OCTAL_DIGITS = re.compile(rb"\\[0-7]{3}")


def _unescape_octal(data: bytes) -> bytes:
    """把 Windows OpenSSH 本地化消息中的 \\ooo 转义还原成原始字节。"""
    def repl(match: re.Match[bytes]) -> bytes:
        run = match.group(0)
        return bytes(int(run[i + 1:i + 4], 8) for i in range(0, len(run), 4))
    return _OCTAL_ESCAPE.sub(repl, data)


def _looks_like_localized_escapes(data: bytes) -> bool:
    """判断输出是否是 Windows OpenSSH 对本地化消息做的 \\ooo 转义。

    仅当出现 4 个以上且全部 >= 0x80 的转义字节时才认定（本地化中文/日文消息符合）；
    普通日志里少见的 ``\\123`` 这类转义不会被误还原。
    """
    values = [int(m.group(0)[1:], 8) for m in _OCTAL_DIGITS.finditer(data)]
    return len(values) >= 4 and all(0x80 <= value <= 0xFF for value in values)


def _decode(data: bytes | None) -> str:
    """解码本机 ssh 输出：优先 UTF-8。

    Windows OpenSSH 把本地化 stderr 消息按系统 ANSI 码页转成 `\\262\\273...` 转义
    （中文 Windows 上实测），这里先还原再用 ANSI 码页解码；普通 UTF-8 输出不受影响。
    """
    raw = data or b""
    candidates = [raw]
    if raw.isascii() and _looks_like_localized_escapes(raw):
        candidates.insert(0, _unescape_octal(raw))
    for candidate in candidates:
        for encoding in _TEXT_ENCODINGS:
            try:
                return candidate.decode(encoding)
            except UnicodeDecodeError:
                continue
    return raw.decode("utf-8", errors="replace")


def _display(argv: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in argv)


def write_log(path: Path, argv: list[str], out: bytes, err: bytes,
              exit_code: int, elapsed: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (f"# ssh: {_display(argv)}\n"
              f"# exit={exit_code} elapsed={elapsed:.2f}s\n"
              f"--- stdout ---\n").encode("utf-8")
    body = header + out + b"\n--- stderr ---\n" + err + b"\n"
    path.write_bytes(body)


def execute(argv: list[str], *, timeout: float | None,
            stdin_file: str | None, inherit_stdin: bool) -> ExecutionResult:
    """执行命令并返回 ExecutionResult。本地超时 exit_code=124、timed_out=True。"""
    stdin = subprocess.DEVNULL
    opened = None
    if inherit_stdin:
        stdin = None
    elif stdin_file:
        opened = open(stdin_file, "rb")
        stdin = opened
    started = time.monotonic()
    try:
        proc = subprocess.run(argv, stdin=stdin, capture_output=True,
                              timeout=timeout if timeout and timeout > 0 else None)
        return ExecutionResult(proc.stdout, proc.stderr, proc.returncode,
                               time.monotonic() - started)
    except subprocess.TimeoutExpired as exc:
        return ExecutionResult(exc.stdout or b"", exc.stderr or b"", 124,
                               time.monotonic() - started, True)
    finally:
        if opened is not None:
            opened.close()


def cmd_hosts(_args: argparse.Namespace) -> int:
    path = ssh_config_path()
    aliases = list_hosts(path)
    print(f"# {path}")
    if not aliases:
        print("（没有可用的 Host 别名；用 ssh HOST 直接连接，或让用户补充 ~/.ssh/config）")
    for alias in aliases:
        print(alias)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    try:
        validate_host(args.host)
    except ValueError as exc:
        print(f"[ssh] 参数错误: {exc}", file=sys.stderr)
        return 2
    argv = build_ssh_argv(args.host, PROBE_COMMAND, connect_timeout=args.connect_timeout)
    try:
        result = execute(argv, timeout=args.connect_timeout + 20,
                         stdin_file=None, inherit_stdin=False)
    except OSError as exc:
        print(f"[ssh] 无法启动 ssh（PATH 中未找到 OpenSSH 客户端）：{exc}", file=sys.stderr)
        return 2
    except (OverflowError, ValueError) as exc:
        # 极端 --connect-timeout 会超出平台时间表示范围；与 cmd_run 一致按本地错误处理
        print(f"[ssh] 本地执行参数无效: {exc}", file=sys.stderr)
        return 2
    out_text, err_text = _decode(result.stdout), _decode(result.stderr)
    status = classify(result.exit_code, out_text, err_text)
    lines = [line.strip() for line in out_text.splitlines() if line.strip()]
    # 登录横幅/banner 可能出现在探测输出之前，按标记定位 hostname/user
    marker = lines.index("SSH_PROBE_OK") if "SSH_PROBE_OK" in lines else -1
    payload = {
        "host": args.host,
        "status": status,
        "exit": result.exit_code,
        "elapsed_s": round(result.elapsed, 2),
        "hostname": lines[marker + 1] if marker >= 0 and len(lines) > marker + 1 else None,
        "user": lines[marker + 2] if marker >= 0 and len(lines) > marker + 2 else None,
        "stderr_tail": "\n".join(err_text.splitlines()[-3:]),
    }
    print(json.dumps(payload, ensure_ascii=False))
    print(f"结论: {STATUS_TEXT.get(status, status)}")
    if result.exit_code == 255:
        print(f"[ssh] 提示: {failure_hint(err_text)}")
    if status == "timeout" and not err_text.strip():
        print("[ssh] 提示: 本地超时且 ssh 无错误输出：更像服务端 sshd 会话建立阻塞"
              "（SKILL.md §2.3），不是网络问题；不要重复重试，改用已建立的常驻会话等健康窗口")
    return 0 if status == "key_ok" else 1


def cmd_run(args: argparse.Namespace) -> int:
    try:
        validate_host(args.host)
    except ValueError as exc:
        print(f"[ssh] 参数错误: {exc}", file=sys.stderr)
        return 2
    if not args.remote:
        print("缺少远端命令：请在 -- 之后给出命令，例如 -- bash -lc 'hostname'",
              file=sys.stderr)
        return 2
    argv = build_ssh_argv(args.host, args.remote, tty=args.tty,
                          connect_timeout=args.connect_timeout)
    if args.dry_run:
        print(_display(argv))
        return 0
    if args.stdin_file and not Path(args.stdin_file).is_file():
        print(f"[ssh] 无法读取 --stdin-file: 文件不存在或不可读 {args.stdin_file}",
              file=sys.stderr)
        return 2
    try:
        result = execute(argv, timeout=args.timeout,
                         stdin_file=args.stdin_file,
                         inherit_stdin=args.stdin)
    except OSError as exc:
        print(f"[ssh] 执行 ssh 失败: {exc}", file=sys.stderr)
        return 2
    except (OverflowError, ValueError) as exc:
        # 极端 --timeout 值（如 1e300）会超出平台时间表示范围
        print(f"[ssh] 本地执行参数无效: {exc}", file=sys.stderr)
        return 2
    out_text, err_text = _decode(result.stdout), _decode(result.stderr)
    code, elapsed = result.exit_code, result.elapsed
    text = out_text
    if err_text:
        text = f"{text}\n[stderr]\n{err_text}" if text else f"[stderr]\n{err_text}"
    shown, omitted = bounded(text, tail=args.tail, full=args.full)
    if shown:
        print(shown)
    if omitted:
        extra = "（--log 查看全文）" if args.log else "（重跑时加 --log 或 --full 查看全文）"
        print(f"[ssh] 输出较长，已省略前 {omitted} 行{extra}")
    if args.log:
        try:
            write_log(Path(args.log), argv, result.stdout, result.stderr, code, elapsed)
        except OSError as exc:
            print(f"[ssh] 日志写入失败 {args.log}: {exc}", file=sys.stderr)
        else:
            print(f"[ssh] 日志: {args.log}")
    summary = f"[ssh] host={args.host} exit={code} elapsed={elapsed:.2f}s"
    if args.log:
        summary += f" log={args.log}"
    print(summary)
    if code == 255:
        print(f"[ssh] 失败提示: {failure_hint(err_text)}", file=sys.stderr)
    if code == 124 and result.timed_out:
        print("[ssh] 本地超时：远端命令可能仍在运行；用 tmux/nohup 启动并轮询检查，不要重复执行",
              file=sys.stderr)
    return code


def positive_int(value: str) -> int:
    """argparse 用：只接受正整数。"""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"需要正整数: {value!r}") from exc
    if number < 1:
        raise argparse.ArgumentTypeError(f"需要正整数: {value!r}")
    return number


def non_negative_int(value: str) -> int:
    """argparse 用：只接受非负整数（OpenSSH 的 ConnectTimeout 允许 0=默认）。"""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"需要非负整数: {value!r}") from exc
    if number < 0:
        raise argparse.ArgumentTypeError(f"需要非负整数: {value!r}")
    return number


def positive_float(value: str) -> float:
    """argparse 用：只接受有限正数（inf 会让平台时间转换溢出）。"""
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"需要有限正数: {value!r}") from exc
    if not math.isfinite(number) or not (number > 0):
        raise argparse.ArgumentTypeError(f"需要有限正数: {value!r}")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SSH 非交互执行器：hosts / check / run；run 每次新建连接，"
                    "是常驻会话的备用通道（仅密钥认证主机）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "退出码: hosts 0（本地错误 2）；check 见 ssh_run.py check --help；"
            "run 见 ssh_run.py run --help。\n\n"
            "示例:\n"
            "  python ssh_run.py hosts\n"
            "  python ssh_run.py check <别名> --connect-timeout 10\n"
            "  python ssh_run.py run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "hosts", help="列出 ~/.ssh/config 中的 Host 别名",
        description="列出 ~/.ssh/config 中的 Host 别名（不跟进 Include，忽略通配符与 ! 否定项）。")

    check = sub.add_parser(
        "check", help="探测主机认证方式（只读）",
        description="只读探测：输出一行 JSON 与结论；key_ok 退出 0，其它状态退出 1（探测结果，"
                    "不是脚本异常），本地错误退出 2。只有 timeout 可能是故障窗口，"
                    "其它状态立即停手（见 SKILL.md §8）。")
    check.add_argument("host")
    check.add_argument("--connect-timeout", type=non_negative_int, default=6,
                       help="连接超时秒数（非负整数，0=OpenSSH 默认），默认 6；本地总超时再加 20 s")

    run = sub.add_parser(
        "run", help="在远端执行一条命令（新建连接，不能复用常驻会话；备用通道，终端走不通才用）",
        description="每次新建连接（默认不申请 TTY，仅密钥主机）；远端命令写在 -- 后作为 argv，"
                    "脚本用 shlex.join 转义，本地不用手写嵌套引号。host 不能以 - 开头。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "退出码: 远端命令退出码原样传出；124 = 本地超时（远端进程可能仍在运行；远端自身返回 124 "
            "也原样传出但不打印本地超时提示）；255 = ssh 自身失败（附中文提示）；"
            "2 = 本地错误（参数非法、ssh 未找到、--stdin-file 读不到）。\n\n"
            "示例:\n"
            "  python ssh_run.py run <别名> --log .tmp/job/ssh.log -- bash -lc 'hostname; nvidia-smi -L'\n"
            "  python ssh_run.py run <别名> --timeout 60 -- bash -lc 'cd ~/dsh-work/proj && make -j8'\n"
            "  python ssh_run.py run <别名> --dry-run -- ls -l ~"
        ),
    )
    run.add_argument("host")
    run.add_argument("--log", default=None, help="把完整 stdout/stderr + exit / 耗时写到该路径")
    run.add_argument("--timeout", type=positive_float, default=None,
                     help="本地超时秒数（有限正数，默认不设）；本地超时退出码 124，远端进程可能仍在运行")
    run.add_argument("--tail", type=positive_int, default=120,
                     help="最多打印最后 N 行（正整数），默认 120；--full 时忽略")
    run.add_argument("--full", action="store_true", help="打印全部输出（覆盖 --tail 截断）")
    run.add_argument("--tty", action="store_true",
                     help="申请远端伪终端（-tt）；用于确需 TTY 的命令，不用于密码认证")
    stdin_group = run.add_mutually_exclusive_group()
    stdin_group.add_argument("--stdin-file", default=None,
                             help="把本地文件作为远端命令的 stdin")
    stdin_group.add_argument("--stdin", action="store_true",
                             help="继承本地 stdin（谨慎：可能阻塞）；与 --stdin-file 互斥")
    run.add_argument("--connect-timeout", type=non_negative_int, default=10,
                     help="连接超时秒数（非负整数，0=OpenSSH 默认），默认 10（check 默认 6）")
    run.add_argument("--dry-run", action="store_true", help="只打印将要执行的 ssh 命令行")
    run.add_argument("remote", nargs="*",
                     help="远端命令与参数（推荐写在 -- 之后；旧式直接列出的写法仍接受）")
    return parser


def split_remote(argv: list[str]) -> tuple[list[str], list[str]]:
    """把 ``run … -- 远端命令`` 的第一个 ``--`` 切出来，返回 (交给 argparse 的部分, 远端 argv)。

    Python 3.11（及更早版本）的 argparse 在子解析器里不消费 ``--``（报 unrecognized arguments），
    且会吞掉远端命令里的 ``--``；3.12 起才正常（2026-12-08 实测 3.11.16 失败，3.12.14 起正常），
    所以在进入 argparse 前手动切分，各版本行为一致。选项仍须写在 ``--`` 之前，其后内容原样作为
    远端 argv；不带 ``--`` 的旧写法照旧交给 ``remote`` 的 ``nargs="*"``。旧写法在 ``--`` 之前
    已有的远端参数与切出的部分在 main() 里合并，不丢参数（如 ``run HOST echo -- hi``）。
    """
    argv = list(argv)
    if len(argv) > 1 and argv[0] == "run" and "--" in argv:
        index = argv.index("--")
        return argv[:index], argv[index + 1:]
    return argv, []


def main(argv: list[str] | None = None) -> int:
    _stdout_utf8()
    head, remote = split_remote(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(head)
    if args.command == "run" and remote:
        # argparse 在 -- 前已收到的远端参数（旧式写法，如 run HOST echo -- hi）必须保留；
        # 合并后与 3.12+ 原生解析一致，不再覆盖丢弃。
        args.remote = [*args.remote, *remote]
    if args.command == "hosts":
        return cmd_hosts(args)
    if args.command == "check":
        return cmd_check(args)
    return cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
