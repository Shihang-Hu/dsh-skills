#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""askpass_setup.py 的单元测试（纯本地）。

Windows 上会真的调用 csc.exe 编译一次到临时目录；macOS / Linux 分支（安装 askpass_gui.sh）
通过替换 os.name 在任何平台上都测，执行位只在非 Windows 上另有断言。

运行:
  cd ~/.dsh/skills/ssh-remote-ops
  python -m unittest discover -s scripts -p "test_*.py"
"""

from __future__ import annotations

import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import askpass_setup  # noqa: E402


def run_capture(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = askpass_setup.main(argv)
    return code, out.getvalue(), err.getvalue()


class FindCscTest(unittest.TestCase):
    def test_finds_csc_in_fake_windir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csc = Path(tmp) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
            csc.parent.mkdir(parents=True)
            csc.write_bytes(b"fake")
            with mock.patch.dict(os.environ, {"WINDIR": tmp}):
                self.assertEqual(askpass_setup.find_csc(), csc)

    def test_returns_none_without_csc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"WINDIR": tmp}):
                self.assertIsNone(askpass_setup.find_csc())


class DefaultOutputTest(unittest.TestCase):
    """默认安装位置按平台二选一：Windows 是 exe，macOS / Linux 是 sh。"""

    def test_windows_uses_localappdata_exe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "localappdata"
            with mock.patch.object(askpass_setup, "is_windows", return_value=True), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": str(base)}):
                self.assertEqual(askpass_setup.default_output(),
                                 base / "dsh" / "ssh-askpass" / "askpass.exe")

    def test_posix_uses_xdg_data_home_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "xdg"
            with mock.patch.object(askpass_setup, "is_windows", return_value=False), \
                    mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(base)}):
                self.assertEqual(askpass_setup.default_output(),
                                 base / "dsh" / "ssh-askpass" / "askpass.sh")

    def test_posix_defaults_to_home_local_share(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != "XDG_DATA_HOME"}
        with mock.patch.object(askpass_setup, "is_windows", return_value=False), \
                mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(askpass_setup.default_output(),
                             Path.home() / ".local" / "share" / "dsh" / "ssh-askpass" / "askpass.sh")


@unittest.skipUnless(os.name == "nt", "askpass.exe 只在 Windows 上编译")
class WindowsInstallTest(unittest.TestCase):
    def test_missing_source_returns_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(askpass_setup, "SOURCE_CS", Path(tmp) / "missing.cs"):
                code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("缺少源码", err)

    def test_missing_csc_returns_1(self) -> None:
        with mock.patch.object(askpass_setup, "find_csc", return_value=None):
            code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("csc.exe", err)

    def test_compiles_gui_source(self) -> None:
        if askpass_setup.find_csc() is None:
            self.skipTest("本机没有 .NET Framework csc.exe")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "askpass.exe"
            code, stdout, stderr = run_capture(["--out", str(out)])
            self.assertEqual(code, 0, msg=f"stdout={stdout}\nstderr={stderr}")
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 0)
            self.assertIn("--askpass", stdout)  # 提示直接用常驻会话脚本


class PosixInstallTest(unittest.TestCase):
    """macOS / Linux 分支：把 askpass_gui.sh 以 LF 换行、0700 权限写到目标位置。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.data = self.tmp / "xdg"
        for patcher in (mock.patch.object(askpass_setup, "is_windows", return_value=False),
                        mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.data)})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_installs_real_source_to_default_location(self) -> None:
        code, out, err = run_capture([])
        self.assertEqual(code, 0, err)
        target = self.data / "dsh" / "ssh-askpass" / "askpass.sh"
        self.assertEqual(askpass_setup.default_output(), target)
        self.assertEqual(target.read_bytes(),
                         askpass_setup.SOURCE_SH.read_bytes().replace(b"\r\n", b"\n"))
        self.assertIn(str(target), out)
        self.assertIn("--askpass", out)
        self.assertIn("--askpass 会自动找到它", out)  # 默认路径的提示不变
        self.assertNotIn("--askpass-helper", out)
        if os.name != "nt":  # Windows 的 chmod 只管只读位
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o700)

    def test_installs_to_custom_path(self) -> None:
        target = self.tmp / "elsewhere" / "my-askpass"
        code, out, err = run_capture(["--out", str(target)])
        self.assertEqual(code, 0, err)
        self.assertTrue(target.is_file())
        # 自定义路径不会被 --askpass 自动发现，提示必须给出 --askpass-helper 用法。
        self.assertIn(f'--askpass-helper "{target}"', out)
        self.assertNotIn("--askpass 会自动找到它", out)

    def test_normalizes_crlf_and_adds_final_newline(self) -> None:
        source = self.tmp / "crlf.sh"
        with mock.patch.object(askpass_setup, "SOURCE_SH", source):
            for raw in (b"#!/bin/sh\r\necho hi\r\n", b"#!/bin/sh\r\necho hi", b"#!/bin/sh\necho hi"):
                with self.subTest(raw=raw):
                    source.write_bytes(raw)
                    out = self.tmp / "out" / "askpass.sh"
                    askpass_setup.install_posix(out)
                    self.assertEqual(out.read_bytes(), b"#!/bin/sh\necho hi\n")

    def test_missing_source_returns_1(self) -> None:
        with mock.patch.object(askpass_setup, "SOURCE_SH", self.tmp / "missing.sh"):
            code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("缺少源码", err)


if __name__ == "__main__":
    unittest.main()
