#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ssh-remote-ops 执行器：主机清单、认证探测、非交互远端执行。

只面向密钥认证主机；密码/二次验证主机请按 SKILL.md 的 Track B 走可见终端。
仅用标准库，Windows 自带 OpenSSH 客户端（ssh.exe）即可运行。

用法:
  python ssh_run.py hosts
  python ssh_run.py check HOST [--connect-timeout 6]
  python ssh_run.py run HOST [选项] -- 远端命令 [参数 ...]

run 示例:
  python ssh_run.py run gpu01 -- bash -lc 'hostname; nvidia-smi -L'
  python ssh_run.py run myserver --log .tmp/job/ssh.log --timeout 60 -- ls -l ~
  python ssh_run.py run myserver --dry-run -- echo 'a b' '$HOME'

退出码: 远端命令的退出码；124 表示本地超时（远端进程可能仍在运行）；
255 表示 SSH 自身失败（连接/认证/主机密钥），此时看 [ssh] 提示。
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

SSH = shutil.which("ssh") or "ssh"

# 固定参数：非交互、连接超时可覆盖、首连自动接受新主机密钥（已知主机密钥不匹配仍会失败）、
# 保活探测。不要在这里加 ControlMaster：Windows OpenSSH 不支持连接复用。
BASE_OPTIONS = [
    "-o", "BatchMode=yes",
    "-o", "StrictHostKeyChecking=accept-new",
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
    ("connection refused",
     "连接被拒：检查端口、sshd 是否运行、防火墙"),
    ("connection timed out",
     "连接超时：检查网络、VPN、fail2ban"),
    ("banner exchange",
     "握手异常：中间网络设备或 sshd 配置问题"),
]

STATUS_TEXT = {
    "key_ok": "密钥认证可用 → 走 Track A（ssh_run.py run）",
    "needs_interactive": "主机会拒绝密钥，需要密码/二次验证 → 走 Track B（单终端人工认证）",
    "publickey_rejected": "密钥被拒且未开放密码/键盘交互：确认公钥已加入该主机 authorized_keys",
    "missing_identity": "配置里的私钥不存在：让用户修复 ~/.ssh/config 或密钥文件后重试",
    "hostkey": "主机密钥不匹配：停止，向用户报告（可能重装系统或中间人）",
    "dns": "别名解析失败：检查 ~/.ssh/config 的 HostName 与网络",
    "network": "网络层失败：检查端口、sshd、防火墙",
    "timeout": "连接超时：检查网络/VPN/防火墙",
    "unknown_probe": "登录成功但探测输出异常：改用 ssh_run.py run HOST -- bash -lc 'hostname' 人工确认",
    "unknown": "未知失败：用 ssh -vv 复核",
}


def _stdout_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - 控制台不支持时保持默认
            pass


def ssh_config_path() -> Path:
    return Path.home() / ".ssh" / "config"


def list_hosts(config_path: Path | None = None) -> list[str]:
    """列出 ~/.ssh/config 中的 Host 别名（忽略通配符与 ! 否定项；不跟进 Include）。"""
    path = config_path or ssh_config_path()
    if not path.is_file():
        return []
    aliases: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"^\s*Host\s+(.+)$", line, re.IGNORECASE)
        if not match:
            continue
        for token in match.group(1).split():
            if token.startswith(("*", "?", "!")):
                continue
            if token not in aliases:
                aliases.append(token)
    return aliases


def build_ssh_argv(host: str, remote: str | list[str], *,
                   tty: bool = False, connect_timeout: int = 10) -> list[str]:
    """构造 ssh 调用。

    remote 为 list 时按 argv 语义处理：用 shlex.join 拼成一条远端 shell 命令，
    再由 ssh 作为单个参数交给远端登录 shell。这样本地 PowerShell 无需处理嵌套引号。
    """
    command = shlex.join(remote) if isinstance(remote, (list, tuple)) else remote
    return [
        SSH,
        "-o", "BatchMode=yes",
        "-o", f"ConnectTimeout={connect_timeout}",
        *BASE_OPTIONS[2:],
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
    if "connection refused" in low or "timed out" in low or "connection timed out" in low:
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


def _decode(data: bytes | None) -> str:
    return (data or b"").decode("utf-8", errors="replace")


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
            stdin_file: str | None, inherit_stdin: bool) -> tuple[bytes, bytes, int, float]:
    """执行命令，返回 (stdout, stderr, 退出码, 耗时)。超时返回退出码 124。"""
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
        return proc.stdout, proc.stderr, proc.returncode, time.monotonic() - started
    except subprocess.TimeoutExpired as exc:
        return (exc.stdout or b""), (exc.stderr or b""), 124, time.monotonic() - started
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
    argv = build_ssh_argv(args.host, PROBE_COMMAND, connect_timeout=args.connect_timeout)
    out, err, code, elapsed = execute(argv, timeout=args.connect_timeout + 20,
                                      stdin_file=None, inherit_stdin=False)
    out_text, err_text = _decode(out), _decode(err)
    status = classify(code, out_text, err_text)
    lines = [line for line in out_text.splitlines() if line.strip()]
    payload = {
        "host": args.host,
        "status": status,
        "exit": code,
        "elapsed_s": round(elapsed, 2),
        "hostname": lines[1] if status == "key_ok" and len(lines) > 1 else None,
        "user": lines[2] if status == "key_ok" and len(lines) > 2 else None,
        "stderr_tail": "\n".join(err_text.splitlines()[-3:]),
    }
    print(json.dumps(payload, ensure_ascii=False))
    print(f"结论: {STATUS_TEXT.get(status, status)}")
    if code == 255:
        print(f"[ssh] 提示: {failure_hint(err_text)}")
    return 0 if status == "key_ok" else 1


def cmd_run(args: argparse.Namespace) -> int:
    if not args.remote:
        print("缺少远端命令：请在 -- 之后给出命令，例如 -- bash -lc 'hostname'",
              file=sys.stderr)
        return 2
    argv = build_ssh_argv(args.host, args.remote, tty=args.tty,
                          connect_timeout=args.connect_timeout)
    if args.dry_run:
        print(_display(argv))
        return 0
    out, err, code, elapsed = execute(argv, timeout=args.timeout,
                                      stdin_file=args.stdin_file,
                                      inherit_stdin=args.stdin)
    out_text, err_text = _decode(out), _decode(err)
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
        write_log(Path(args.log), argv, out, err, code, elapsed)
        print(f"[ssh] 日志: {args.log}")
    summary = f"[ssh] host={args.host} exit={code} elapsed={elapsed:.2f}s"
    if args.log:
        summary += f" log={args.log}"
    print(summary)
    if code == 255:
        print(f"[ssh] 失败提示: {failure_hint(err_text)}", file=sys.stderr)
    if code == 124:
        print("[ssh] 本地超时：远端命令可能仍在运行；用 tmux/nohup 启动并轮询检查，不要重复执行",
              file=sys.stderr)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SSH 非交互执行器（仅密钥认证主机）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("hosts", help="列出 ~/.ssh/config 中的 Host 别名")

    check = sub.add_parser("check", help="探测主机认证方式（只读）")
    check.add_argument("host")
    check.add_argument("--connect-timeout", type=int, default=6,
                       help="连接超时秒数，默认 6")

    run = sub.add_parser("run", help="在远端正执行一条命令行")
    run.add_argument("host")
    run.add_argument("--log", default=None, help="把完整 stdout/stderr 写到该路径")
    run.add_argument("--timeout", type=float, default=None,
                     help="本地超时秒数（超时退出码 124；远端进程可能仍在运行）")
    run.add_argument("--tail", type=int, default=120,
                     help="最多打印最后 N 行，默认 120")
    run.add_argument("--full", action="store_true", help="打印全部输出（不截断）")
    run.add_argument("--tty", action="store_true",
                     help="申请远端伪终端（-tt）；用于确需 TTY 的命令，不用于密码认证")
    run.add_argument("--stdin-file", default=None, help="把本地文件作为远端命令的 stdin")
    run.add_argument("--stdin", action="store_true", help="继承本地 stdin（谨慎：可能阻塞）")
    run.add_argument("--connect-timeout", type=int, default=10,
                     help="连接超时秒数，默认 10")
    run.add_argument("--dry-run", action="store_true", help="只打印将要执行的 ssh 命令行")
    run.add_argument("remote", nargs="*",
                     help="-- 之后的远端命令与参数")
    return parser


def main(argv: list[str] | None = None) -> int:
    _stdout_utf8()
    args = build_parser().parse_args(argv)
    if args.command == "hosts":
        return cmd_hosts(args)
    if args.command == "check":
        return cmd_check(args)
    return cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
