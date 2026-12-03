#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ssh_run.py 的单元测试（纯本地，不建立任何 SSH 连接）。

运行:
  cd ~/.dsh/skills/ssh-remote-ops
  python -m unittest discover -s scripts -p "test_*.py"
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ssh_run  # noqa: E402


def run_capture(argv: list[str]) -> tuple[int, str, str]:
    """运行 main() 并捕获 (退出码, stdout, stderr)；用于不实际执行 ssh 的用例。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ssh_run.main(argv)
    return code, out.getvalue(), err.getvalue()


class ListHostsTest(unittest.TestCase):
    def test_parses_aliases_and_skips_wildcards(self) -> None:
        content = (
            "# comment\n"
            "Host alpha beta\n"
            "    HostName example.com\n"
            "Host *.internal !banned\n"
            "Host=legacy\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            config.write_text(content, encoding="utf-8")
            self.assertEqual(ssh_run.list_hosts(config), ["alpha", "beta", "legacy"])

    def test_strips_inline_comments(self) -> None:
        content = (
            "Host foo # 行尾注释\n"
            "Host bar # 注释里写 Host hidden\n"
            "Host # 只有注释\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            config.write_text(content, encoding="utf-8")
            self.assertEqual(ssh_run.list_hosts(config), ["foo", "bar"])

    def test_quoted_hash_is_not_treated_as_comment(self) -> None:
        stripped = ssh_run._strip_inline_comment('Host "a # b" # note')
        self.assertIn('"a # b"', stripped)
        self.assertNotIn("note", stripped)

    def test_missing_config_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ssh_run.list_hosts(Path(tmp) / "nope"), [])


class BuildSshArgvTest(unittest.TestCase):
    def test_quotes_remote_argv_safely(self) -> None:
        original = ["printf", "%s\n", "a b", "$HOME", "it's"]
        argv = ssh_run.build_ssh_argv("host", original)
        self.assertEqual(argv[0], ssh_run.SSH)
        self.assertEqual(argv[-2], "host")
        self.assertEqual(argv[-1], shlex.join(original))
        # 远端收到的字符串经 shell 解析后必须还原成原始 argv
        self.assertEqual(shlex.split(argv[-1]), original)
        self.assertIn("'a b'", argv[-1])
        self.assertIn("'$HOME'", argv[-1])

    def test_accepts_raw_remote_string(self) -> None:
        argv = ssh_run.build_ssh_argv("host", "hostname; whoami")
        self.assertEqual(argv[-1], "hostname; whoami")

    def test_tty_flags(self) -> None:
        self.assertIn("-T", ssh_run.build_ssh_argv("host", ["true"]))
        self.assertIn("-tt", ssh_run.build_ssh_argv("host", ["true"], tty=True))

    def test_connect_timeout_option(self) -> None:
        argv = ssh_run.build_ssh_argv("host", ["true"], connect_timeout=3)
        self.assertIn("ConnectTimeout=3", argv)

    def test_batch_mode_and_hostkey_policy(self) -> None:
        argv = ssh_run.build_ssh_argv("host", ["true"])
        self.assertIn("BatchMode=yes", argv)
        self.assertIn("StrictHostKeyChecking=accept-new", argv)


class ClassifyTest(unittest.TestCase):
    def test_key_ok(self) -> None:
        self.assertEqual(ssh_run.classify(0, "SSH_PROBE_OK\nbox\nuser\n", ""), "key_ok")

    def test_needs_interactive(self) -> None:
        stderr = ("user@host: Permission denied "
                  "(publickey,password,keyboard-interactive).")
        self.assertEqual(ssh_run.classify(255, "", stderr), "needs_interactive")

    def test_publickey_only_rejected(self) -> None:
        stderr = "user@host: Permission denied (publickey)."
        self.assertEqual(ssh_run.classify(255, "", stderr), "publickey_rejected")

    def test_missing_identity(self) -> None:
        stderr = ("no such identity: C:\\Users\\x/.ssh/hfeshell: No such file or directory\n"
                  "user@host: Permission denied (publickey,password,keyboard-interactive).")
        self.assertEqual(ssh_run.classify(255, "", stderr), "missing_identity")

    def test_hostkey(self) -> None:
        stderr = "Host key verification failed."
        self.assertEqual(ssh_run.classify(255, "", stderr), "hostkey")

    def test_dns(self) -> None:
        stderr = "ssh: Could not resolve hostname nope: Name or service not known"
        self.assertEqual(ssh_run.classify(255, "", stderr), "dns")

    def test_timeout(self) -> None:
        self.assertEqual(ssh_run.classify(124, "", ""), "timeout")

    def test_no_route_to_host_is_network(self) -> None:
        stderr = "ssh: connect to host 10.0.0.1 port 22: No route to host"
        self.assertEqual(ssh_run.classify(255, "", stderr), "network")

    def test_unknown_probe(self) -> None:
        self.assertEqual(ssh_run.classify(0, "bashrc noise\n", ""), "unknown_probe")


class FailureHintTest(unittest.TestCase):
    def test_prefers_missing_identity_over_permission_denied(self) -> None:
        stderr = ("no such identity: /home/u/.ssh/k: No such file\n"
                  "u@h: Permission denied (publickey,password).")
        hint = ssh_run.failure_hint(stderr)
        self.assertIn("IdentityFile", hint)

    def test_permission_denied_mentions_track_b(self) -> None:
        hint = ssh_run.failure_hint("u@h: Permission denied (password,keyboard-interactive).")
        self.assertIn("Track B", hint)

    def test_too_many_authentication_failures_hint(self) -> None:
        hint = ssh_run.failure_hint(
            "Received disconnect from h: 2: Too many authentication failures")
        self.assertIn("authorized_keys", hint)

    def test_unknown_fallback(self) -> None:
        self.assertIn("ssh -vv", ssh_run.failure_hint("something odd"))


class BoundedTest(unittest.TestCase):
    def test_tail_keeps_last_lines(self) -> None:
        text = "\n".join(f"line{i}" for i in range(5))
        shown, omitted = ssh_run.bounded(text, tail=2)
        self.assertEqual(shown, "line3\nline4")
        self.assertEqual(omitted, 3)

    def test_full_keeps_everything(self) -> None:
        text = "\n".join(f"line{i}" for i in range(5))
        shown, omitted = ssh_run.bounded(text, tail=2, full=True)
        self.assertEqual(shown, text)
        self.assertEqual(omitted, 0)

    def test_short_text_unchanged(self) -> None:
        shown, omitted = ssh_run.bounded("a\nb", tail=10)
        self.assertEqual((shown, omitted), ("a\nb", 0))


class ExecuteTest(unittest.TestCase):
    def test_timeout_returns_124(self) -> None:
        code = [sys.executable, "-c", "import time; time.sleep(5)"]
        started = time.monotonic()
        _, _, exit_code, elapsed = ssh_run.execute(
            code, timeout=0.2, stdin_file=None, inherit_stdin=False)
        self.assertEqual(exit_code, 124)
        self.assertLess(time.monotonic() - started, 4.0)
        self.assertLess(elapsed, 4.0)

    def test_exit_code_propagates(self) -> None:
        code = [sys.executable, "-c", "raise SystemExit(7)"]
        _, _, exit_code, _ = ssh_run.execute(
            code, timeout=10, stdin_file=None, inherit_stdin=False)
        self.assertEqual(exit_code, 7)


class WriteLogTest(unittest.TestCase):
    def test_writes_full_output_with_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "run.log"
            ssh_run.write_log(path, ["ssh", "h", "cmd"], b"out", b"err", 3, 1.25)
            data = path.read_text(encoding="utf-8")
            self.assertIn("--- stdout ---", data)
            self.assertIn("out", data)
            self.assertIn("--- stderr ---", data)
            self.assertIn("exit=3", data)


class MainDryRunTest(unittest.TestCase):
    def test_dry_run_prints_quoted_command(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = ssh_run.main(["run", "myhost", "--dry-run", "--",
                                 "echo", "a b"])
        self.assertEqual(code, 0)
        printed = buffer.getvalue().strip()
        self.assertIn("myhost", printed)
        self.assertIn("'a b'", printed)

    def test_timeout_prints_hint(self) -> None:
        original = ssh_run.execute
        ssh_run.execute = lambda *a, **k: (b"", b"", 124, 0.1)
        try:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ssh_run.main(["run", "myhost", "--", "sleep", "5"])
        finally:
            ssh_run.execute = original
        self.assertEqual(code, 124)
        self.assertIn("超时", err.getvalue())


LOCALIZED_ENCODINGS = ("utf-8", "gbk")


def _decode_forced_gbk(data: bytes) -> str:
    """按“中文 Windows”的码页解码：测试固定制造 GBK 编码的 OpenSSH 本地化输出。

    生产代码按系统 ANSI 码页（mbcs）解码；CI 是英文 Windows（cp1252），
    默认路径会把 GBK 字节解成乱码，因此测试显式收窄解码列表，避免依赖运行机器的码页。
    """
    with mock.patch.object(ssh_run, "_TEXT_ENCODINGS", LOCALIZED_ENCODINGS):
        return ssh_run._decode(data)


class DecodeTest(unittest.TestCase):
    def test_plain_utf8_is_unchanged(self) -> None:
        self.assertEqual(ssh_run._decode("远端中文错误".encode("utf-8")), "远端中文错误")

    def test_ascii_octal_escapes_are_not_rewritten(self) -> None:
        raw = b"code \\123\\124\\125\\126"
        self.assertEqual(ssh_run._decode(raw), raw.decode("ascii"))

    def test_octal_unescape_restores_gbk_bytes(self) -> None:
        raw = (b"ssh: Could not resolve hostname x: "
               b"\\262\\273\\326\\252\\265\\300\\325\\342\\321\\371\\265\\304\\326\\367\\273\\372\\241\\243 \r\n")
        self.assertEqual(ssh_run._unescape_octal(raw),
                         b"ssh: Could not resolve hostname x: "
                         + "不知道这样的主机。".encode("gbk") + b" \r\n")

    @unittest.skipUnless(os.name == "nt", "Windows OpenSSH 的本地化转义格式")
    def test_windows_localized_escapes_are_restored(self) -> None:
        raw = (b"ssh: Could not resolve hostname x: "
               b"\\262\\273\\326\\252\\265\\300\\325\\342\\321\\371\\265\\304\\326\\367\\273\\372\\241\\243 \r\n")
        self.assertIn("不知道这样的主机。", _decode_forced_gbk(raw))


class CheckCommandTest(unittest.TestCase):
    def test_hostname_and_user_parsed_after_probe_marker(self) -> None:
        def fake_execute(*_args: object, **_kwargs: object) -> tuple[bytes, bytes, int, float]:
            return b"Welcome to the lab\nSSH_PROBE_OK\nbox01\nuser\n", b"", 0, 0.1

        buffer = io.StringIO()
        with mock.patch.object(ssh_run, "execute", fake_execute), \
                contextlib.redirect_stdout(buffer):
            code = ssh_run.main(["check", "box01"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue().splitlines()[0])
        self.assertEqual(payload["status"], "key_ok")
        self.assertEqual(payload["hostname"], "box01")
        self.assertEqual(payload["user"], "user")

    @unittest.skipUnless(os.name == "nt", "Windows OpenSSH 的本地化转义格式")
    def test_localized_stderr_tail_is_readable(self) -> None:
        raw_err = (b"ssh: Could not resolve hostname x: "
                   b"\\262\\273\\326\\252\\265\\300\\325\\342\\321\\371\\265\\304\\326\\367\\273\\372\\241\\243 \r\n")

        def fake_execute(*_args: object, **_kwargs: object) -> tuple[bytes, bytes, int, float]:
            return b"", raw_err, 255, 0.1

        buffer = io.StringIO()
        with mock.patch.object(ssh_run, "execute", fake_execute), \
                mock.patch.object(ssh_run, "_TEXT_ENCODINGS", LOCALIZED_ENCODINGS), \
                contextlib.redirect_stdout(buffer):
            code = ssh_run.main(["check", "x"])
        self.assertEqual(code, 1)
        payload = json.loads(buffer.getvalue().splitlines()[0])
        self.assertIn("不知道这样的主机。", payload["stderr_tail"])

    def test_missing_ssh_executable_returns_2(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=FileNotFoundError("ssh not found")):
            code, out, err = run_capture(["check", "box01"])
        self.assertEqual(code, 2)
        self.assertIn("无法启动 ssh", err)
        self.assertEqual(out, "")


class RunArgumentTest(unittest.TestCase):
    def test_missing_stdin_file_reports_error(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = ssh_run.main(["run", "host", "--stdin-file", "definitely-missing.csv",
                                 "--", "cat"])
        self.assertEqual(code, 2)
        self.assertIn("--stdin-file", err.getvalue())

    def test_tail_must_be_positive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--tail", "0", "--", "true"])

    def test_timeout_must_be_positive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--timeout", "0", "--", "true"])

    def test_stdin_flags_are_mutually_exclusive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--stdin", "--stdin-file", "x", "--", "cat"])


class HostValidationTest(unittest.TestCase):
    def test_run_rejects_host_starting_with_dash(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=AssertionError("不应执行 ssh")):
            code, out, err = run_capture(
                ["run", "--dry-run", "--", "-oProxyCommand=calc.exe", "hostname"])
        self.assertEqual(code, 2)
        self.assertIn("不能以", err)
        self.assertEqual(out, "")

    def test_check_rejects_host_starting_with_dash(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=AssertionError("不应执行 ssh")):
            code, out, err = run_capture(["check", "--", "-oProxyCommand=calc.exe"])
        self.assertEqual(code, 2)
        self.assertIn("不能以", err)
        self.assertEqual(out, "")


class ExecuteStdinTest(unittest.TestCase):
    def test_stdin_file_is_piped(self) -> None:
        code = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.txt"
            path.write_text("hello", encoding="utf-8")
            out, _, exit_code, _ = ssh_run.execute(
                code, timeout=10, stdin_file=str(path), inherit_stdin=False)
        self.assertEqual(exit_code, 0)
        self.assertEqual(out, b"hello")


if __name__ == "__main__":
    unittest.main()
