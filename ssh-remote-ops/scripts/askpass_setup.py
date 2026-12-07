#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""编译 GUI SSH 口令助手 askpass.exe（仅 Windows）。

用途：密码 + 二次验证主机上，让 ssh 通过 SSH_ASKPASS 在独立置顶窗口里询问
密码/验证码，从而认证输入不进入 DSH 终端，终端控制权保留在 agent 手里。

用法:
  python askpass_setup.py                 # 输出到 %LOCALAPPDATA%\\dsh\\ssh-askpass\\askpass.exe
  python askpass_setup.py --out PATH      # 自定义输出路径

依赖：Windows 自带的 .NET Framework csc.exe（无需安装 SDK）。
只用标准库。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "askpass_gui.cs"


def find_csc() -> Path | None:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for ver in ("v4.0.30319", "v2.0.50727"):
        for arch in ("Framework64", "Framework"):
            candidate = windir / "Microsoft.NET" / arch / ver / "csc.exe"
            if candidate.is_file():
                return candidate
    return None


def default_output() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "dsh" / "ssh-askpass" / "askpass.exe"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="编译 SSH GUI 口令助手 askpass.exe")
    parser.add_argument("--out", default=None, help="输出路径（默认 %%LOCALAPPDATA%%\\dsh\\ssh-askpass\\askpass.exe）")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    if os.name != "nt":
        print("本脚本仅用于 Windows", file=sys.stderr)
        return 1
    if not SOURCE.is_file():
        print(f"缺少源码: {SOURCE}", file=sys.stderr)
        return 1
    csc = find_csc()
    if csc is None:
        print("未找到 .NET Framework 的 csc.exe，无法编译 askpass 助手", file=sys.stderr)
        return 1

    out = Path(args.out) if args.out else default_output()
    out.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(csc), "/nologo", "/target:winexe", f"/out:{out}",
        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", str(SOURCE),
    ]
    proc = subprocess.run(command, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out.is_file():
        print(proc.stdout or "", file=sys.stderr)
        print(proc.stderr or "", file=sys.stderr)
        print("编译失败", file=sys.stderr)
        return 1

    print(f"已编译: {out}")
    print("在 DSH 终端里这样用（PowerShell）：")
    print(f'  $env:SSH_ASKPASS = "{out}"')
    print('  $env:SSH_ASKPASS_REQUIRE = "force"')
    print("  ssh <别名>")
    keepalive = HERE / "keepalive_ssh.ps1"
    print("或直接用侧边栏常驻会话脚本（-Askpass 会自动设置上述环境变量；")
    print("侧边栏是 Windows PowerShell 5.1，需用 pwsh -File 调用）：")
    print(f'  pwsh -NoProfile -ExecutionPolicy Bypass -File "{keepalive}" -HostName <别名> -Askpass')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
