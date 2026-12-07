#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""keepalive_ssh.ps1 的语法/参数测试（仅本机 PowerShell，不建立连接）。

运行:
  cd ~/.dsh/skills/ssh-remote-ops
  python -m unittest discover -s scripts -p "test_*.py"
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "keepalive_ssh.ps1"
PWSH = shutil.which("pwsh")


def _decode(data: bytes) -> str:
    """解码 pwsh 子进程输出：优先 UTF-8，回退系统 ANSI 码页（中文 Windows）。"""
    for encoding in ("utf-8", "mbcs"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _fake_ssh_env(tmp: str) -> dict[str, str]:
    """PATH 前置一个立即 exit 255 的假 ssh（ssh.cmd）；返回子进程环境。"""
    Path(tmp, "ssh.cmd").write_text("@echo off\r\nexit /b 255\r\n", encoding="ascii")
    env = dict(os.environ)
    env["PATH"] = tmp + os.pathsep + env.get("PATH", "")
    return env


@unittest.skipUnless(os.name == "nt" and PWSH, "需要 Windows + PowerShell 7（pwsh）")
class KeepaliveScriptTest(unittest.TestCase):
    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        assert PWSH is not None
        return subprocess.run(
            [PWSH, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(SCRIPT), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90, check=False)

    def test_dry_run_prints_key_host_command(self) -> None:
        proc = self.run_script("-HostName", "example", "-DryRun")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("BatchMode=yes", proc.stdout)
        self.assertIn("ServerAliveInterval=15", proc.stdout)
        self.assertIn("example", proc.stdout)
        # 远端启动命令应包含 tmux/screen 自动回退
        self.assertIn("tmux", proc.stdout)
        self.assertIn("screen", proc.stdout)

    def test_dry_run_askpass_skips_batch_mode(self) -> None:
        proc = self.run_script("-HostName", "example", "-Askpass", "-DryRun")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("BatchMode=yes", proc.stdout)

    def test_dry_run_does_not_connect(self) -> None:
        # -DryRun 必须在使用任何凭据/建立连接之前返回
        proc = self.run_script("-HostName", "example", "-WaitHealthy", "-DryRun")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DryRun", proc.stdout)

    def test_dry_run_uses_custom_session(self) -> None:
        proc = self.run_script("-HostName", "example", "-Session", "myjob", "-DryRun")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("myjob", proc.stdout)

    def test_askpass_with_waithealthy_is_rejected(self) -> None:
        # check 是密钥探测，密码主机永远无法判定健康窗口：参数冲突应在连接前拒绝
        proc = self.run_script("-HostName", "example", "-Askpass", "-WaitHealthy", "-DryRun")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("不能同用", proc.stdout + proc.stderr)

    def test_rejects_bad_session_name(self) -> None:
        proc = self.run_script("-HostName", "example", "-Session", "bad name", "-DryRun")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "")


@unittest.skipUnless(os.name == "nt" and PWSH, "需要 Windows + PowerShell 7（pwsh）")
class KeepaliveBackoffTest(unittest.TestCase):
    """用假 ssh（立即 exit 255）验证连续失败后的指数退避，不建立真实连接。"""

    def test_consecutive_failures_back_off(self) -> None:
        assert PWSH is not None
        with tempfile.TemporaryDirectory() as tmp:
            env = _fake_ssh_env(tmp)
            proc = subprocess.Popen(
                [PWSH, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(SCRIPT), "-HostName", "fakehost", "-RetrySeconds", "1"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
            try:
                time.sleep(8)  # 第 1 次失败起按 1→1→2→4 s 重试，足够跑出前 4 次
            finally:
                proc.terminate()
                raw, _ = proc.communicate(timeout=20)
        text = _decode(raw)
        self.assertIn("连续失败 2 次", text)
        self.assertIn("2s 后重连", text)  # 第 3 次连续失败：1 s × 2^1
        self.assertIn("4s 后重连", text)  # 第 4 次连续失败：1 s × 2^2


@unittest.skipUnless(os.name == "nt" and PWSH, "需要 Windows + PowerShell 7（pwsh）")
class KeepaliveWaitHealthyBackoffTest(unittest.TestCase):
    """-WaitHealthy 的探测间隔指数退避（假 ssh 让 check 永远失败；不建立连接）。"""

    def test_probe_interval_backs_off(self) -> None:
        assert PWSH is not None
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.Popen(
                [PWSH, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(SCRIPT), "-HostName", "fakehost", "-WaitHealthy",
                 "-RetrySeconds", "1"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=_fake_ssh_env(tmp))
            try:
                time.sleep(8)  # 探测间隔 1→2→4 s，足够打出前三次重试
            finally:
                proc.terminate()
                raw, _ = proc.communicate(timeout=20)
        text = _decode(raw)
        self.assertIn("1s 后重试", text)
        self.assertIn("2s 后重试", text)
        self.assertIn("4s 后重试", text)
        self.assertNotIn("连接 fakehost", text)  # check 从未健康，不得进入连接阶段


@unittest.skipUnless(os.name == "nt" and PWSH, "需要 Windows + PowerShell 7（pwsh）")
class KeepaliveAskpassStopTest(unittest.TestCase):
    """-Askpass 下连续认证失败达上限即停止（假 ssh 立即 exit 255；不建立连接）。"""

    def test_stops_after_max_auth_failures(self) -> None:
        assert PWSH is not None
        with tempfile.TemporaryDirectory() as tmp:
            env = _fake_ssh_env(tmp)
            # 脚本只检查 askpass.exe 是否存在、不会运行它（ssh 已被替换）
            fake_local = Path(tmp, "localappdata")
            askpass = fake_local / "dsh" / "ssh-askpass" / "askpass.exe"
            askpass.parent.mkdir(parents=True)
            askpass.write_bytes(b"fake")
            env["LOCALAPPDATA"] = str(fake_local)
            proc = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(SCRIPT), "-HostName", "fakehost", "-Askpass",
                 "-MaxAuthFailures", "2", "-RetrySeconds", "1"],
                capture_output=True, timeout=60, check=False, env=env)
        text = _decode(proc.stdout) + _decode(proc.stderr)
        self.assertEqual(proc.returncode, 255, text)
        self.assertIn("连续认证失败 2 次", text)
        self.assertIn("-Askpass", text)  # 打印重跑命令
        self.assertNotIn("第 3 次", text)


if __name__ == "__main__":
    unittest.main()
