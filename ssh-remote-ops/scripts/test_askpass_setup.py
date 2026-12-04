#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""askpass_setup.py 的单元测试（纯本地；仅在 Windows 上真正编译时会调用 csc.exe）。

运行:
  cd ~/.dsh/skills/ssh-remote-ops
  python -m unittest discover -s scripts -p "test_*.py"
"""

from __future__ import annotations

import contextlib
import io
import os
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
    def test_uses_localappdata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "localappdata"
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(base)}):
                expected = base / "dsh" / "ssh-askpass" / "askpass.exe"
                self.assertEqual(askpass_setup.default_output(), expected)


class MainErrorTest(unittest.TestCase):
    def test_non_windows_returns_1(self) -> None:
        with mock.patch.object(askpass_setup.os, "name", "posix"):
            code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("仅用于 Windows", err)

    @unittest.skipUnless(os.name == "nt", "仅 Windows 会走到后续检查")
    def test_missing_source_returns_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(askpass_setup, "SOURCE", Path(tmp) / "missing.cs"):
                code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("缺少源码", err)

    @unittest.skipUnless(os.name == "nt", "仅 Windows 会走到后续检查")
    def test_missing_csc_returns_1(self) -> None:
        with mock.patch.object(askpass_setup, "find_csc", return_value=None):
            code, _, err = run_capture([])
        self.assertEqual(code, 1)
        self.assertIn("csc.exe", err)


@unittest.skipUnless(os.name == "nt", "askpass.exe 只在 Windows 上编译")
class CompileTest(unittest.TestCase):
    def test_compiles_gui_source(self) -> None:
        if askpass_setup.find_csc() is None:
            self.skipTest("本机没有 .NET Framework csc.exe")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "askpass.exe"
            code, stdout, stderr = run_capture(["--out", str(out)])
            self.assertEqual(code, 0, msg=f"stdout={stdout}\nstderr={stderr}")
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
