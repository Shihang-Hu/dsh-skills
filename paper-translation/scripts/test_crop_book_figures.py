#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""crop_book_figures.py 的单元测试（纯本地：不调用 pdftotext/pdftoppm，不联网）。

运行:
  cd ~/.dsh/skills/paper-translation
  python -m unittest discover -s scripts -p "test_*.py"
"""
from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))

import crop_book_figures  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "crop_book_figures.py"
PAGE_W, PAGE_H = 612, 792


def word(x, y, text, w=30.0, h=9.0):
    return (x, y, x + w, y + h, text)


def page_words(lines):
    """lines: [(y, x0, [词文本...])] → 按行展开的词表（行内 x 每词 +36）。"""
    out = []
    for y, x0, texts in lines:
        x = x0
        for t in texts:
            out.append(word(x, y, t))
            x += 36.0
    return out


def indent_caption(y=200.0):
    """indent 式图注带：首词 x=90（栏首），带宽 440 > 380。"""
    return [
        (90.0, y, 124.0, y + 9, "Figure"),
        (128.0, y, 158.0, y + 9, "4.1"),
        (162.0, y, 340.0, y + 9, "Caption"),
        (344.0, y, 530.0, y + 9, "continued."),
    ]


def margin_caption(y=200.0):
    """margin 式图注带：首词 x=60（栏首），带宽 500 > 440。"""
    return [
        (60.0, y, 94.0, y + 9, "Figure"),
        (98.0, y, 128.0, y + 9, "5.2"),
        (132.0, y, 340.0, y + 9, "Caption"),
        (344.0, y, 560.0, y + 9, "long caption."),
    ]


def right_caption(y=200.0):
    """right 式图注带：同高左栏词形成合并带，右栏首词 x=312。"""
    return [
        (56.0, y, 290.0, y + 9, "Left-column body text"),
        (312.0, y, 346.0, y + 9, "Figure"),
        (350.0, y, 380.0, y + 9, "6.3"),
        (384.0, y, 540.0, y + 9, "Right caption."),
    ]


class ImportTest(unittest.TestCase):
    def test_import_works_under_redirected_stdout(self):
        # 回归：模块级 sys.stdout 包装在 StringIO/重定向下会 AttributeError
        with contextlib.redirect_stdout(io.StringIO()):
            module = importlib.reload(crop_book_figures)
        self.assertIs(module, crop_book_figures)
        self.assertTrue(hasattr(module, "fig_suffix"))


class FigSuffixTest(unittest.TestCase):
    def test_extracts_suffix_and_reports_bad_figno(self):
        log = []
        self.assertEqual(crop_book_figures.fig_suffix("4.12", log), "12")
        self.assertEqual(log, [])
        self.assertIsNone(crop_book_figures.fig_suffix("4", log))
        self.assertIn("图号应形如 4.1", log[-1])


class BandsTest(unittest.TestCase):
    def test_bands_group_by_height_and_keep_merged_band_intact(self):
        words = [
            (56.0, 100.0, 90.0, 108.0, "A"),
            (96.0, 100.5, 130.0, 108.5, "B"),
            (320.0, 100.2, 360.0, 108.2, "C"),  # 与左栏同高 → 仍属同一视觉行带
            (56.0, 112.0, 90.0, 120.0, "D"),
        ]
        bs = crop_book_figures.bands(words)
        self.assertEqual(len(bs), 2)
        y0, x0, x1, y1, ws = bs[0]
        self.assertAlmostEqual(y0, 100.0)
        self.assertAlmostEqual(x0, 56.0)   # 合并带的横向范围覆盖整页
        self.assertAlmostEqual(x1, 360.0)
        self.assertAlmostEqual(y1, 108.5)
        self.assertEqual([w[4] for w in ws], ["A", "B", "C"])

    def test_seg_returns_only_words_of_requested_column(self):
        band = (100.0, 56.0, 360.0, 108.0,
                [(56.0, 100.0, 90.0, 108.0, "L"), (320.0, 100.0, 360.0, 108.0, "R")])
        self.assertEqual([w[4] for w in crop_book_figures.seg(band, "indent")], ["L"])
        self.assertEqual([w[4] for w in crop_book_figures.seg(band, "right")], ["R"])


class FindCaptionTest(unittest.TestCase):
    def test_detects_indent_margin_and_right_styles(self):
        pages = [
            crop_book_figures.bands(indent_caption()),
            crop_book_figures.bands(margin_caption()),
            crop_book_figures.bands(right_caption()),
        ]
        cases = [("4.1", 1, "indent", 90.0, 530.0),
                 ("5.2", 2, "margin", 60.0, 560.0),
                 ("6.3", 3, "right", 312.0, 540.0)]
        for figno, page, style, x0, x1 in cases:
            with self.subTest(figno=figno):
                cands = crop_book_figures.find_caption(pages, figno)
                self.assertEqual(len(cands), 1)
                self.assertEqual(cands[0]["page"], page)
                self.assertEqual(cands[0]["bi"], 0)
                self.assertEqual(cands[0]["style"], style)
                self.assertEqual(cands[0]["x0"], x0)
                self.assertEqual(cands[0]["x1"], x1)
                self.assertEqual(cands[0]["y"], 200.0)

    def test_excludes_same_indent_continuation_line_but_keeps_single_word_label(self):
        # 上一行同缩进、≥4 词 → 视为续行/正文，排除
        prev = [
            (90.0, 185.0, 140.0, 194.0, "cont"),
            (144.0, 185.0, 190.0, 194.0, "line"),
            (194.0, 185.0, 240.0, 194.0, "words"),
            (244.0, 185.0, 290.0, 194.0, "here"),
        ]
        page = crop_book_figures.bands(prev + indent_caption())
        self.assertEqual(crop_book_figures.find_caption([page], "4.1"), [])
        # 上一行只有 1 词 → 单字图内标签，不触发续行排除
        label = [(90.0, 185.0, 150.0, 194.0, "a")]
        page = crop_book_figures.bands(label + indent_caption())
        self.assertEqual(len(crop_book_figures.find_caption([page], "4.1")), 1)


class CapBlockTest(unittest.TestCase):
    def test_extends_caption_block_and_estimates_pitch(self):
        lines = [(200.0, 90.0, ["Figure", "4.1", "Caption", "text."]),
                 (212.0, 90.0, ["caption", "line", "two", "here"]),
                 (224.0, 90.0, ["caption", "line", "three", "here"]),
                 (260.0, 90.0, ["body", "text", "far", "below"])]
        bs = crop_book_figures.bands(page_words(lines))
        cand = {"bi": 0, "x0": 90.0, "style": "indent"}
        out = crop_book_figures.cap_block(bs, cand)
        self.assertIs(out, cand)
        self.assertEqual(out["bottom"], 233.0)  # 第三行 yMax = 224+9
        self.assertEqual(out["pitch"], 12.0)

    def test_stops_when_continuation_indent_differs(self):
        lines = [(200.0, 90.0, ["Figure", "4.1", "Caption", "text."]),
                 (212.0, 120.0, ["indented", "differently", "here", "now"])]
        bs = crop_book_figures.bands(page_words(lines))
        cand = {"bi": 0, "x0": 90.0, "style": "indent"}
        out = crop_book_figures.cap_block(bs, cand)
        self.assertEqual(out["bottom"], 209.0)  # 只含图注行
        self.assertEqual(out["pitch"], 10.5)    # 无续行 → 默认行距


class CropByBoxTest(unittest.TestCase):
    def test_invalid_spec_returns_false_before_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = []
            ok = crop_book_figures.crop_by_box(
                "4.9", "13:312,244,556", "missing.pdf", tmp, "ch4", 200, {}, log, 10)
            self.assertFalse(ok)
            self.assertIn("--boxes 格式应为", log[-1])
            log = []
            ok = crop_book_figures.crop_by_box(
                "4.9", "13:312,244,556,320", "missing.pdf", tmp, "ch4", 200, {}, log, 10)
            self.assertFalse(ok)
            self.assertIn("超出 PDF 页数 10", log[-1])


class MainBoxesTest(unittest.TestCase):
    def test_bad_boxes_item_prints_error_and_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--pdf", str(Path(tmp) / "no.pdf"),
                 "--figs", "4.1", "--out", str(Path(tmp) / "out"), "--boxes", "badbox"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("--boxes 格式应为", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_valid_boxes_are_passed_through_to_crop_by_box(self):
        captured = {}

        def fake_crop_by_box(figno, spec, *args, **kwargs):
            captured[figno] = spec
            return True

        argv = ["crop_book_figures.py", "--pdf", "x.pdf", "--figs", "4.1",
                "--boxes", "4.1:13:312,244,556,320"]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            argv += ["--out", tmp]
            with mock.patch.object(crop_book_figures, "find_tool", return_value="dummy"), \
                    mock.patch.object(crop_book_figures, "parse_words", return_value=[]), \
                    mock.patch.object(crop_book_figures, "crop_by_box",
                                      side_effect=fake_crop_by_box), \
                    mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as ctx:
                crop_book_figures.main()
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(captured, {"4.1": "13:312,244,556,320"})
        self.assertIn("产出 1/1", out.getvalue())

    def test_boxes_figno_not_listed_in_figs_is_merged_and_processed(self):
        captured = {}

        def fake_crop_by_box(figno, spec, *args, **kwargs):
            captured[figno] = spec
            return True

        argv = ["crop_book_figures.py", "--pdf", "x.pdf", "--figs", "4.1",
                "--boxes", "4.1:13:312,244,556,320;4.9:14:100,200,500,300"]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            argv += ["--out", tmp]
            with mock.patch.object(crop_book_figures, "find_tool", return_value="dummy"), \
                    mock.patch.object(crop_book_figures, "parse_words", return_value=[]), \
                    mock.patch.object(crop_book_figures, "crop_by_box",
                                      side_effect=fake_crop_by_box), \
                    mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as ctx:
                crop_book_figures.main()
        text = out.getvalue()
        self.assertEqual(ctx.exception.code, 0, text)
        self.assertEqual(captured, {"4.1": "13:312,244,556,320",
                                    "4.9": "14:100,200,500,300"})
        self.assertIn("图4.9", text)
        self.assertIn("一并处理", text)
        self.assertIn("产出 2/2", text)

    def test_unlisted_boxes_figno_is_validated_and_failures_are_counted(self):
        captured = {}

        def fake_crop_by_box(figno, spec, *args, **kwargs):
            captured[figno] = spec
            return figno != "4.9"

        argv = ["crop_book_figures.py", "--pdf", "x.pdf", "--figs", "4.1",
                "--boxes", "4.1:13:312,244,556,320;4.9:14:100,200,500,300;bad:14:1,2,3,4"]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            argv += ["--out", tmp]
            with mock.patch.object(crop_book_figures, "find_tool", return_value="dummy"), \
                    mock.patch.object(crop_book_figures, "parse_words", return_value=[]), \
                    mock.patch.object(crop_book_figures, "crop_by_box",
                                      side_effect=fake_crop_by_box), \
                    mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as ctx:
                crop_book_figures.main()
        text = out.getvalue()
        self.assertEqual(ctx.exception.code, 1, text)
        self.assertEqual(captured, {"4.1": "13:312,244,556,320",
                                    "4.9": "14:100,200,500,300"})
        self.assertIn("图bad: ✘ 图号应形如 4.1", text)
        self.assertIn("产出 1/3", text)
        self.assertIn("未产出: ['4.9', 'bad']", text)

    def test_main_rejects_empty_figs_even_with_boxes(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--pdf", str(Path(tmp) / "no.pdf"),
                 "--figs", "", "--out", str(Path(tmp) / "out"),
                 "--boxes", "4.9:13:100,200,500,300"],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("--figs", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


def right_caption_words(y=300.0):
    """右栏图注（Figure 4.2，x0≈312、x1≈556）：用于裁切行为测试。"""
    return [
        (312.0, y, 352.0, y + 10, "Figure"),
        (356.0, y, 386.0, y + 10, "4.2"),
        (390.0, y, 440.0, y + 10, "Caption"),
        (444.0, y, 556.0, y + 10, "text."),
    ]


def draw_stripes(draw, x0, x1, y0, y1, step=4, thick=2):
    """画横条纹模拟图面（填充率适中，便于通过三项自验）。"""
    for yy in range(int(y0), int(y1), step):
        draw.rectangle([x0, yy, x1, min(yy + thick - 1, y1 - 1)], fill=0)


class RightStyleCropTest(unittest.TestCase):
    """右栏图注的裁切：右栏图不并入左栏正文；墨迹跨中缝时按通栏图扩到整页宽。"""

    def _crop(self, draw_page, dpi=72):
        S = dpi / 72.0
        with tempfile.TemporaryDirectory() as tmp:
            img = Image.new("L", (int(round(PAGE_W * S)), int(round(PAGE_H * S))), 255)
            draw_page(ImageDraw.Draw(img), S)
            src = os.path.join(tmp, "page.png")
            img.save(src)
            ink = np.asarray(img) < 245
            bands_all = [crop_book_figures.bands(right_caption_words())]
            log = []
            with mock.patch.object(crop_book_figures, "render", return_value=(ink, src)):
                ok = crop_book_figures.crop_one(
                    "4.2", bands_all, "nopdf", tmp, "ch4", dpi,
                    {"pdftoppm": "x", "tmp": tmp}, log)
            self.assertTrue(ok, log)
            out = os.path.join(tmp, "ch4_fig2.png")
            with Image.open(out) as im:
                return im.size, S

    def test_right_column_figure_excludes_left_body_text(self):
        def draw(d, S):
            for y in range(120, 292, 22):
                d.rectangle([56 * S, y * S, 290 * S, (y + 11) * S], fill=0)  # 左栏正文
            draw_stripes(d, 312 * S, 555 * S, 160 * S, 280 * S)            # 右栏图

        (width, height), S = self._crop(draw)
        self.assertLess(width, 300 * S, "右栏图不应包含左栏正文")
        self.assertGreaterEqual(height, 40 * S)

    def test_full_width_figure_expands_across_gutter(self):
        def draw(d, S):
            for y in range(110, 166, 22):
                d.rectangle([56 * S, y * S, 290 * S, (y + 11) * S], fill=0)  # 图上方左栏正文
            draw_stripes(d, 80 * S, 555 * S, 200 * S, 320 * S)             # 跨中缝的通栏图

        (width, _), S = self._crop(draw)
        self.assertGreater(width, 450 * S, "通栏图应扩到整页宽")

    def test_high_dpi_does_not_scan_into_header(self):
        """回归：上界扫描下界是 pt 换算像素，dpi≠72 时不能把页眉当成图顶。"""
        def draw(d, S):
            d.rectangle([56 * S, 18 * S, 556 * S, 24 * S], fill=0)         # 页眉横线
            for y in range(120, 292, 22):
                d.rectangle([56 * S, y * S, 290 * S, (y + 11) * S], fill=0)  # 左栏正文
            draw_stripes(d, 312 * S, 555 * S, 160 * S, 280 * S)            # 右栏图

        (width, height), S = self._crop(draw, dpi=200)
        self.assertLess(width, 300 * S)
        self.assertGreaterEqual(height, 40 * S)


class LayoutScalingTest(unittest.TestCase):
    """版式阈值随页面宽度等比缩放：同一图注在 500pt 宽页面仍能识别（612pt 下不能）。"""

    def test_find_caption_scales_with_page_width(self):
        words = [(250.0, 200.0, 290.0, 210.0, "Figure"),
                 (294.0, 200.0, 324.0, 210.0, "2.1"),
                 (328.0, 200.0, 450.0, 210.0, "Caption")]
        pages = [crop_book_figures.bands(words)]
        self.assertEqual(crop_book_figures.find_caption(pages, "2.1"), [])  # 612pt 标定下不在右栏
        cands = crop_book_figures.find_caption(pages, "2.1", page_widths=[500.0])
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["style"], "right")


class ParamValidationTest(unittest.TestCase):
    """参数校验：--figs 不能为空、--dpi 须为正整数，均在调用外部工具前报错退出。"""

    def test_positive_int_accepts_positive_and_rejects_rest(self):
        self.assertEqual(crop_book_figures.positive_int("200"), 200)
        for bad in ("0", "-5", "abc"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                crop_book_figures.positive_int(bad)

    def test_main_rejects_empty_figs(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--pdf", str(Path(tmp) / "no.pdf"),
                 "--figs", "", "--out", str(Path(tmp) / "out")],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("--figs", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_main_rejects_nonpositive_dpi(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--pdf", str(Path(tmp) / "no.pdf"),
                 "--figs", "4.1", "--dpi", "0", "--out", str(Path(tmp) / "out")],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("应为正整数", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


class ToolPathTemplatesTest(unittest.TestCase):
    """MiKTeX 候选路径不得写死本机用户名（技能目录会同步到其他机器/账户）。"""

    def test_miktex_templates_do_not_hardcode_home(self):
        home = os.path.expanduser("~").lower()
        if len(home) <= 3:  # 例如 "/" 的极端 HOME，跳过避免误报
            self.skipTest("HOME 过短，无法判断")
        for template in crop_book_figures.MIKTEX_TEMPLATES:
            self.assertNotIn(home, template.lower())


if __name__ == "__main__":
    unittest.main()
