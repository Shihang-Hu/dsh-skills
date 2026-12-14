#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""安装 GUI SSH 口令助手（SSH_ASKPASS），Windows / macOS / Linux 通用。

用途：密码 + 二次验证主机上，让 ssh 通过 SSH_ASKPASS 在独立窗口里询问
密码/验证码，从而认证输入不进入 DSH 终端，终端控制权保留在 agent 手里
（SKILL.md §3）。

  Windows      用系统自带 .NET Framework 的 csc.exe 把 askpass_gui.cs 编译成
               askpass.exe（WinForms 置顶窗；无需安装 SDK）；
  macOS/Linux  安装 askpass_gui.sh（macOS 用 osascript，Linux 用 zenity /
               kdialog / yad），换行统一为 LF、权限 0700。

用法:
  python askpass_setup.py                 # 安装到默认位置（见下）
  python askpass_setup.py --out PATH      # 安装到自定义路径

默认位置（换机或助手源码更新后重跑，会覆盖旧版）:
  Windows        %LOCALAPPDATA%\\dsh\\ssh-askpass\\askpass.exe
  macOS / Linux  $XDG_DATA_HOME/dsh/ssh-askpass/askpass.sh
                 （未设 XDG_DATA_HOME 时在 ~/.local/share/ 下）

只用标准库。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_CS = HERE / "askpass_gui.cs"
SOURCE_SH = HERE / "askpass_gui.sh"
HELPER_DIR = ("dsh", "ssh-askpass")


def find_csc() -> Path | None:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for ver in ("v4.0.30319", "v2.0.50727"):
        for arch in ("Framework64", "Framework"):
            candidate = windir / "Microsoft.NET" / arch / ver / "csc.exe"
            if candidate.is_file():
                return candidate
    return None


def is_windows() -> bool:
    """单独成函数便于测试替换（直接改 os.name 会让 pathlib 在 Windows 上选错路径类）。"""
    return os.name == "nt"


def default_output() -> Path:
    """口令助手的默认安装位置：Windows 是 exe，macOS / Linux 是 sh。"""
    if is_windows():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        name = "askpass.exe"
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        name = "askpass.sh"
    return Path(base).joinpath(*HELPER_DIR, name)


def install_posix(out: Path) -> None:
    """把 askpass_gui.sh 写到 out。

    换行统一成 LF（CRLF 会让 sh 报错，仓库在 Windows 上检出时可能出现），权限 0700：
    只有本人可读可执行，仓库副本丢了执行位也不影响。
    """
    content = SOURCE_SH.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not content.endswith("\n"):
        content += "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(content.encode("utf-8"))
    out.chmod(0o700)


def compile_windows(out: Path) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(find_csc()), "/nologo", "/target:winexe", f"/out:{out}",
        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", str(SOURCE_CS),
    ]
    proc = subprocess.run(command, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out.is_file():
        print(proc.stdout or "", file=sys.stderr)
        print(proc.stderr or "", file=sys.stderr)
        print("编译失败", file=sys.stderr)
        return False
    return True


def print_usage(out: Path) -> None:
    keepalive = HERE / "keepalive_ssh.py"
    print(f"已安装: {out}")
    if out.resolve() == default_output().resolve():
        print("直接用侧边栏常驻会话脚本最省事（--askpass 会自动找到它，")
        print("并设置 SSH_ASKPASS 与 SSH_ASKPASS_REQUIRE=force）：")
        print(f'  python "{keepalive}" <别名> --askpass')
    else:
        print("这是自定义路径，--askpass 不会自动找到它；请用 --askpass-helper 指定：")
        print(f'  python "{keepalive}" <别名> --askpass --askpass-helper "{out}"')
    print("也可手动设置环境变量 SSH_ASKPASS=<上面的路径>、SSH_ASKPASS_REQUIRE=force 后运行：")
    print("  ssh <别名>")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="安装 GUI SSH 口令助手（Windows 编译 askpass.exe；macOS / Linux 安装 askpass.sh）")
    parser.add_argument("--out", default=None, help="安装路径（默认位置见脚本说明）")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    if not is_windows():
        if not SOURCE_SH.is_file():
            print(f"缺少源码: {SOURCE_SH}", file=sys.stderr)
            return 1
        out = Path(args.out) if args.out else default_output()
        try:
            install_posix(out)
        except OSError as exc:
            print(f"安装失败 {out}: {exc}", file=sys.stderr)
            return 1
        print_usage(out)
        return 0

    if not SOURCE_CS.is_file():
        print(f"缺少源码: {SOURCE_CS}", file=sys.stderr)
        return 1
    if find_csc() is None:
        print("未找到 .NET Framework 的 csc.exe，无法编译 askpass 助手", file=sys.stderr)
        return 1
    out = Path(args.out) if args.out else default_output()
    if not compile_windows(out):
        return 1
    print_usage(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
