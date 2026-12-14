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
import re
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
    def test_timeout_returns_124_and_flag(self) -> None:
        code = [sys.executable, "-c", "import time; time.sleep(5)"]
        started = time.monotonic()
        result = ssh_run.execute(code, timeout=0.2, stdin_file=None, inherit_stdin=False)
        self.assertEqual(result.exit_code, 124)
        self.assertTrue(result.timed_out)
        self.assertLess(time.monotonic() - started, 4.0)
        self.assertLess(result.elapsed, 4.0)

    def test_exit_code_propagates(self) -> None:
        code = [sys.executable, "-c", "raise SystemExit(7)"]
        result = ssh_run.execute(code, timeout=10, stdin_file=None, inherit_stdin=False)
        self.assertEqual(result.exit_code, 7)
        self.assertFalse(result.timed_out)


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
        ssh_run.execute = lambda *a, **k: ssh_run.ExecutionResult(
            b"", b"", 124, 0.1, timed_out=True)
        try:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ssh_run.main(["run", "myhost", "--", "sleep", "5"])
        finally:
            ssh_run.execute = original
        self.assertEqual(code, 124)
        self.assertIn("超时", err.getvalue())


class RunCommandTest(unittest.TestCase):
    """cmd_run 的输出治理与本地错误分支（execute 全部 mock，不建立连接）。"""

    def _run(self, result: ssh_run.ExecutionResult, argv: list[str]) -> tuple[int, str, str]:
        with mock.patch.object(ssh_run, "execute", return_value=result):
            return run_capture(argv)

    def test_success_prints_bounded_output_and_summary(self) -> None:
        result = ssh_run.ExecutionResult(b"line1\nline2\nline3\n", b"warn\n", 0, 0.12)
        code, out, err = self._run(result, ["run", "h", "--tail", "2", "--", "echo", "x"])
        self.assertEqual(code, 0)
        self.assertIn("[stderr]\nwarn", out)
        self.assertNotIn("line1", out)
        self.assertIn("已省略前", out)
        self.assertIn("host=h exit=0 elapsed=0.12s", out)
        self.assertEqual(err, "")

    def test_full_prints_everything(self) -> None:
        result = ssh_run.ExecutionResult(b"a\nb\nc\n", b"", 0, 0.01)
        code, out, _ = self._run(result, ["run", "h", "--full", "--", "echo", "x"])
        self.assertEqual(code, 0)
        self.assertIn("a\nb\nc", out)

    def test_log_writes_complete_output(self) -> None:
        result = ssh_run.ExecutionResult(b"out-line\n", b"err-line\n", 3, 0.5)
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "sub" / "run.log"
            code, out, _ = self._run(
                result, ["run", "h", "--log", str(log), "--", "echo", "x"])
            data = log.read_text(encoding="utf-8")
        self.assertEqual(code, 3)
        self.assertIn(f"日志: {log}", out)
        self.assertIn("out-line", data)
        self.assertIn("err-line", data)
        self.assertIn("exit=3", data)

    def test_remote_exit_124_gets_no_local_timeout_hint(self) -> None:
        # 远端命令自身可返回 124（如远端 GNU timeout），不应误报本地超时
        result = ssh_run.ExecutionResult(b"", b"", 124, 0.2, timed_out=False)
        code, _, err = self._run(result, ["run", "h", "--", "timeout", "1", "sleep", "9"])
        self.assertEqual(code, 124)
        self.assertNotIn("本地超时", err)

    def test_overflow_timeout_returns_2(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=OverflowError("timestamp out of range")):
            code, out, err = run_capture(["run", "h", "--", "true"])
        self.assertEqual(code, 2)
        self.assertIn("参数无效", err)
        self.assertEqual(out, "")


class ArgumentValidationTest(unittest.TestCase):
    def _expect_argparse_error(self, argv: list[str]) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            ssh_run.main(argv)
        self.assertEqual(cm.exception.code, 2)

    def test_timeout_rejects_inf(self) -> None:
        self._expect_argparse_error(["run", "h", "--timeout", "inf", "--", "true"])

    def test_timeout_rejects_nan(self) -> None:
        self._expect_argparse_error(["run", "h", "--timeout", "nan", "--", "true"])

    def test_connect_timeout_rejects_negative(self) -> None:
        self._expect_argparse_error(["check", "h", "--connect-timeout", "-1"])
        self._expect_argparse_error(["run", "h", "--connect-timeout", "-1", "--", "true"])

    def test_connect_timeout_allows_zero(self) -> None:
        # OpenSSH 的 ConnectTimeout=0 表示使用默认超时
        args = ssh_run.build_parser().parse_args(["check", "h", "--connect-timeout", "0"])
        self.assertEqual(args.connect_timeout, 0)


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
        def fake_execute(*_args: object, **_kwargs: object) -> ssh_run.ExecutionResult:
            return ssh_run.ExecutionResult(
                b"Welcome to the lab\nSSH_PROBE_OK\nbox01\nalice\n", b"", 0, 0.1)

        buffer = io.StringIO()
        with mock.patch.object(ssh_run, "execute", fake_execute), \
                contextlib.redirect_stdout(buffer):
            code = ssh_run.main(["check", "box01"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue().splitlines()[0])
        self.assertEqual(payload["status"], "key_ok")
        self.assertEqual(payload["hostname"], "box01")
        self.assertEqual(payload["user"], "alice")

    @unittest.skipUnless(os.name == "nt", "Windows OpenSSH 的本地化转义格式")
    def test_localized_stderr_tail_is_readable(self) -> None:
        raw_err = (b"ssh: Could not resolve hostname x: "
                   b"\\262\\273\\326\\252\\265\\300\\325\\342\\321\\371\\265\\304\\326\\367\\273\\372\\241\\243 \r\n")

        def fake_execute(*_args: object, **_kwargs: object) -> ssh_run.ExecutionResult:
            return ssh_run.ExecutionResult(b"", raw_err, 255, 0.1)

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

    def test_overflow_connect_timeout_returns_2(self) -> None:
        # --connect-timeout 极大时本地超时超出平台时间表示范围，应按本地错误返回 2，不抛 traceback
        with mock.patch.object(ssh_run, "execute",
                               side_effect=OverflowError("timestamp out of range")):
            code, out, err = run_capture(["check", "box01"])
        self.assertEqual(code, 2)
        self.assertIn("参数无效", err)
        self.assertEqual(out, "")

    def test_timeout_without_stderr_points_to_fault_window(self) -> None:
        # 会话建立阻塞的故障窗口：本地超时且 ssh 无 stderr，应指向 SKILL.md §2.3
        result = ssh_run.ExecutionResult(b"", b"", 124, 20.0, timed_out=True)
        with mock.patch.object(ssh_run, "execute", return_value=result):
            code, out, _ = run_capture(["check", "box01"])
        self.assertEqual(code, 1)
        self.assertIn('"status": "timeout"', out)
        self.assertIn("会话建立阻塞", out)

    def test_timeout_with_stderr_does_not_claim_fault_window(self) -> None:
        result = ssh_run.ExecutionResult(
            b"", b"ssh: connect to host box01 port 22: Connection timed out\n",
            124, 20.0, timed_out=True)
        with mock.patch.object(ssh_run, "execute", return_value=result):
            code, out, _ = run_capture(["check", "box01"])
        self.assertEqual(code, 1)
        self.assertNotIn("会话建立阻塞", out)


class RunArgumentTest(unittest.TestCase):
    def test_missing_stdin_file_reports_error_without_connecting(self) -> None:
        # 缺文件应在启动 ssh 之前就报本地错误，消息明确指向 --stdin-file
        with mock.patch.object(ssh_run, "execute",
                               side_effect=AssertionError("不应执行 ssh")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = ssh_run.main(["run", "host", "--stdin-file", "definitely-missing.csv",
                                     "--", "cat"])
        self.assertEqual(code, 2)
        self.assertIn("--stdin-file", err.getvalue())

    def test_missing_ssh_executable_reports_executor_error(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=FileNotFoundError("ssh not found")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = ssh_run.main(["run", "host", "--", "true"])
        self.assertEqual(code, 2)
        self.assertIn("执行 ssh 失败", err.getvalue())

    def test_tail_must_be_positive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--tail", "0", "--", "true"])

    def test_timeout_must_be_positive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--timeout", "0", "--", "true"])

    def test_stdin_flags_are_mutually_exclusive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ssh_run.main(["run", "host", "--stdin", "--stdin-file", "x", "--", "cat"])


class RemoteSeparatorTest(unittest.TestCase):
    """`run HOST [选项] -- 远端命令` 必须在 Python 3.11～3.14 下解析一致。

    Python ≤3.11 的 argparse 在子解析器里不消费 `--`（报 unrecognized arguments），且会吞掉远端
    命令里的 `--`；main() 在进入 argparse 前手动切分（Mac 运行报告 Issue 1，2026-12-08 实测
    3.11.16 复现，3.12.14 起正常）。
    """

    def _run(self, argv: list[str]) -> tuple[int, str, str, str | None]:
        rec: dict[str, str] = {}

        def fake_execute(a: list[str], **_k: object) -> ssh_run.ExecutionResult:
            rec["cmd"] = a[-1]
            return ssh_run.ExecutionResult(b"", b"", 0, 0.01)

        with mock.patch.object(ssh_run, "execute", fake_execute):
            code, out, err = run_capture(argv)
        return code, out, err, rec.get("cmd")

    def test_split_only_touches_run_and_first_separator(self) -> None:
        self.assertEqual(ssh_run.split_remote(["run", "h", "--tail", "5", "--", "git", "--", "log"]),
                         (["run", "h", "--tail", "5"], ["git", "--", "log"]))
        self.assertEqual(ssh_run.split_remote(["run", "h", "echo", "legacy"]),
                         (["run", "h", "echo", "legacy"], []))
        self.assertEqual(ssh_run.split_remote(["check", "h"]), (["check", "h"], []))

    def test_options_before_separator_still_apply(self) -> None:
        code, out, err, _cmd = self._run(["run", "h", "--dry-run", "--", "echo", "a b"])
        self.assertEqual(code, 0)
        self.assertIn(" -T h ", out)
        self.assertIn("'a b'", out)  # 含空格的单个远端参数被引用
        self.assertNotIn("--dry-run", out)  # 选项在 -- 之前，已被消费，不会漏进远端命令
        self.assertEqual(err, "")

    def test_remote_may_contain_separator(self) -> None:
        code, _out, _err, cmd = self._run(["run", "h", "--", "git", "--", "log"])
        self.assertEqual(code, 0)
        self.assertEqual(cmd, "git -- log")

    def test_options_after_separator_are_remote_args(self) -> None:
        code, _out, _err, cmd = self._run(["run", "h", "--", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertEqual(cmd, "--dry-run")  # 真的执行了 ssh（execute 被调），说明没被当成选项

    def test_legacy_form_without_separator_still_works(self) -> None:
        code, _out, _err, cmd = self._run(["run", "h", "echo", "legacy"])
        self.assertEqual(code, 0)
        self.assertEqual(cmd, "echo legacy")

    def test_legacy_remote_prefix_before_separator_is_kept(self) -> None:
        # 旧式写法（没有开头 --）里远端参数含独立 -- 时，argparse 已收到的前缀不能丢。
        code, _out, _err, cmd = self._run(["run", "h", "echo", "--", "hi"])
        self.assertEqual(code, 0)
        self.assertEqual(cmd, "echo hi")
        # 作为分隔符的 -- 由 argparse 消费（与 3.12+ 原生一致）；-- 之前的 timeout 5 与后续参数都要在。
        code, _out, _err, cmd = self._run(["run", "h", "timeout", "5", "--", "sleep", "1"])
        self.assertEqual(code, 0)
        self.assertEqual(cmd, "timeout 5 sleep 1")

    def test_empty_remote_after_separator_is_local_error(self) -> None:
        code, out, err, cmd = self._run(["run", "h", "--"])
        self.assertEqual(code, 2)
        self.assertIn("缺少远端命令", err)
        self.assertIsNone(cmd)
        self.assertEqual(out, "")


class HostValidationTest(unittest.TestCase):
    def test_run_rejects_host_starting_with_dash(self) -> None:
        # `--` 之后一律是远端命令：`run --dry-run -- -oProxyCommand=… hostname` 其实缺 host，
        # 由 argparse 以退出码 2 拒绝（2026-12-08 起 main() 先切分 `--`，各 Python 版本一致）；无论如何不能执行 ssh
        with mock.patch.object(ssh_run, "execute",
                               side_effect=AssertionError("不应执行 ssh")):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                ssh_run.main(["run", "--dry-run", "--", "-oProxyCommand=calc.exe", "hostname"])
        self.assertEqual(cm.exception.code, 2)
        # 直接调用 cmd_run 的调用方仍有 validate_host 兜底
        with self.assertRaises(ValueError):
            ssh_run.validate_host("-oProxyCommand=calc.exe")

    def test_check_rejects_host_starting_with_dash(self) -> None:
        with mock.patch.object(ssh_run, "execute",
                               side_effect=AssertionError("不应执行 ssh")):
            code, out, err = run_capture(["check", "--", "-oProxyCommand=calc.exe"])
        self.assertEqual(code, 2)
        self.assertIn("不能以", err)
        self.assertEqual(out, "")


class HostsCommandTest(unittest.TestCase):
    def test_lists_aliases_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            config.write_text("Host alpha\nHost=beta\nHost *.wild\n", encoding="utf-8")
            with mock.patch.object(ssh_run, "ssh_config_path", return_value=config):
                code, out, err = run_capture(["hosts"])
        self.assertEqual(code, 0)
        self.assertIn("alpha", out)
        self.assertIn("beta", out)
        self.assertNotIn("wild", out)
        self.assertEqual(err, "")

    def test_missing_config_prints_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(ssh_run, "ssh_config_path",
                                   return_value=Path(tmp) / "nope"):
                code, out, _ = run_capture(["hosts"])
        self.assertEqual(code, 0)
        self.assertIn("没有可用的 Host 别名", out)


class DocumentConsistencyTest(unittest.TestCase):
    """SKILL.md 与 ssh_run.py 的关键契约必须同步（防止文档-脚本漂移）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_md = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text(
            encoding="utf-8")

    def test_every_classify_status_is_documented(self) -> None:
        for status in ssh_run.STATUS_TEXT:
            self.assertIn(f"`{status}`", self.skill_md,
                          f"SKILL.md 未记录 status={status}")

    def test_ssh_run_options_are_documented(self) -> None:
        for option in ("--log", "--tail", "--full", "--tty", "--stdin-file",
                       "--stdin", "--connect-timeout", "--dry-run", "--timeout"):
            self.assertIn(option, self.skill_md, f"SKILL.md 未记录 {option}")

    def test_run_exit_codes_are_documented(self) -> None:
        self.assertIn("124", self.skill_md)      # 本地超时
        self.assertIn("255", self.skill_md)      # ssh 自身失败
        self.assertIn("本地错误", self.skill_md)  # 本地参数/启动错误（2）

    def test_keepalive_parameters_are_documented(self) -> None:
        script = (Path(__file__).resolve().parent / "keepalive_ssh.py").read_text(
            encoding="utf-8")
        options = set(re.findall(r'add_argument\(\s*"(--[\w-]+)"', script))
        self.assertIn("--askpass", options)  # 正则确实抓到了参数
        for option in sorted(options):
            self.assertIn(option, self.skill_md,
                          f"SKILL.md 未记录 keepalive_ssh.py 的 {option}")


class ExecuteStdinTest(unittest.TestCase):
    def test_stdin_file_is_piped(self) -> None:
        code = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.txt"
            path.write_text("hello", encoding="utf-8")
            result = ssh_run.execute(
                code, timeout=10, stdin_file=str(path), inherit_stdin=False)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout, b"hello")


if __name__ == "__main__":
    unittest.main()
