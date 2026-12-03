#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""crop_figures.py 的单元测试（纯本地：不调用 pdftotext/pdftoppm，不联网）。

运行:
  cd ~/.dsh/skills/paper-translation
  python -m unittest discover -s scripts -p "test_*.py"
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import crop_figures  # noqa: E402

W = 612.0  # A4/Letter 双栏页宽（pt）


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
        words = [
            (56.0, 200.0, 116.0, 210.0, "reference."),   # 左栏（与图注同栏）
            (320.0, 190.0, 380.0, 196.0, "reference."),  # 右栏，yMax 更小
        ]
        self.assertEqual(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "reference."), 213.0)

    def test_falls_back_to_other_column_and_returns_none_when_missing(self):
        words = [(320.0, 210.0, 380.0, 216.0, "reference.")]  # 整页宽图注：末词落在右栏
        self.assertEqual(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "reference."), 219.0)
        self.assertIsNone(crop_figures.anchor_bottom(W, words, 200.0, 56.0, "no-such-token"))


if __name__ == "__main__":
    unittest.main()
