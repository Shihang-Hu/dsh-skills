#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""crop_figures.py 的单元测试（纯本地：不调用 pdftotext/pdftoppm，不联网）。

运行:
  cd ~/.dsh/skills/paper-translation
  python -m unittest discover -s scripts -p "test_*.py"
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import crop_figures  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "crop_figures.py"

W = 612.0  # Letter 双栏页宽（pt）；A4 宽 595pt


def word(x, y, text, w=30.0, h=8.0):
    return (x, y, x + w, y + h, text)


def two_column_page():
    """合成一页：左/右栏正文 + 行内引用 + 左右栏各一条图注。

    图注要求"Figure 位于栏首、上方留白足够"：正文行距 12pt，图注上方留白 44pt。
    """
    words = [word(56.0, 30.0, "HEADER", 60.0)]  # 页眉，y<55，不参与上方留白判定
    for y in (100.0, 112.0, 124.0):
        words += [word(56.0, y, "body"), word(96.0, y, "text"), word(136.0, y, "line")]
        words += [word(320.0, y, "right"), word(360.0, y, "text"), word(400.0, y, "line")]
    # 行内引用：句中 "see Figure 7."（Figure 不在栏首）
    words += [word(56.0, 136.0, "see"), word(96.0, 136.0, "Figure"),
              word(136.0, 136.0, "7."), word(176.0, 136.0, "below.")]
    # 行内引用：段首 "Figure 8. shows"，但紧跟上一行正文（无图注留白）
    words += [word(56.0, 148.0, "Figure"), word(96.0, 148.0, "8."),
              word(136.0, 148.0, "shows")]
    # 左栏图注（Figure 2.）
    words += [word(56.0, 200.0, "Figure"), word(96.0, 200.0, "2."),
              word(136.0, 200.0, "Caption"), word(176.0, 200.0, "text.")]
    # 右栏图注（Figure 3.）
    words += [word(320.0, 200.0, "Figure"), word(360.0, 200.0, "3."),
              word(400.0, 200.0, "Caption")]
    return words


class ParseAnchorsTest(unittest.TestCase):
    def test_parses_semicolon_separated_anchors(self):
        anchors = crop_figures.parse_anchors("1:row).;2:reference.; 3:Right:;")
        self.assertEqual(anchors, {1: "row).", 2: "reference.", 3: "Right:"})

    def test_bad_anchor_item_exits_with_chinese_hint(self):
        with self.assertRaises(SystemExit) as ctx:
            crop_figures.parse_anchors("1:row).;bad")
        self.assertIn("--anchors 格式应为", str(ctx.exception.code))


class ParseBoxesTest(unittest.TestCase):
    def test_parses_boxes_into_page_and_pt_floats(self):
        boxes = crop_figures.parse_boxes("6:7:56,300,556,700;8:9:10,20,30,40")
        self.assertEqual(boxes, {6: (7, 56.0, 300.0, 556.0, 700.0),
                                 8: (9, 10.0, 20.0, 30.0, 40.0)})

    def test_bad_box_item_exits_with_chinese_hint(self):
        for raw in ("6:7:56,300,556", "baditem"):
            with self.subTest(raw=raw), self.assertRaises(SystemExit) as ctx:
                crop_figures.parse_boxes(raw)
            self.assertIn("--boxes 格式应为", str(ctx.exception.code))


class CaptionStartsTest(unittest.TestCase):
    def test_finds_column_start_captions_and_ignores_inline_citations(self):
        cands = crop_figures.caption_starts(W, two_column_page())
        # 只认两条真图注；句中的 "Figure 7." 与段首但无留白的 "Figure 8." 均不得误判
        self.assertEqual(cands, [(2, 200.0, 56.0), (3, 200.0, 320.0)])


class AnchorBottomTest(unittest.TestCase):
    def test_prefers_same_column_over_other_column(self):
        # 图注首行没有跨中线：右栏词即使通过 y 过滤且 yMax 更小，也不能被选中。
        words = [
            (56.0, 200.0, 116.0, 210.0, "reference."),   # 左栏（与图注同栏）
            (320.0, 201.0, 380.0, 208.0, "reference."),  # 右栏，yMin>198 且 yMax 更小
        ]
        self.assertEqual(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "reference."), 213.0)

    def test_full_width_caption_cross_column_anchor_beats_nearby_body_token(self):
        # 起始行以 10pt 词距从 wx 起连续跨过 W/2=306，末词落在右半。
        line = [word(56.0 + 40.0 * i, 200.0, "caption") for i in range(9)]
        line.append(word(416.0, 200.0, "field."))
        words = line + [word(56.0, 300.0, "field.")]  # 同栏下方正文有同名 token
        self.assertEqual(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "field."), 211.0)

    def test_side_by_side_captions_do_not_share_anchor(self):
        # 左图注首行在 206pt 处结束，到右栏 320pt 的间隙过大，不构成通栏证据。
        left = [word(56.0, 200.0, "Figure"), word(96.0, 200.0, "1."),
                word(136.0, 200.0, "Caption"), word(176.0, 200.0, "reference.")]
        right = [word(320.0, 199.0, "Figure"), word(360.0, 199.0, "2."),
                 word(400.0, 199.0, "Short"), word(440.0, 199.0, "reference.")]
        words = left + right
        # 右图注末词 yMax=207，比左图注的 208 更小；左图注不能借用它。
        self.assertEqual(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "reference."), 211.0)
        self.assertEqual(crop_figures.anchor_bottom(W, words, 199.0, 320.0, "reference."), 210.0)

    def test_no_cross_column_evidence_does_not_fall_back_to_other_column(self):
        words = [word(56.0, 200.0, "Figure"), word(96.0, 200.0, "1."),
                 word(320.0, 220.0, "reference.")]
        self.assertIsNone(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "reference."))

    def test_full_width_caption_cross_column_hit_and_missing_token(self):
        line = [word(56.0 + 40.0 * i, 200.0, "caption") for i in range(9)]
        line.append(word(416.0, 200.0, "reference."))
        self.assertEqual(crop_figures.anchor_bottom(W, line, 200.0, 56.0, "reference."), 211.0)
        self.assertIsNone(crop_figures.anchor_bottom(W, line, 200.0, 56.0, "no-such-token"))


class ParamValidationTest(unittest.TestCase):
    """参数校验：--dpi 须为正整数、解析后 anchors/boxes 不能为空，均在调用外部工具前报错。"""

    def test_positive_int_accepts_positive_and_rejects_rest(self):
        self.assertEqual(crop_figures.positive_int("200"), 200)
        for bad in ("0", "-5", "abc"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                crop_figures.positive_int(bad)

    def test_main_rejects_nonpositive_dpi_before_tool_lookup(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--pdf", "no_such.pdf",
             "--boxes", "1:2:1,2,3,4", "--dpi", "0"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("应为正整数", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_main_rejects_empty_parsed_anchors_or_boxes_before_tool_lookup(self):
        for flag, value in (("--anchors", ";"), ("--anchors", " "),
                            ("--boxes", " "), ("--boxes", ";")):
            with self.subTest(flag=flag, value=value):
                proc = subprocess.run(
                    [sys.executable, str(SCRIPT), "--pdf", "no_such.pdf",
                     flag, value],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("至少给 --anchors 或 --boxes", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertNotIn("未找到", proc.stderr)


class ToolPathTemplatesTest(unittest.TestCase):
    """MiKTeX 候选路径不得写死本机用户名（技能目录会同步到其他机器/账户）。"""

    def test_miktex_templates_do_not_hardcode_home(self):
        home = os.path.expanduser("~").lower()
        if len(home) <= 3:  # 例如 "/" 的极端 HOME，跳过避免误报
            self.skipTest("HOME 过短，无法判断")
        for template in crop_figures.MIKTEX_TEMPLATES:
            self.assertNotIn(home, template.lower())


if __name__ == "__main__":
    unittest.main()
