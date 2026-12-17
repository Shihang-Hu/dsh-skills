#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/check_skills.py 自身的单测：用临时仓库覆盖主要校验分支。

运行: python -m unittest discover -s tools -p "test_*.py"
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_skills  # noqa: E402

DEFAULT_METADATA = 'metadata:\n  version: "1.0"\n  updated: "2026-12-05"\n'


def frontmatter(name: str = "demo", description: str = "演示技能",
                extra: str = "", metadata: str = DEFAULT_METADATA) -> str:
    return f"---\nname: {name}\ndescription: {description}\n{extra}{metadata}---\n"


class _SkillRepoFixture:
    """临时技能仓库 fixture：CheckSkillsTest 与 DocContractTest 共用。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="dsh-check-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.skill = self.root / "demo"
        (self.skill / "scripts").mkdir(parents=True)
        (self.skill / "scripts" / "run.py").write_text(
            "def main():\n    pass\n", encoding="utf-8")
        (self.skill / "SKILL.md").write_text(
            frontmatter() + "# demo\n\n运行 `scripts/run.py`。\n", encoding="utf-8")
        (self.root / "README.md").write_text(
            "| 技能 | 说明 |\n|---|---|\n| [demo](demo/SKILL.md) | 演示 |\n",
            encoding="utf-8")

    def run_main(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = check_skills.main(["--root", str(self.root), *argv])
        return code, buf.getvalue()

    def write_skill(self, body: str) -> None:
        (self.skill / "SKILL.md").write_text(body, encoding="utf-8")

    def body(self, tail: str = "") -> str:
        return frontmatter() + "# demo\n\n运行 `scripts/run.py`。\n" + tail


class CheckSkillsTest(_SkillRepoFixture, unittest.TestCase):
    """结构、frontmatter、脚本与 README 校验。"""

    # ---- 通过路径 ----
    def test_valid_repo_passes(self):
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("✔ demo", out)
        self.assertIn("✔ README", out)
        self.assertIn("全部通过", out)

    def test_imported_script_is_not_dead(self):
        (self.skill / "scripts" / "helper.py").write_text("x = 1\n", encoding="utf-8")
        (self.skill / "scripts" / "run.py").write_text("import helper\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_parse_frontmatter_ignores_nested_keys(self):
        fields = check_skills.parse_frontmatter(
            "---\nname: demo\ndescription: 演示\nmetadata:\n  nested: 1\n---\n# x\n")
        self.assertEqual(fields["name"], "demo")
        self.assertNotIn("nested", fields)

    def test_crlf_frontmatter_accepted(self):
        text = (frontmatter() + "# demo\n\n运行 `scripts/run.py`。\n").replace("\n", "\r\n")
        (self.skill / "SKILL.md").write_bytes(text.encode("utf-8"))
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_non_py_script_reference_ok(self):
        (self.skill / "scripts" / "build.cs").write_text("// x\n", encoding="utf-8")
        self.write_skill(frontmatter() + "# demo\n\n运行 `scripts/run.py` 与 `scripts/build.cs`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    # ---- 结构失败 ----
    def test_missing_skill_md_fails(self):
        (self.skill / "SKILL.md").unlink()
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("缺少 SKILL.md", out)

    def test_legacy_frontmatter_key_fails(self):
        self.write_skill(frontmatter(extra="disableModelInvocation: true\n")
                         + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("旧字段", out)

    def test_unknown_frontmatter_key_warns(self):
        # 未知顶层字段 DSH 会忽略：只给 warning，不计失败
        self.write_skill(frontmatter(extra="license: MIT\n") + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("✔ demo（1 项警告）", out)
        self.assertIn("⚠ 未知 frontmatter 字段 'license'（DSH 会忽略；如非笔误可保留）", out)
        self.assertIn("全部通过", out)
        self.assertNotIn("✘", out)
        # 加 --tests 也不受影响：warning 仍可见，单测照常运行并通过
        (self.skill / "scripts" / "test_ok.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8")
        code, out = self.run_main("--tests")
        self.assertEqual(code, 0, out)
        self.assertIn("✔ demo（1 项警告）", out)
        self.assertIn("单测 demo: 1 个测试通过", out)
        self.assertIn("全部通过", out)

    def test_unknown_and_legacy_frontmatter_keys(self):
        # 旧驼峰字段仍是错误；warning 不计入问题数，两者同时出现时 rc=1
        self.write_skill(frontmatter(extra="license: MIT\ndisableModelInvocation: true\n")
                         + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertIn("✘ demo: 1 项问题", out)
        self.assertIn("旧字段 'disableModelInvocation'", out)
        self.assertIn("⚠ 未知 frontmatter 字段 'license'", out)
        self.assertIn("1 项未通过", out)

    def test_name_directory_mismatch_fails(self):
        self.write_skill(frontmatter(name="other") + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("不一致", out)

    def test_name_not_kebab_fails(self):
        self.write_skill(frontmatter(name="Demo") + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("kebab-case", out)

    def test_description_over_limit_fails(self):
        self.write_skill(frontmatter(description="x" * 501) + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("500", out)

    def test_empty_body_fails(self):
        self.write_skill(frontmatter())
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("正文为空", out)

    # ---- frontmatter 子集与仓库约定 ----
    def test_bom_skill_md_fails(self):
        (self.skill / "SKILL.md").write_bytes(
            b"\xef\xbb\xbf" + (frontmatter() + "# demo\n\n运行 `scripts/run.py`。\n").encode("utf-8"))
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("BOM", out)

    def test_block_scalar_fails(self):
        self.write_skill("---\nname: demo\ndescription: |\n  多行描述\n"
                         f"{DEFAULT_METADATA}---\n# demo\n\n运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("块标量", out)

    def test_nested_structure_outside_metadata_fails(self):
        self.write_skill("---\nname: demo\ndescription: 演示\n  nested: 1\n"
                         f"{DEFAULT_METADATA}---\n# demo\n\n运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("只允许出现在 metadata", out)

    def test_duplicate_top_key_fails(self):
        self.write_skill(frontmatter(extra="description: 第二个\n")
                         + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("重复字段", out)

    def test_missing_metadata_fails(self):
        self.write_skill(frontmatter(metadata="") + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("缺少 metadata", out)

    def test_metadata_inline_mapping_fails(self):
        self.write_skill(frontmatter(metadata='metadata: {version: "1.0"}\n')
                         + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("块映射", out)

    def test_metadata_bad_updated_fails(self):
        self.write_skill(frontmatter(metadata='metadata:\n  version: "1.0"\n  updated: 2026/12/05\n')
                         + "运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("YYYY-MM-DD", out)

    # ---- 脚本 ----
    def test_missing_referenced_script_fails(self):
        self.write_skill(frontmatter()
                         + "运行 `scripts/run.py` 与 `scripts/ghost.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("scripts/ghost.py", out)

    def test_missing_referenced_non_py_script_fails(self):
        self.write_skill(frontmatter()
                         + "运行 `scripts/run.py` 与 `scripts/ghost.cs`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("scripts/ghost.cs", out)

    def test_dead_script_fails(self):
        (self.skill / "scripts" / "orphan.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("orphan.py", out)
        self.assertIn("死脚本", out)

    def test_syntax_error_fails(self):
        (self.skill / "scripts" / "run.py").write_text("def broken(:\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("语法错误", out)

    def test_python311_syntax_gate(self):
        (self.skill / "scripts" / "run.py").write_text(
            "type Alias = int\n", encoding="utf-8")  # 3.12+ 语法，应被 3.11 门禁拦下
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("Python 3.11", out)

    def test_bom_script_fails(self):
        (self.skill / "scripts" / "run.py").write_bytes(b"\xef\xbb\xbfx = 1\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("BOM", out)

    def test_non_utf8_skill_md_reported(self):
        (self.skill / "SKILL.md").write_bytes(b"---\nname: demo\n---\n\xff\xfe")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", out)

    def test_non_utf8_script_reported(self):
        (self.skill / "scripts" / "run.py").write_bytes(b"\xff\xfe\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", out)

# ---- README ----
    def test_readme_missing_skill_fails(self):
        (self.root / "README.md").write_text("| 技能 |\n|---|\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("未列出", out)

    def test_readme_unknown_skill_fails(self):
        (self.root / "README.md").write_text(
            "| [demo](demo/SKILL.md) | 演示 |\n"
            "| [ghost](ghost/SKILL.md) | 幽灵 |\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("不存在的技能目录", out)

    # ---- --tests ----
    def test_tests_flag_runs_skill_tests(self):
        (self.skill / "scripts" / "test_ok.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8")
        code, out = self.run_main("--tests")
        self.assertEqual(code, 0, out)
        self.assertIn("单测 demo: 1 个测试通过", out)

    def test_zero_discovered_tests_fail(self):
        (self.skill / "scripts" / "test_empty.py").write_text("x = 1\n", encoding="utf-8")
        ok, detail = check_skills.run_tests(self.skill)
        self.assertFalse(ok)
        self.assertIn("未收集到", detail)

    def test_doc_only_skill_is_exempt(self):
        # 新规则：无脚本、无测试文件的纯文档技能免测（旧规则会因缺少 test_*.py 失败）
        for path in (self.skill / "scripts").iterdir():
            path.unlink()
        (self.skill / "scripts").rmdir()
        self.write_skill(frontmatter() + "# demo\n\n纯文档技能，无脚本。\n")
        ok, detail = check_skills.run_tests(self.skill)
        self.assertTrue(ok)
        self.assertEqual(detail, "免测（无脚本）")
        code, out = self.run_main("--tests")
        self.assertEqual(code, 0, out)
        self.assertIn("单测 demo: 免测（无脚本）", out)

    def test_all_tests_skipped_fails(self):
        (self.skill / "scripts" / "test_skip.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    @unittest.skip('no env')\n"
            "    def test_skipped(self):\n        pass\n",
            encoding="utf-8")
        ok, detail = check_skills.run_tests(self.skill)
        self.assertFalse(ok)
        self.assertIn("跳过", detail)
        self.assertIn("skipped=1", detail)
        code, out = self.run_main("--tests")
        self.assertEqual(code, 1, out)
        self.assertIn("所有测试被跳过", out)

    def test_skip_tests_option_skips_named_skill(self):
        # 依赖本机外部仓库的技能在 CI 上测试全被 skip；显式 --skip-tests 跳过其单测（结构校验照常）
        (self.skill / "scripts" / "test_skip.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    @unittest.skip('no env')\n"
            "    def test_skipped(self):\n        pass\n",
            encoding="utf-8")
        code, out = self.run_main("--tests", "--skip-tests", "demo")
        self.assertEqual(code, 0, out)
        self.assertIn("单测 demo: 已跳过（--skip-tests）", out)
        self.assertNotIn("所有测试被跳过", out)
        # 指定了不存在的技能名要报错，避免拼错后静默失效
        code, out = self.run_main("--tests", "--skip-tests", "ghost")
        self.assertEqual(code, 1, out)
        self.assertIn("--skip-tests 指定的技能不存在", out)

    def test_some_tests_skipped_still_passes(self):
        (self.skill / "scripts" / "test_mix.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n"
            "    @unittest.skip('no env')\n"
            "    def test_skip(self):\n        pass\n",
            encoding="utf-8")
        ok, detail = check_skills.run_tests(self.skill)
        self.assertTrue(ok, detail)
        self.assertIn("跳过 1 个", detail)

    def test_script_without_tests_fails(self):
        # 新规则下的原「缺 test_*.py」用例：fixture 有 scripts/run.py，故仍须有测试
        ok, detail = check_skills.run_tests(self.skill)
        self.assertFalse(ok)
        self.assertIn("缺少 test_*.py", detail)
        code, out = self.run_main("--tests")
        self.assertEqual(code, 1, out)
        self.assertIn("✘ 单测 demo: 缺少 test_*.py", out)


class DocContractTest(_SkillRepoFixture, unittest.TestCase):
    """文档-脚本契约：§ 章节引用、CLI 选项与 references/ 资源。"""

    def _write_run(self, source: str) -> None:
        (self.skill / "scripts" / "run.py").write_text(source, encoding="utf-8")

    def test_valid_section_reference_passes(self):
        self.write_skill(frontmatter()
                         + "## 1 流程\n\n见 §1，运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_bad_section_reference_fails(self):
        self.write_skill(frontmatter()
                         + "## 1 流程\n\n见 §3，运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("§3", out)

    def test_item_reference_under_section_zero_is_allowed(self):
        self.write_skill(frontmatter()
                         + "## 0 硬约束\n\n1. 先看 §0.1，运行 `scripts/run.py`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_undocumented_script_option_fails(self):
        self._write_run("import argparse\n\np = argparse.ArgumentParser()\n"
                        "p.add_argument('--tail', type=int)\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("--tail", out)

    def test_suppressed_option_need_not_be_documented(self):
        self._write_run("import argparse\n\np = argparse.ArgumentParser()\n"
                        "p.add_argument('--tail', type=int)\n"
                        "p.add_argument('--legacy', help=argparse.SUPPRESS)\n")
        self.write_skill(frontmatter() + "# demo\n\n运行 `scripts/run.py`，用 `--tail`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_command_with_unknown_script_option_fails(self):
        self.write_skill(frontmatter()
                         + "# demo\n\n```sh\npython scripts/run.py --ghost\n```\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("--ghost", out)

    def test_remote_args_after_double_dash_are_ignored(self):
        self._write_run("import argparse\n\np = argparse.ArgumentParser()\n"
                        "p.add_argument('--tail', type=int)\np.add_argument('remote', nargs='*')\n")
        self.write_skill(frontmatter()
                         + "# demo\n\n运行 `scripts/run.py`，`--tail` 控行数。\n\n"
                         "```sh\npython scripts/run.py --tail 5 -- ls --color\n```\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_variable_mapped_script_command_is_checked(self):
        self.write_skill(frontmatter()
                         + "# demo\n\n```powershell\n$r = \"scripts/run.py\"\npython $r --ghost\n```\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("--ghost", out)

    def test_inline_variable_mapped_script_command_is_checked(self):
        # 真实技能文档把赋值写在行内代码里（如 zotero 的 `$zc = ".../scripts/zc.py"`），
        # 代码块里后续用 $r 跑脚本时也必须校验选项。
        self.write_skill(frontmatter()
                         + "# demo\n\n先设 `$r = \"scripts/run.py\"`，再运行：\n\n"
                         + "```sh\npython \"$r\" --ghost\n```\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("--ghost", out)

    def test_missing_referenced_resource_fails(self):
        self.write_skill(frontmatter()
                         + "# demo\n\n运行 `scripts/run.py`；细节见 `references/notes.md`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("references/notes.md", out)

    def test_option_documented_in_references_passes(self):
        # 详细说明拆分到 references/ 后，脚本文档契约仍应认账
        (self.skill / "references").mkdir()
        (self.skill / "references" / "notes.md").write_text("用 `--tail` 控行数。\n",
                                                            encoding="utf-8")
        self._write_run("import argparse\n\np = argparse.ArgumentParser()\n"
                        "p.add_argument('--tail', type=int)\n")
        self.write_skill(frontmatter()
                         + "# demo\n\n运行 `scripts/run.py`；细节见 `references/notes.md`。\n")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)

    def test_unused_reference_resource_fails(self):
        (self.skill / "references").mkdir()
        (self.skill / "references" / "orphan.md").write_text("x\n", encoding="utf-8")
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("死资源", out)


if __name__ == "__main__":
    unittest.main()
