# -*- coding: utf-8 -*-
"""models.py 的单测：清单解析、路由集合比对与退出码（纯本地，不联网）。"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import models

SAMPLE = """# 清单
| 路由 | 计费·配额·网络 | 适用 / 不适用 | 备注（实测日期） |
|---|---|---|---|
| `provider-a/model-1` | 免费；配额；内网 | 适用：常规任务；不适用：大扇出 | 实测（YYYY-MM-DD） |
| `provider-b/model-2` | 订阅；限额；公网 | 适用：复杂任务；不适用：长时间大扇出 | — |
| `provider-c/model-3` | 按量付费；需确认；公网 | 适用：—；不适用：不推荐 | 不用 |
"""


def write(tmp: Path, text: str, name: str = "LOCAL_MODELS.md") -> Path:
    path = tmp / name
    path.write_text(text, encoding="utf-8", newline="")
    return path


class ParseRoutesTests(unittest.TestCase):
    def test_parses_routes_in_order(self):
        routes, issues = models.parse_routes(SAMPLE)
        self.assertEqual(issues, [])
        self.assertEqual(routes, [
            "provider-a/model-1", "provider-b/model-2", "provider-c/model-3"])

    def test_bad_route_and_duplicate_reported(self):
        text = SAMPLE.replace("| `provider-b/model-2` |", "| `provider-a/model-1` |", 1)
        text = text.replace("| `provider-c/model-3` |", "| provider-c/model-3 |", 1)
        routes, issues = models.parse_routes(text)
        self.assertTrue(any("路由重复" in i for i in issues), issues)
        self.assertTrue(any("不是反引号包裹的 `provider/model`" in i for i in issues), issues)
        self.assertEqual(routes, ["provider-a/model-1"])

    def test_column_count_mismatch_and_missing_table(self):
        routes, issues = models.parse_routes(SAMPLE.replace("| 不用 |", "| 不用 | 多一列 |", 1))
        self.assertEqual(len(routes), 3)
        self.assertTrue(any("第 3 行有 5 列，表头有 4 列" in i for i in issues), issues)
        with self.assertRaises(models.ListError):
            models.parse_routes("# 没有表格\n")
        with self.assertRaises(models.ListError):
            models.parse_routes("| 名称 | 值 |\n|---|---|\n| a | b |\n")

    def test_uses_first_table_whose_header_has_route(self):
        other = "| 名称 | 值 |\n|---|---|\n| a | b |\n\n"
        routes, issues = models.parse_routes(other + SAMPLE)
        self.assertEqual(issues, [])
        self.assertEqual(len(routes), 3)

    def test_crlf_is_parsed(self):
        routes, issues = models.parse_routes(SAMPLE.replace("\n", "\r\n"))
        self.assertEqual(issues, [])
        self.assertEqual(routes, [
            "provider-a/model-1", "provider-b/model-2", "provider-c/model-3"])

    def test_example_template_header_is_exactly_four_columns(self):
        example = Path(__file__).resolve().parent.parent / "LOCAL_MODELS.example.md"
        header = next(line for line in example.read_text(encoding="utf-8").splitlines()
                      if line.startswith("|"))
        cells = [cell.strip() for cell in header.strip().strip("|").split("|")]
        self.assertEqual(cells, ["路由", "计费·配额·网络", "适用 / 不适用", "备注（实测日期）"])


class CrossCheckTests(unittest.TestCase):
    def test_reports_missing_and_extra_once_each(self):
        listed = ["provider-a/model-1", "provider-b/model-2", "provider-c/model-3"]
        online = ["provider-a/model-1", "provider-b/model-2", "new-co/m1"]
        issues = models.cross_check(listed, online)
        self.assertEqual(issues, [
            "清单有、线上无: provider-c/model-3",
            "线上有、清单无: new-co/m1",
        ])

    def test_consistent_set_has_no_issues(self):
        routes = ["provider-a/model-1", "provider-b/model-2"]
        self.assertEqual(models.cross_check(routes, list(reversed(routes))), [])


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = write(self.dir, SAMPLE)
        self.routes = ["provider-a/model-1", "provider-b/model-2", "provider-c/model-3"]

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = models.main(argv)
        return code, out.getvalue()

    def test_matching_routes_exit_zero(self):
        code, out = self.run_cli(["check", "--file", str(self.path), "--routes", *self.routes])
        self.assertEqual(code, 0)
        self.assertIn("3 条路由，格式无误，与线上路由一致", out)

    def test_missing_and_extra_routes_each_reported_once(self):
        code, out = self.run_cli(["check", "--file", str(self.path), "--routes",
                                  "provider-a/model-1", "provider-b/model-2", "new-co/m1"])
        self.assertEqual(code, 1)
        self.assertEqual(out.count("清单有、线上无: provider-c/model-3"), 1)
        self.assertEqual(out.count("线上有、清单无: new-co/m1"), 1)
        self.assertNotIn("清单有、线上无: provider-a/model-1", out)

    def test_routes_takes_space_separated_values_only(self):
        code, out = self.run_cli(["check", "--file", str(self.path), "--routes", "provider-a/model-1"])
        self.assertEqual(code, 1)
        self.assertEqual(out.count("清单有、线上无:"), 2)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            models.main(["check", "--file", str(self.path), "--routes"])
        self.assertEqual(ctx.exception.code, 2)

    def test_missing_file_exits_two(self):
        code, out = self.run_cli(["check", "--file", str(self.dir / "nope.md")])
        self.assertEqual(code, 2)
        self.assertIn("读取清单失败", out)

    def test_format_problem_exits_one(self):
        bad = write(self.dir, SAMPLE.replace("| `provider-b/model-2` |", "| `provider-b` |", 1), "bad.md")
        code, out = self.run_cli(["check", "--file", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("不是反引号包裹的 `provider/model`", out)


if __name__ == "__main__":
    unittest.main()
