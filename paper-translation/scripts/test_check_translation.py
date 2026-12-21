#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""check_translation.py 的单元测试（纯本地：不调用 pdftotext/pdftoppm，不联网）。

运行:
  cd ~/.dsh/skills/paper-translation
  python -m unittest discover -s scripts -p "test_*.py"
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_translation  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "check_translation.py"

# 完全合规的最小译文：标题/页码标注/图注（全角空格 U+3000）/图片相对链接/译注编号/术语表齐全。
GOOD_MD = """# 磁层结构（Magnetospheric Structure）

**作者：** A. B. Author
**出处：** *J. Geophys. Res.*, 1(2), 3–4, 2024.

## 摘要（ABSTRACT）
（原文 p.1）
本文是摘要。正文提到见译注汇总第 1 条。

## 1　引言（INTRODUCTION）
（原文 pp.1–2）
正文段落。

![图 1.1](figures/fig1_1.png)

> **图 1.1**\u3000示例图注。

## 致谢（ACKNOWLEDGMENTS）
（原文 p.2）

## 译注汇总
1. 第一条译注。
2. 第二条译注。

## 术语表
（原文 p.2）

| 英文 | 中译 |
|---|---|
| reconnection | 重联 |
"""


def write_doc(tmp, text=GOOD_MD, image=True):
    """在 tmp 下写 译文.md 与 figures/fig1_1.png，返回 md 路径。"""
    root = Path(tmp)
    if image:
        (root / "figures").mkdir(parents=True, exist_ok=True)
        (root / "figures" / "fig1_1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    md = root / "译文.md"
    md.write_text(text, encoding="utf-8")
    return md


class H2KindTest(unittest.TestCase):
    """H2 分类为整标题/锚定匹配：保留常见参考文献标题，不把任意含词标题当栏目。"""

    def test_references_heading_variants_are_anchored(self):
        for head in ("参考文献", "REFERENCES", "references", "参考文献（REFERENCES）",
                     "REFERENCES (参考文献)", "10 参考文献", "10. 参考文献（REFERENCES）"):
            with self.subTest(head=head):
                self.assertEqual(check_translation.h2_kind(head), "references")
        for head in ("Preferences", "Cross-references", "参考文献说明",
                     "References and further reading"):
            with self.subTest(head=head):
                self.assertIsNone(check_translation.h2_kind(head))

    def test_notes_heading_is_not_a_substring_match(self):
        self.assertEqual(check_translation.h2_kind("译注汇总"), "notes")
        self.assertIsNone(check_translation.h2_kind("译注汇总说明"))


class CheckFileTest(unittest.TestCase):
    def call_check(self, path):
        # check_translation.py 用 open().read() 不显式关句柄（既有行为，本轮不改检查逻辑），
        # 屏蔽由此产生的 ResourceWarning 噪声，保持测试输出干净。
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            return check_translation.check_file(path)

    def check(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp, text)
            return self.call_check(md)

    def assertIssue(self, issues, needle):
        self.assertTrue(any(needle in x for x in issues),
                        f"未报出含 {needle!r} 的问题: {issues}")

    def test_good_translation_has_no_issues(self):
        issues, text = self.check(GOOD_MD)
        self.assertEqual(issues, [])
        self.assertIn("磁层结构", text)

    def test_bad_utf8_returns_decode_issue_without_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "译文.md"
            md.write_bytes(b"# \xe6\xa0\x87\xe9\xa2\x98\n\xff\xfe\n")
            issues, text = self.call_check(md)
        self.assertIsNone(text)
        self.assertEqual(len(issues), 1)
        self.assertIn("UTF-8 严格解码失败", issues[0])

    def test_pua_symbol_residue_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace("正文段落。", "正文段落\ue000。"))
        self.assertIssue(issues, "未复原符号残留")
        self.assertIssue(issues, "U+E000")

    def test_todo_placeholder_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace("正文段落。", "正文段落。TODO 补充"))
        self.assertIssue(issues, "占位残留 [TODO]")

    def test_duplicate_figure_number_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace(
            "> **图 1.1**\u3000示例图注。",
            "> **图 1.1**\u3000示例图注。\n\n> **图 1.1**\u3000重复图注。"))
        self.assertIssue(issues, "图 1.1 出现 2 处图注")

    def test_caption_without_fullwidth_space_is_malformed(self):
        issues, _ = self.check(GOOD_MD.replace(
            "> **图 1.1**\u3000示例图注。", "> **图 1.1** 示例图注。"))
        self.assertIssue(issues, "图注格式异常")

    def test_h2_without_page_annotation_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace(
            "## 摘要（ABSTRACT）\n（原文 p.1）\n", "## 摘要（ABSTRACT）\n"))
        self.assertIssue(issues, "缺页码标注")

    def test_page_annotation_must_be_plain_text(self):
        for variant in ("*（原文 p.1）*", "*（原文 p.1）*。", "**（原文 p.1）**", "`（原文 p.1）`", "（原文 p.1）。"):
            with self.subTest(variant=variant):
                issues, _ = self.check(GOOD_MD.replace(
                    "（原文 p.1）", variant, 1))
                self.assertIssue(issues, "页码标注格式不合规")
                self.assertFalse(any("缺页码标注" in x for x in issues), issues)

    def test_page_annotation_accepts_halfwidth_parentheses(self):
        issues, _ = self.check(GOOD_MD.replace(
            "（原文 p.1）", "(原文 p.1)", 1))
        self.assertEqual(issues, [])

    def test_unsafe_page_marker_is_rejected_under_exempt_heading(self):
        legacy, _ = self.check(GOOD_MD + "\n## ORCID iDs\n*（原文 p.7）*\n")
        self.assertIssue(legacy, "页码标注格式不合规")
        canonical, _ = self.check(GOOD_MD + "\n## ORCID iDs\n（原文 p.7）\n")
        self.assertEqual(canonical, [])

    def test_page_annotation_window_is_nine_lines(self):
        # 检查器隐含格式：页码标注须在 ## 标题后 9 行内（第 9 行通过、第 10 行报错）
        def with_filler(n):
            return GOOD_MD.replace(
                "## 摘要（ABSTRACT）\n（原文 p.1）\n",
                "## 摘要（ABSTRACT）\n" + "填充正文。\n" * n + "（原文 p.1）\n")

        inside, _ = self.check(with_filler(8))
        outside, _ = self.check(with_filler(9))
        self.assertFalse(any("缺页码标注" in x for x in inside), inside)
        self.assertIssue(outside, "缺页码标注")

    def test_missing_notes_section_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace("## 译注汇总\n", ""))
        self.assertIssue(issues, "缺少 ## 译注汇总")

    def test_note_numbers_must_be_consecutive(self):
        issues, _ = self.check(GOOD_MD.replace("2. 第二条译注。", "3. 第三条译注。"))
        self.assertIssue(issues, "译注编号不连续: [1, 3]")

    def test_inline_note_reference_out_of_range(self):
        issues, _ = self.check(GOOD_MD.replace(
            "正文段落。", "正文段落。另见译注汇总第 9 条。"))
        self.assertIssue(issues, "见译注汇总第 9 条」越界（共 2 条）")

    def test_references_section_is_rejected(self):
        issues, _ = self.check(GOOD_MD + "\n## 参考文献\n1. Someone 2024.\n")
        self.assertIssue(issues, "收录了参考文献章节")

    def test_bilingual_references_section_is_rejected(self):
        # 「## 参考文献（REFERENCES）」式双语标题也应被识别（模板致谢即双语体例）
        issues, _ = self.check(GOOD_MD + "\n## 参考文献（REFERENCES）\n1. Someone 2024.\n")
        self.assertIssue(issues, "收录了参考文献章节")

    def test_english_references_heading_is_recognized_and_exempt_from_page_marker(self):
        issues, _ = self.check(GOOD_MD + "\n## REFERENCES\n1. Someone 2024.\n")
        self.assertIssue(issues, "收录了参考文献章节")
        self.assertFalse(any("缺页码标注" in x for x in issues), issues)

    def test_ordinary_headings_containing_references_word_are_not_special(self):
        for heading in ("Preferences", "Cross-references"):
            with self.subTest(heading=heading):
                issues, _ = self.check(GOOD_MD + f"\n## {heading}\nSome prose.\n")
                self.assertIssue(issues, f"## 标题缺页码标注: {heading}")
                self.assertFalse(any("收录了参考文献" in x for x in issues), issues)
        issues, _ = self.check(
            GOOD_MD + "\n## Preferences\n（原文 p.9）\n\nPreference learning.\n")
        self.assertEqual(issues, [])
        issues, _ = self.check(
            GOOD_MD + "\n## 参考文献说明\n（原文 p.9）\n\n说明文字。\n")
        self.assertEqual(issues, [])

    def test_references_heading_with_exclusion_note_is_allowed(self):
        # 只留标题 + 「不收入」说明（合规体例）不算收录
        issues, _ = self.check(
            GOOD_MD + "\n## 参考文献（REFERENCES）\n\n"
            "> （原文 pp.13–14，共 80 条，保留原文不译、不收入本文档。）\n\n---\n")
        self.assertFalse(any("参考文献" in x for x in issues), issues)

    def test_english_references_heading_with_exclusion_note_is_allowed(self):
        issues, _ = self.check(
            GOOD_MD + "\n## REFERENCES\n\n"
            "> （原文 pp.13–14，共 80 条，不收入本文档。）\n")
        self.assertEqual(issues, [])

    def test_missing_glossary_is_reported(self):
        issues, _ = self.check(GOOD_MD.replace("| 英文 | 中译 |\n", ""))
        self.assertIssue(issues, "缺少术语表表头")

    def test_image_link_missing_or_absolute(self):
        issues, _ = self.check(GOOD_MD.replace(
            "(figures/fig1_1.png)", "(figures/fig_missing.png)"))
        self.assertIssue(issues, "图片链接缺失: figures/fig_missing.png")
        issues, _ = self.check(GOOD_MD.replace(
            "(figures/fig1_1.png)", "(C:/tmp/fig1_1.png)"))
        self.assertIssue(issues, "图片应使用相对路径: C:/tmp/fig1_1.png")


class MainTest(unittest.TestCase):
    """main() 的退出码与提示（子进程运行，避免 sys.exit 打断测试进程）。"""

    def run_main(self, *args):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)

    def test_main_passes_on_good_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp)
            proc = self.run_main(md)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("全部通过", proc.stdout)

    def test_main_rejects_multiple_files_with_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            md1 = write_doc(tmp)
            md2 = Path(tmp) / "第二篇.md"
            md2.write_text(GOOD_MD, encoding="utf-8")
            proc = self.run_main("--keys", "x", md1, md2)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("只支持单篇", proc.stdout + proc.stderr)

    def test_main_keys_hit_and_miss_on_single_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp)
            hit = self.run_main("--keys", "磁层结构", md)
            miss = self.run_main("--keys", "不存在的键", md)
        self.assertEqual(hit.returncode, 0, hit.stdout + hit.stderr)
        self.assertIn("数值键抽查: 1 项", hit.stdout)
        self.assertNotEqual(miss.returncode, 0)
        self.assertIn("数值键缺失", miss.stdout)

    def test_main_weak_short_numeric_key_warns_but_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp)
            proc = self.run_main("--keys", "1", md)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('⚠ 弱键: "1" 命中', proc.stdout)
        self.assertIn("过短易假命中", proc.stdout)
        self.assertIn("全部通过", proc.stdout)

    def test_main_long_key_reports_count_without_weak_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp)
            proc = self.run_main("--keys", "2024", md)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('键 "2024": 命中 1 次', proc.stdout)
        self.assertNotIn("⚠", proc.stdout)

    def test_main_missing_weak_key_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp)
            proc = self.run_main("--keys", "99", md)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("数值键缺失: 99", proc.stdout)
        self.assertIn('⚠ 弱键: "99" 命中 0 次', proc.stdout)

    def test_main_multi_hit_long_key_warns_without_blocking(self):
        text = GOOD_MD.replace("正文段落。", "正文段落。2024 年 2024 年 2024 年 2024 年。")
        with tempfile.TemporaryDirectory() as tmp:
            md = write_doc(tmp, text)
            proc = self.run_main("--keys", "2024", md)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('键 "2024": 命中 5 次', proc.stdout)
        self.assertIn('⚠ 多命中: "2024" 命中 5 次，请人工确认', proc.stdout)
        self.assertNotIn("⚠ 弱键", proc.stdout)


if __name__ == "__main__":
    unittest.main()
