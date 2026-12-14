#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""keepalive_ssh.py 的测试：命令行层 + 重连循环逻辑 + Ctrl+C 判定。

纯本地、不建立连接，Windows / macOS / Linux 均运行（不依赖 PowerShell）。

运行:
  cd ~/.dsh/skills/ssh-remote-ops
  python -m unittest discover -s scripts -p "test_*.py"

三层：
  - 命令行层：子进程跑脚本，--dry-run 只打印命令、参数冲突与非法参数在连接前被拒；
  - 循环逻辑层：进程内调 main()，run_ssh / run_check / wait_seconds 全部替换成假的，
    不睡眠、不连接，直接断言退避序列、停止条件与打印出的状态行；
  - Ctrl+C 判定：用真实的短命子进程跑 run_ssh / wait_seconds，模拟中断时刻。
"""
from __future__ import annotations

import contextlib
import io
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import NamedTuple
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import keepalive_ssh  # noqa: E402

SCRIPT = Path(keepalive_ssh.__file__).resolve()


def run_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60, check=False)


class StopLoop(Exception):
    """让 main() 的无限重连循环停下来（只用于测试）。"""


class RunResult(NamedTuple):
    code: int | None  # None = 循环被 StopLoop 结束（脚本本身没有停）
    text: str
    ssh_calls: list[tuple[list[str], dict[str, str]]]  # (argv, 当时环境)
    waits: list[float]  # 假等待逐次收到的秒数
    checks: list[tuple[str, int]]  # 假 check 逐次收到的 (host, connect_timeout)


NO_HELPER = Path(keepalive_ssh.__file__).resolve().parent / "__no_askpass_helper_installed__"


def run_main(*args: str, exits=(255,), lifetimes=(0.0,), check_exits=(1,),
             check_statuses=None, wait_results=None, which="/usr/bin/ssh", env=None,
             helper=None, which_results=None) -> RunResult:
    """进程内跑 main()。

    exits / lifetimes：假 ssh 各次的退出码与本次连接存活秒数（用尽后循环取末值），
    用尽后的下一次假 ssh 抛 StopLoop 结束无限循环；
    check_exits：假 ssh_run.py check 逐次退出码（非 0 = 不健康，用尽后取末值）；
    check_statuses：与 check_exits 对应的 status 序列（缺省：0 → key_ok，其它 → timeout），
    用于验证 --wait-healthy 只对 timeout 继续退避、其它状态立即停止；
    wait_results：假等待逐次返回值（True = 期间收到 Ctrl+C，用尽后取末值）；
    which：假 shutil.which("ssh") 的结果，None = 本机没有 ssh；
    helper：--askpass 时"askpass_setup.py 安装的助手"的假路径（None = 没安装）；
    which_results：--askpass 找助手时，其它名字的假 which 结果（缺省一律找不到），不查真实
    PATH，免得测试机上碰巧装了 ssh-askpass 影响断言。
    """
    calls: list[tuple[list[str], dict[str, str]]] = []
    waits: list[float] = []
    checks: list[tuple[str, int]] = []
    counters = {"ssh": 0, "check": 0, "wait": 0}

    def fake_run_ssh(argv: list[str]) -> tuple[int, bool, float]:
        if counters["ssh"] >= len(exits):
            raise StopLoop
        calls.append((argv, dict(os.environ)))
        index = counters["ssh"]
        counters["ssh"] += 1
        return exits[index], False, lifetimes[min(index, len(lifetimes) - 1)]

    def fake_run_check(host: str, check_timeout: int) -> tuple[int, str]:
        checks.append((host, check_timeout))
        index = counters["check"]
        counters["check"] += 1
        code = check_exits[min(index, len(check_exits) - 1)]
        if check_statuses is None:
            state = "key_ok" if code == 0 else "timeout"
        else:
            state = check_statuses[min(index, len(check_statuses) - 1)]
        return code, state

    def fake_wait(seconds: float) -> bool:
        waits.append(seconds)
        values = wait_results if wait_results is not None else (False,)
        index = counters["wait"]
        counters["wait"] += 1
        return values[min(index, len(values) - 1)]

    real_which = shutil.which

    def fake_which(name: str, *extra: object, **_options: object) -> str | None:
        if name == "ssh":
            return which
        if which_results is not None:
            return which_results.get(name)
        return real_which(name)

    out = io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(out))
        shutil_mock = stack.enter_context(mock.patch.object(keepalive_ssh, "shutil"))
        shutil_mock.which.side_effect = fake_which
        stack.enter_context(mock.patch.object(keepalive_ssh, "run_ssh", side_effect=fake_run_ssh))
        stack.enter_context(mock.patch.object(keepalive_ssh, "run_check", side_effect=fake_run_check))
        stack.enter_context(mock.patch.object(keepalive_ssh, "wait_seconds", side_effect=fake_wait))
        stack.enter_context(mock.patch.object(
            keepalive_ssh, "askpass_helper_path",
            return_value=Path(helper) if helper is not None else NO_HELPER))
        # SSH_ASKPASS 默认清空：测试机若设了它，会抢在"已安装的助手"之前被选中
        stack.enter_context(mock.patch.dict(os.environ, {"SSH_ASKPASS": "", **(env or {})}))
        try:
            code: int | None = keepalive_ssh.main(list(args))
        except StopLoop:
            code = None
    return RunResult(code, out.getvalue(), calls, waits, checks)


class CommandLineTest(unittest.TestCase):
    """子进程跑脚本：--dry-run 与参数校验都在连接 / 凭证之前完成。"""

    def test_dry_run_prints_key_host_command(self) -> None:
        proc = run_script("example", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DryRun", proc.stdout)
        self.assertIn("ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new", proc.stdout)
        self.assertIn("-o ServerAliveInterval=15", proc.stdout)
        self.assertIn("-t example sh -lc ", proc.stdout)
        # 远端启动命令应包含 tmux/screen 自动回退
        self.assertIn("tmux new -A -s dsh", proc.stdout)
        self.assertIn("screen -xRR dsh", proc.stdout)

    def test_dry_run_uses_custom_session(self) -> None:
        proc = run_script("example", "--session", "myjob", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("tmux new -A -s myjob", proc.stdout)
        self.assertNotIn("-s dsh", proc.stdout)

    def test_dry_run_askpass_skips_batch_mode(self) -> None:
        proc = run_script("example", "--askpass", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("BatchMode=yes", proc.stdout)
        self.assertIn("-t example", proc.stdout)

    def test_dry_run_does_not_connect_or_probe(self) -> None:
        proc = run_script("example", "--wait-healthy", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DryRun", proc.stdout)
        self.assertNotIn("等待健康窗口", proc.stdout)

    def test_askpass_with_wait_healthy_is_rejected(self) -> None:
        # check 是密钥探测，密码主机永远无法判定健康窗口：参数冲突应在连接前拒绝
        proc = run_script("example", "--askpass", "--wait-healthy")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("不能同用", proc.stdout + proc.stderr)
        self.assertNotIn("连接 example", proc.stdout)

    def test_askpass_helper_requires_askpass(self) -> None:
        # 点名了助手却没开 --askpass，多半是漏写：在连接前拒绝，而不是默默按密钥主机去连
        proc = run_script("example", "--askpass-helper", "/opt/askpass")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("需要同时加 --askpass", proc.stderr)

    def test_rejects_bad_session_name(self) -> None:
        proc = run_script("example", "--session", "bad name", "--dry-run")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout.strip(), "")
        self.assertIn("会话名", proc.stderr)

    def test_rejects_host_starting_with_dash(self) -> None:
        proc = run_script("-oProxyCommand=evil", "--dry-run")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout.strip(), "")

    def test_rejects_out_of_range_numbers(self) -> None:
        for option in ("--retry-seconds", "--check-timeout", "--max-auth-failures"):
            with self.subTest(option=option):
                proc = run_script("example", option, "-1", "--dry-run")
                self.assertEqual(proc.returncode, 2)


class BackoffTest(unittest.TestCase):
    """连续失败按 2 倍指数退避（上限 max(120, retry)），正常退出后重置。"""

    def test_consecutive_failures_back_off(self) -> None:
        result = run_main("fakehost", "--retry-seconds", "1", exits=(255,) * 4)
        self.assertEqual(result.waits, [1, 1, 2, 4])
        self.assertEqual(len(result.ssh_calls), 4)
        self.assertIn("连接结束 exit=255，1s 后重连", result.text)
        self.assertIn("连续失败 2 次：1s 后重连", result.text)
        self.assertIn("连续失败 3 次：2s 后重连", result.text)
        self.assertIn("连续失败 4 次：4s 后重连", result.text)
        self.assertIn("第 4 次", result.text)
        self.assertEqual(result.text.count("后重连"), 4)  # 每次断开只打一行状态，不重复

    def test_backoff_is_capped_and_resets_after_success(self) -> None:
        result = run_main("fakehost", exits=(255,) * 8 + (0,) + (255,))
        self.assertEqual(result.waits, [10, 10, 20, 40, 80, 120, 120, 120, 10, 10])

    def test_interrupt_during_countdown_stops(self) -> None:
        result = run_main("fakehost", exits=(255,), wait_results=(True,))
        self.assertEqual(result.code, 130)
        self.assertIn("已 Ctrl+C", result.text)
        self.assertEqual(len(result.ssh_calls), 1)

    def test_ssh_failure_hint_only_for_255(self) -> None:
        result = run_main("fakehost", exits=(1, 1), wait_results=(False, True))
        self.assertEqual(result.code, 130)
        self.assertNotIn("ssh 自身失败", result.text)
        self.assertIn("连接结束 exit=1", result.text)


class WaitHealthyTest(unittest.TestCase):
    """--wait-healthy：先用 check 等健康窗口，探测间隔同样退避；期间 Ctrl+C 即停。"""

    def test_probe_interval_backs_off_and_interrupt_stops(self) -> None:
        result = run_main("fakehost", "--wait-healthy", "--retry-seconds", "1",
                          check_exits=(1, 1, 1), wait_results=(False, False, True))
        self.assertEqual(result.code, 130)
        self.assertEqual(result.waits, [1, 2, 4])
        self.assertEqual(result.checks, [("fakehost", 8)] * 3)
        self.assertIn("check status=timeout", result.text)  # 带出 check 的 status，不只给退出码
        for text in ("1s 后重试", "2s 后重试", "4s 后重试"):
            self.assertIn(text, result.text)
        self.assertNotIn("连接 fakehost", result.text)  # check 从未健康，不得进入连接阶段
        self.assertEqual(result.ssh_calls, [])

    def test_connects_once_healthy(self) -> None:
        result = run_main("fakehost", "--wait-healthy", "--check-timeout", "3", check_exits=(1, 0))
        self.assertIn("健康窗口：开始连接", result.text)
        self.assertEqual(result.checks[:2], [("fakehost", 3)] * 2)  # 一次不健康，一次健康
        self.assertEqual(len(result.ssh_calls), 1)  # 随后进入连接阶段

    def test_non_timeout_statuses_stop_immediately(self) -> None:
        # 只有 timeout 可能是故障窗口；其余状态（含未知）应立即停，不再退避重试。
        statuses = ("hostkey", "publickey_rejected", "needs_interactive",
                    "missing_identity", "dns", "network", "unknown", "unknown_probe")
        for check_status in statuses:
            with self.subTest(status=check_status):
                result = run_main("fakehost", "--wait-healthy", "--retry-seconds", "1",
                                  check_exits=(1,), check_statuses=(check_status,))
                self.assertEqual(result.code, 1)
                self.assertEqual(len(result.checks), 1)
                self.assertEqual(result.waits, [])
                self.assertEqual(result.ssh_calls, [])
                self.assertIn(f"check status={check_status}", result.text)
                self.assertIn("不再重试", result.text)
                self.assertIn("处理（SKILL.md §1 表）", result.text)

    def test_hostkey_stop_prints_remediation_hint(self) -> None:
        result = run_main("fakehost", "--wait-healthy", check_exits=(1,),
                          check_statuses=("hostkey",))
        self.assertEqual(result.code, 1)
        self.assertIn("主机密钥", result.text)

    def test_local_check_error_stops_immediately(self) -> None:
        # 真实 run_check 在 ssh_run.py check 本地错误（exit 2、无 JSON）时给出 unknown。
        result = run_main("fakehost", "--wait-healthy", check_exits=(2,),
                          check_statuses=("unknown",))
        self.assertEqual(result.code, 1)
        self.assertEqual(len(result.checks), 1)
        self.assertEqual(result.waits, [])
        self.assertEqual(result.ssh_calls, [])
        self.assertIn("check 本地错误（exit=2）", result.text)


class AskpassTest(unittest.TestCase):
    """--askpass：查找并设置口令助手；连续快速失败达上限即停，长会话后掉线不计入。

    助手查找顺序：--askpass-helper → 环境变量 SSH_ASKPASS → askpass_setup.py 安装的 →
    系统自带（仅 macOS / Linux）。前两项点名的程序不存在时直接报错，不换别的助手。
    """

    @staticmethod
    def _helper(tmp: str, name: str = "askpass-fake") -> Path:
        """假的口令助手：脚本只检查它是可执行文件，不会运行它（ssh 已被替换）。"""
        path = Path(tmp) / name
        path.write_bytes(b"#!/bin/sh\n")
        path.chmod(0o700)
        return path

    def test_stops_after_max_auth_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helper = self._helper(tmp)
            result = run_main("fakehost", "--askpass", "--max-auth-failures", "2",
                              "--retry-seconds", "1", exits=(255, 255), helper=helper)
        self.assertEqual(result.code, 255)
        self.assertIn("连续快速失败 2 次", result.text)
        self.assertIn("--askpass", result.text)  # 打印重跑命令
        self.assertNotIn("第 3 次", result.text)
        self.assertEqual(len(result.ssh_calls), 2)
        argv, seen_env = result.ssh_calls[0]
        self.assertNotIn("BatchMode=yes", argv)
        self.assertEqual(seen_env["SSH_ASKPASS"], str(helper))
        self.assertEqual(seen_env["SSH_ASKPASS_REQUIRE"], "force")

    def test_rerun_command_preserves_original_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helper = self._helper(tmp)
            result = run_main("fakehost", "--askpass", "--askpass-helper", str(helper),
                              "--session", "job42", "--retry-seconds", "1",
                              "--max-auth-failures", "2", "--check-timeout", "5",
                              exits=(255, 255), helper=helper)
        self.assertEqual(result.code, 255)
        _before, sep, rerun_text = result.text.partition("用户在场时在同一终端重跑：")
        self.assertEqual(sep, "用户在场时在同一终端重跑：")
        expected = [sys.executable, str(Path(keepalive_ssh.__file__).resolve()),
                    "fakehost", "--askpass", "--askpass-helper", str(helper),
                    "--session", "job42", "--retry-seconds", "1",
                    "--max-auth-failures", "2", "--check-timeout", "5"]
        line = rerun_text.splitlines()[0]
        if os.name == "nt":
            # PowerShell: call operator + double-quoted list2cmdline form.
            self.assertEqual(line, "& " + subprocess.list2cmdline(expected))
        else:
            self.assertEqual(shlex.split(line), expected)

    def test_long_session_drop_is_not_auth_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helper = self._helper(tmp)
            result = run_main("fakehost", "--askpass", "--max-auth-failures", "2",
                              exits=(255, 255), lifetimes=(600.0,), helper=helper)
        self.assertIsNone(result.code)  # 没有停下，仍在重连
        self.assertNotIn("连续快速失败", result.text)
        self.assertEqual(len(result.ssh_calls), 2)

    def test_managed_helper_is_announced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helper = self._helper(tmp)
            result = run_main("fakehost", "--askpass", helper=helper)
        self.assertIn(f"口令助手：{helper}（askpass_setup.py 安装的助手）", result.text)
        self.assertEqual(result.ssh_calls[0][1]["SSH_ASKPASS"], str(helper))

    def test_explicit_helper_beats_env_and_managed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chosen, other, managed = (self._helper(tmp, name) for name in ("a", "b", "c"))
            result = run_main("fakehost", "--askpass", "--askpass-helper", str(chosen),
                              helper=managed, env={"SSH_ASKPASS": str(other)})
        self.assertIn(f"口令助手：{chosen}（--askpass-helper）", result.text)
        self.assertEqual(result.ssh_calls[0][1]["SSH_ASKPASS"], str(chosen))

    def test_env_ssh_askpass_is_used_before_managed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chosen, managed = self._helper(tmp, "a"), self._helper(tmp, "b")
            result = run_main("fakehost", "--askpass", helper=managed,
                              env={"SSH_ASKPASS": str(chosen)})
        self.assertIn(f"口令助手：{chosen}（环境变量 SSH_ASKPASS）", result.text)
        self.assertEqual(result.ssh_calls[0][1]["SSH_ASKPASS"], str(chosen))

    def test_env_ssh_askpass_may_be_a_bare_name_on_path(self) -> None:
        result = run_main("fakehost", "--askpass", env={"SSH_ASKPASS": "my-askpass"},
                          which_results={"my-askpass": "/opt/askpass/my-askpass"})
        self.assertEqual(Path(result.ssh_calls[0][1]["SSH_ASKPASS"]), Path("/opt/askpass/my-askpass"))

    def test_missing_explicit_helper_stops_with_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nowhere"
            result = run_main("fakehost", "--askpass", "--askpass-helper", str(missing),
                              helper=self._helper(tmp))  # 已安装的助手也不能顶替点名的那个
        self.assertEqual(result.code, 2)
        self.assertIn(f"--askpass-helper 指向的程序不存在或不可执行：{missing}", result.text)
        self.assertEqual(result.ssh_calls, [])

    def test_missing_env_helper_stops_with_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nowhere"
            result = run_main("fakehost", "--askpass", helper=self._helper(tmp),
                              env={"SSH_ASKPASS": str(missing)})
        self.assertEqual(result.code, 2)
        self.assertIn(f"环境变量 SSH_ASKPASS 指向的程序不存在或不可执行：{missing}", result.text)
        self.assertEqual(result.ssh_calls, [])

    def test_missing_managed_helper_stops_before_connecting(self) -> None:
        result = run_main("fakehost", "--askpass")  # 没安装助手，PATH 上也没有系统自带的
        self.assertEqual(result.code, 2)
        self.assertIn("找不到口令助手", result.text)
        self.assertIn("askpass_setup.py", result.text)
        self.assertEqual(result.ssh_calls, [])

    def test_environment_is_restored_after_main(self) -> None:
        before = os.environ.get("SSH_ASKPASS")
        with tempfile.TemporaryDirectory() as tmp:
            run_main("fakehost", "--askpass", helper=self._helper(tmp))
        self.assertEqual(os.environ.get("SSH_ASKPASS"), before)

    def test_system_helper_is_used_off_windows_only(self) -> None:
        missing = NO_HELPER
        found = {"ssh-askpass": None, "ksshaskpass": "/usr/bin/ksshaskpass"}
        with mock.patch.object(keepalive_ssh, "askpass_helper_path", return_value=missing), \
                mock.patch.object(keepalive_ssh, "shutil") as shutil_mock, \
                mock.patch.dict(os.environ, {"SSH_ASKPASS": ""}):
            shutil_mock.which.side_effect = found.get
            with mock.patch.object(keepalive_ssh, "is_windows", return_value=False):
                self.assertEqual(keepalive_ssh.resolve_askpass_helper(),
                                 (Path("/usr/bin/ksshaskpass"), "系统自带的 ksshaskpass"))
            shutil_mock.which.reset_mock()
            with mock.patch.object(keepalive_ssh, "is_windows", return_value=True):
                self.assertEqual(keepalive_ssh.resolve_askpass_helper(),
                                 (None, f"未找到口令助手 {missing}"))
            shutil_mock.which.assert_not_called()  # Windows 不找系统自带的 askpass


class CheckStatusParsingTest(unittest.TestCase):
    """_check_status：从 ssh_run.py check 的输出里取 status，取不到时给 unknown 而不是崩。"""

    def test_reads_status_from_json_line(self) -> None:
        output = ('{"host": "h", "status": "timeout", "exit": 124, "elapsed_s": 28.1, '
                  '"hostname": null, "user": null, "stderr_tail": ""}\n'
                  "结论: 连接超时\n[ssh] 提示: 本地超时\n")
        self.assertEqual(keepalive_ssh._check_status(output), "timeout")

    def test_unknown_on_missing_or_malformed(self) -> None:
        for output in ("", "结论: 未知失败\n", "{not json}\n", '{"exit": 255}\n', "[1, 2]\n"):
            with self.subTest(output=output):
                self.assertEqual(keepalive_ssh._check_status(output), "unknown")


class LocalErrorTest(unittest.TestCase):
    def test_missing_ssh_stops_with_2(self) -> None:
        result = run_main("fakehost", which=None)
        self.assertEqual(result.code, 2)
        self.assertIn("未找到 ssh 客户端", result.text)
        self.assertEqual(result.ssh_calls, [])


class InterruptHandlingTest(unittest.TestCase):
    """用真实的短命子进程验证 Ctrl+C 判定，不依赖能否真的发出 SIGINT。"""

    def tearDown(self) -> None:
        keepalive_ssh.clear_interrupt()

    def test_interrupt_survived_by_child_is_ignored(self) -> None:
        # 中断已过宽限期而子进程仍在跑：说明 ssh 已把它转发给远端，继续等，不算停止
        keepalive_ssh._interrupted_at = time.monotonic() - keepalive_ssh.CTRL_C_GRACE_SECONDS - 1
        exit_code, stopped, lifetime = keepalive_ssh.run_ssh(
            [sys.executable, "-c", "import time; time.sleep(1.2)"])
        self.assertEqual((exit_code, stopped), (0, False))
        self.assertFalse(keepalive_ssh.interrupted())
        self.assertGreaterEqual(lifetime, 1.0)

    def test_interrupt_followed_by_quick_exit_stops(self) -> None:
        keepalive_ssh._interrupted_at = time.monotonic()
        exit_code, stopped, _ = keepalive_ssh.run_ssh([sys.executable, "-c", "pass"])
        self.assertEqual((exit_code, stopped), (0, True))
        self.assertFalse(keepalive_ssh.interrupted())

    def test_wait_seconds_returns_at_once_when_interrupted(self) -> None:
        keepalive_ssh._interrupted_at = time.monotonic()
        started = time.monotonic()
        self.assertTrue(keepalive_ssh.wait_seconds(60))
        self.assertLess(time.monotonic() - started, 1)
        keepalive_ssh.clear_interrupt()
        self.assertFalse(keepalive_ssh.wait_seconds(0.1))


if __name__ == "__main__":
    unittest.main()
