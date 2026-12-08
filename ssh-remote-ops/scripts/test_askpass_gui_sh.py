#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""askpass_gui.sh（macOS / Linux 口令助手）的测试：用伪造的 osascript / zenity 等驱动，不弹窗。

在隔离的 PATH（只含伪造工具）下用 sh 运行脚本；每个伪造工具把收到的参数逐行写到 $RECORD，
再输出假口令（或以指定码退出）。显式后端（ASKPASS_GUI_BACKEND）的各分支在任何有 sh / bash
的机器上都测（含 Git for Windows）；靠 uname 自动识别 macOS 的分支要求 PATH 上伪造的 uname
能排在系统 uname 之前——MSYS 会把 /usr/bin 强行放到最前，这时跳过，交给 Linux CI。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "askpass_gui.sh"


def _is_wsl_launcher(path: str) -> bool:
    """WSL 自带的 bash.exe / sh.exe（System32、WindowsApps 下的启动器）不是 POSIX sh：
    它进 WSL 执行，Windows 路径与挂载点语义都不同，不能拿来跑 askpass_gui.sh。"""
    if os.name != "nt":
        return False
    parent = os.path.normcase(os.path.dirname(path))
    return parent.endswith("\\windowsapps") or parent.endswith("\\system32")


def find_sh() -> str | None:
    # Windows 优先用 Git for Windows 自带的 bash：PATH 上的 bash.exe 可能是 WSL 启动器（装了 WSL 时）
    git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
    if os.name == "nt" and git_bash.is_file():
        return str(git_bash)
    for name in ("sh", "bash"):
        found = shutil.which(name)
        if found and not _is_wsl_launcher(found):
            return found
    return None


SH = find_sh()


def write_fake(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_bytes(f"#!/bin/sh\n{body}\n".encode("utf-8"))
    path.chmod(0o755)


def isolated_env(bin_dir: Path, tmp: str) -> dict[str, str]:
    """只含伪造工具目录的 PATH，外加 MSYS（Git for Windows）启动所需的系统变量。"""
    env = {"PATH": str(bin_dir), "HOME": tmp}
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


def uname_can_be_faked() -> bool:
    """本机的 sh 是否让 PATH 上伪造的 uname 排在系统 uname 之前。"""
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        write_fake(bin_dir, "uname", "echo Darwin")
        proc = subprocess.run([SH, "-c", "uname -s"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, check=False,
                              env=isolated_env(bin_dir, tmp))
    return proc.stdout.strip() == "Darwin"


UNAME_FAKEABLE = bool(SH) and uname_can_be_faked()


def run_helper(args: list[str], *, darwin: bool = False, display: str | None = ":0",
               wayland: str | None = None, backend: str | None = None,
               **tools: str) -> tuple[int, str, str, list[str] | None]:
    """返回 (退出码, stdout, stderr, 伪造工具收到的参数行；没被调用则 None)。

    tools：伪造工具名 → 脚本正文（输出假口令，或以指定码退出）；正文之前先把收到的参数
    逐行写到 $RECORD。
    """
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        record = Path(tmp) / "args.txt"
        write_fake(bin_dir, "uname", f"echo {'Darwin' if darwin else 'Linux'}")
        for name, body in tools.items():
            write_fake(bin_dir, name, f'printf "%s\\n" "$@" > "$RECORD"\n{body}')
        env = isolated_env(bin_dir, tmp)
        env["RECORD"] = record.as_posix()
        if display is not None:
            env["DISPLAY"] = display
        if wayland is not None:
            env["WAYLAND_DISPLAY"] = wayland
        if backend is not None:
            env["ASKPASS_GUI_BACKEND"] = backend
        proc = subprocess.run([SH, SCRIPT.as_posix(), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, timeout=60, check=False)
        recorded = record.read_text(encoding="utf-8").splitlines() if record.is_file() else None
    return proc.returncode, proc.stdout, proc.stderr, recorded


@unittest.skipUnless(SH, "本机没有 sh / bash，跳过 askpass_gui.sh 的测试")
class AskpassGuiShTest(unittest.TestCase):
    PASSWORD = "user@host's password: "
    CODE = "Verification code: "

    def test_posix_sh_syntax_is_valid(self) -> None:
        proc = subprocess.run([SH, "-n", SCRIPT.as_posix()], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    # ---- 后端的行为：osascript 经 argv 拿到提示 / 是否遮码 / 标题，Linux 工具按提示选遮码 ----
    def test_osascript_backend_passes_prompt_mask_flag_and_title(self) -> None:
        for prompt, masked in (("Password:", "1"), (self.PASSWORD, "1"),
                               ("Enter passphrase for key ':", "1"), (self.CODE, "0"),
                               ("VERIFICATION CODE:", "0"), ("Enter Activation Code: ", "0")):
            with self.subTest(prompt=prompt):
                code, out, err, args = run_helper([prompt], backend="osascript",
                                                  osascript='echo "fake-from-osascript"')
                self.assertEqual((code, out), (0, "fake-from-osascript\n"), err)
                self.assertEqual(args[-3:], [prompt, masked, "SSH 认证"])

    def test_osascript_backend_defaults_to_password_prompt(self) -> None:
        _, _, err, args = run_helper([], backend="osascript", osascript="true")
        self.assertEqual(args[-3:-1], ["Password:", "1"], err)

    def test_missing_backend_tool_exits_2(self) -> None:
        for backend in ("osascript", "kdialog"):
            with self.subTest(backend=backend):
                code, out, err, args = run_helper([self.PASSWORD], backend=backend, zenity="true")
                self.assertEqual((code, out), (2, ""))
                self.assertIn(f"未找到 {backend}", err)
                self.assertIsNone(args)  # 指定的后端没装就报错，不悄悄改用别的

    def test_unknown_backend_exits_2(self) -> None:
        code, out, err, _ = run_helper([self.PASSWORD], backend="dialog", zenity="true")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("ASKPASS_GUI_BACKEND", err)

    def test_named_backend_beats_automatic_order(self) -> None:
        code, out, err, args = run_helper([self.PASSWORD], backend="kdialog",
                                          kdialog='echo "from-kdialog"', zenity='echo "from-zenity"')
        self.assertEqual((code, out), (0, "from-kdialog\n"), err)
        self.assertEqual(args[:2], ["--title", "SSH 认证"])
        self.assertIn("--password", args)

    def test_zenity_masks_password_but_not_code(self) -> None:
        code, out, err, args = run_helper([self.PASSWORD], backend="zenity",
                                          zenity='echo "fake-secret-42"')
        self.assertEqual((code, out), (0, "fake-secret-42\n"), err)
        self.assertIn("--password", args)
        self.assertIn(f"--text={self.PASSWORD}", args)
        code, out, err, args = run_helper([self.CODE], backend="zenity", zenity='echo "123456"')
        self.assertEqual((code, out), (0, "123456\n"), err)
        self.assertIn("--entry", args)
        self.assertNotIn("--password", args)

    def test_yad_hides_text_only_for_password(self) -> None:
        _, _, _, args = run_helper([self.PASSWORD], backend="yad", yad="true")
        self.assertIn("--hide-text", args)
        _, _, err, args = run_helper([self.CODE], backend="yad", yad="true")
        self.assertNotIn("--hide-text", args, err)

    def test_cancel_leaves_no_output(self) -> None:
        for body in ("exit 1", "exit 5"):
            with self.subTest(body=body):
                code, out, _, _ = run_helper([self.PASSWORD], backend="zenity", zenity=body)
                self.assertEqual((code, out), (int(body[-1]), ""))

    # ---- Linux 图形会话：DISPLAY 或 WAYLAND_DISPLAY 至少一个 ----
    def test_linux_without_graphical_session_exits_2(self) -> None:
        code, out, err, args = run_helper([self.PASSWORD], display=None, backend="zenity",
                                          zenity='echo "never"')
        self.assertEqual((code, out), (2, ""))
        self.assertIn("图形会话", err)
        self.assertIsNone(args)  # 没有图形会话就不该去调用任何工具

    def test_wayland_display_is_enough(self) -> None:
        code, out, _, _ = run_helper([self.PASSWORD], display=None, wayland="wayland-0",
                                     backend="zenity", zenity='echo "fake-under-wayland"')
        self.assertEqual((code, out), (0, "fake-under-wayland\n"))

    # ---- 自动选择：Linux 依次 zenity → kdialog → yad ----
    def test_auto_linux_prefers_zenity_then_kdialog_then_yad(self) -> None:
        code, out, err, _ = run_helper([self.PASSWORD], kdialog='echo "from-kdialog"',
                                       zenity='echo "from-zenity"', yad='echo "from-yad"')
        self.assertEqual((code, out), (0, "from-zenity\n"), err)
        _, out, _, args = run_helper([self.PASSWORD], kdialog='echo "from-kdialog"',
                                     yad='echo "from-yad"')
        self.assertEqual(out, "from-kdialog\n")
        _, out, _, args = run_helper([self.CODE], yad='echo "from-yad"')
        self.assertEqual((out, "--hide-text" in args), ("from-yad\n", False))

    def test_auto_linux_without_any_tool_exits_2(self) -> None:
        code, out, err, _ = run_helper([self.PASSWORD])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("zenity", err)

    def test_auto_linux_cancel_leaves_no_output(self) -> None:
        code, out, _, _ = run_helper([self.PASSWORD], zenity="exit 1")
        self.assertEqual((code, out), (1, ""))

    # ---- 自动识别 macOS：需要能伪造 uname ----
    @unittest.skipUnless(UNAME_FAKEABLE,
                         "本机 sh 把系统目录排在 PATH 最前（MSYS / Git for Windows），无法伪造 uname；"
                         "自动识别 macOS 的分支在 Linux CI 上测")
    def test_auto_detects_macos_by_uname(self) -> None:
        code, out, err, args = run_helper([self.PASSWORD], darwin=True,
                                          osascript='echo "fake-from-osascript"')
        self.assertEqual((code, out), (0, "fake-from-osascript\n"), err)
        self.assertEqual(args[-3:], [self.PASSWORD, "1", "SSH 认证"])

    @unittest.skipUnless(UNAME_FAKEABLE, "同上：需要能伪造 uname")
    def test_auto_on_macos_does_not_need_display_or_linux_tools(self) -> None:
        code, out, err, _ = run_helper([self.PASSWORD], darwin=True, display=None,
                                       osascript='echo "fake-from-osascript"')
        self.assertEqual((code, out), (0, "fake-from-osascript\n"), err)

    @unittest.skipUnless(UNAME_FAKEABLE, "同上：需要能伪造 uname")
    def test_auto_on_macos_without_osascript_exits_2(self) -> None:
        code, out, err, _ = run_helper([self.PASSWORD], darwin=True, zenity="true")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("osascript", err)


if __name__ == "__main__":
    unittest.main()
