"""zc.py 纯逻辑回归测试（stdlib-only；不连接 Zotero、不联网）。

覆盖：回滚白名单 `build_revert_patch`、非交互 stdin 的 `confirm()`、提案筛选 `select_proposals`。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import zc
import zc_pdf
import zc_sources


class BuildRevertPatchTest(unittest.TestCase):
    """applied-*.json 可能被手工改过：回滚只能写白名单字段，其余字段告警忽略。"""

    def test_only_whitelist_fields_are_reverted(self):
        log = {"key": "K1", "old": {
            "title": "Old Title", "extra": "DOI: 10.1/x", "citationKey": "Lu2021a",
            "accessDate": "2026-01-01", "key": "K1", "version": 7,
        }}
        patch, ignored = zc.build_revert_patch(log, {"title": "New Title"}, 8)
        self.assertEqual(patch, {"key": "K1", "version": 8, "title": "Old Title"})
        self.assertEqual(set(ignored), {"extra", "citationKey", "accessDate", "key", "version"})

    def test_creators_and_item_type_are_restored(self):
        log = {"key": "K2", "old": {
            "itemType": "journalArticle",
            "creators": [{"creatorType": "author", "firstName": "San", "lastName": "Lu"}],
        }}
        cur = {"itemType": "preprint",
               "creators": [{"creatorType": "author", "firstName": "Ning", "lastName": "Kang"}]}
        patch, ignored = zc.build_revert_patch(log, cur, 9)
        self.assertEqual(patch.get("itemType"), "journalArticle")
        self.assertEqual(patch.get("creators"),
                         [{"creatorType": "author", "firstName": "San", "lastName": "Lu"}])
        self.assertEqual(ignored, [])

    def test_no_writable_field_returns_none(self):
        log = {"key": "K3", "old": {"extra": "x", "citationKey": "Y", "accessDate": "z"}}
        patch, ignored = zc.build_revert_patch(log, {}, 3)
        self.assertIsNone(patch)
        self.assertEqual(set(ignored), {"extra", "citationKey", "accessDate"})

    def test_non_string_whitelist_value_is_ignored(self):
        log = {"key": "K4", "old": {"title": ["not", "a", "string"], "extra": "x"}}
        patch, ignored = zc.build_revert_patch(log, {"title": "current"}, 4)
        self.assertIsNone(patch)
        self.assertEqual(set(ignored), {"title", "extra"})

    def test_invalid_creators_are_ignored_not_partially_written(self):
        # 日志被人工改坏时不能静默丢/降级作者项（否则会回滚成残缺作者列表）
        log = {"key": "K6", "old": {"creators": [
            {"creatorType": "author", "firstName": "San", "lastName": "Lu"},
            {"creatorType": "author", "firstName": "OnlyFirst"},
            "junk",
        ]}}
        patch, ignored = zc.build_revert_patch(log, {"creators": []}, 6)
        self.assertIsNone(patch)
        self.assertTrue(any(g.startswith("creators") for g in ignored))

    def test_unchanged_whitelist_field_is_not_patched(self):
        patch, ignored = zc.build_revert_patch({"key": "K5", "old": {"title": "Same"}},
                                               {"title": "Same"}, 5)
        self.assertIsNone(patch)
        self.assertEqual(ignored, [])


class OpenAlexAuthorNamesTest(unittest.TestCase):
    """OpenAlex display_name 是消歧产物，不能当证据；raw 缺失时不比对姓名。"""

    def test_only_raw_names_are_used(self):
        src = {"authors": [{"raw": "San Lu", "display": "S. Lu"}]}
        self.assertEqual(zc_sources._author_names_openalex(src), ["San Lu"])

    def test_missing_raw_disables_comparison_instead_of_using_display(self):
        src = {"authors": [{"raw": "", "display": "Ning bo Kang"},
                           {"raw": "San Lu", "display": "S. Lu"}]}
        self.assertEqual(zc_sources._author_names_openalex(src), [])


class ConfirmTest(unittest.TestCase):
    """非交互 stdin 下 input() 抛 EOFError：confirm 必须返回 False 并提示 --yes，不能 traceback。"""

    def test_eof_returns_false_and_hints_yes(self):
        buf = io.StringIO()
        with mock.patch("builtins.input", side_effect=EOFError), contextlib.redirect_stdout(buf):
            self.assertFalse(zc.confirm("继续？[y/N] "))
        self.assertIn("--yes", buf.getvalue())

    def test_yes_and_no(self):
        with mock.patch("builtins.input", return_value=" Y "):
            self.assertTrue(zc.confirm("继续？[y/N] "))
        with mock.patch("builtins.input", return_value="no"):
            self.assertFalse(zc.confirm("继续？[y/N] "))

    def test_keyboard_interrupt_propagates_to_main(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                zc.confirm("继续？[y/N] ")


class SelectProposalsTest(unittest.TestCase):
    @staticmethod
    def _run(proposals, **kwargs):
        args = dict(only=set(), skip=set(), min_confidence="low", fields=set())
        args.update(kwargs)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = zc.select_proposals(proposals, **args)
        return out, buf.getvalue()

    @staticmethod
    def _p(key, **kwargs):
        return {"key": key, **kwargs}

    def test_keep_is_skipped_and_counted(self):
        out, text = self._run([self._p("K1", decision="keep"),
                               self._p("K2", decision="update", confidence="high")])
        self.assertEqual([p["key"] for p in out], ["K2"])
        self.assertIn("decision=keep 的提案 1 条", text)

    def test_invalid_decision_is_skipped(self):
        out, text = self._run([self._p("K1", decision="maybe"), self._p("K2")])
        self.assertEqual([p["key"] for p in out], ["K2"])
        self.assertIn("decision 非法", text)

    def test_fields_filter(self):
        out, _ = self._run([
            self._p("K1", fields={"title": "T"}),
            self._p("K2", creators=[{"creatorType": "author", "name": "X"}]),
            self._p("K3", fields={"pages": "1"}),
        ], fields={"title"})
        self.assertEqual([p["key"] for p in out], ["K1"])

    def test_min_confidence_filter(self):
        out, _ = self._run([
            self._p("K1", confidence="low"),
            self._p("K2", confidence="medium"),
            self._p("K3", confidence="high"),
        ], min_confidence="high")
        self.assertEqual([p["key"] for p in out], ["K3"])

    def test_non_string_key_is_skipped(self):
        out, text = self._run([self._p(123), self._p("K2", confidence="high")])
        self.assertEqual([p["key"] for p in out], ["K2"])
        self.assertIn("缺少字符串 key", text)

    def test_non_string_citekey_is_ignored_not_crash(self):
        out, text = self._run([self._p("K1", citekey=5), self._p("K2")])
        self.assertEqual([p["key"] for p in out], ["K1", "K2"])
        self.assertIn("非字符串 citekey", text)


class CitekeySourceLabelTest(unittest.TestCase):
    """写后校验的 citekey 来源说明必须按实际取到值的来源统计，而不是看 BBT 是否可用。"""

    def test_bbt_only(self):
        self.assertEqual(zc.citekey_source_label(["K1"], {"K1": "Lu2021a"}, {}), "BBT")

    def test_bbt_available_but_no_key_falls_back_to_item_field(self):
        # 历史缺陷：bbt_ok=True 就写死「BBT」，即使 citationkey 调用没返回、实际用的是条目字段
        self.assertEqual(
            zc.citekey_source_label(["K1"], {}, {"K1": "Lu2021a"}), "Zotero citationKey 字段")

    def test_mixed_sources(self):
        label = zc.citekey_source_label(["K1", "K2"], {"K1": "Lu2021a"}, {"K2": "Kang2020"})
        self.assertIn("BBT", label)
        self.assertIn("citationKey", label)

    def test_no_source(self):
        self.assertEqual(zc.citekey_source_label(["K1"], {}, {}), "无（无法校验）")

    def test_blank_values_count_as_missing(self):
        self.assertEqual(zc.citekey_source_label(["K1"], {"K1": "  "}, {}), "无（无法校验）")


class RevertLogGuardTest(unittest.TestCase):
    """applied-*.json 可能被人工改过：缺 key 的条目应跳过并提示，不能 KeyError traceback。"""

    def test_items_without_key_are_skipped_instead_of_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "applied-20261205-000000000.json"
            log.write_text(json.dumps({"items": [{"old": {"title": "T"}}, "not-a-dict"]}),
                           encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = zc.cmd_revert(SimpleNamespace(log=str(log), out="", dry_run=True, yes=True))
        text = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("缺少字符串 key", text)
        self.assertIn("没有可回滚的条目", text)


class PdfToolDetectionTest(unittest.TestCase):
    """pdftotext 探测不得硬编码本机用户名（技能目录可能同步到其他机器/账户）。"""

    def test_templates_do_not_hardcode_home_directory(self):
        home = os.path.expanduser("~").lower()
        if len(home) <= 3:  # 例如 "/" 之类的极端 HOME，跳过避免误报
            self.skipTest("HOME 过短，无法判断")
        for template in zc_pdf._TEMPLATES:
            self.assertNotIn(home, template.lower())

    @unittest.skipUnless(os.name == "nt", "仅 Windows 有 LOCALAPPDATA")
    def test_localappdata_template_expands(self):
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            self.skipTest("本机未设置 LOCALAPPDATA")
        expanded = [os.path.expandvars(t) for t in zc_pdf._TEMPLATES]
        self.assertTrue(any(p.startswith(local) for p in expanded))

    def test_find_pdftotext_returns_path_or_none(self):
        found = zc_pdf.find_pdftotext()
        self.assertTrue(found is None or isinstance(found, str))


class PrecheckSourceFailureTest(unittest.TestCase):
    """来源全部取证失败时必须在 hints、摘要行、退出码三处可见。

    历史缺陷（2026-12-08 Mac 运行报告 Issue 2）：_get 把网络错误转成 {"error"} 正常返回，
    build_hints 只跳过「缺失核心字段」提示，cmd_precheck 只看顶层 error → 断网时报「0 条差异」且退出 0。
    """

    DATA = {"itemType": "journalArticle", "DOI": "10.1038/nature12373", "title": "T",
            "pages": "1-2", "date": "2001-01-01", "volume": "1"}

    def test_build_hints_flags_all_sources_failed(self):
        err = {"error": "URLError: <urlopen error EOF occurred in violation of protocol>"}
        out = zc_sources.build_hints(self.DATA, crossref=err, openalex=err)
        sources = [h for h in out["hints"] if h["field"] == "sources"]
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["severity"], "warn")
        self.assertIn("URLError", sources[0]["note"])

    def test_404_is_listed_but_not_a_transport_failure(self):
        out = zc_sources.build_hints(self.DATA, crossref={"error": "Crossref HTTP 404"},
                                     openalex={"error": "OpenAlex HTTP 404"})
        sources = [h for h in out["hints"] if h["field"] == "sources"]
        self.assertEqual(len(sources), 1)  # 两源都 404：仍然可见
        self.assertIn("404", sources[0]["note"])
        desc = zc.unavailable_sources({"sources": {
            "crossref": {"error": "Crossref HTTP 404"},
            "openalex": {"error": "OpenAlex HTTP 404"}, "arxiv": None}})
        self.assertIn("crossref: Crossref HTTP 404", desc)
        self.assertFalse(zc.is_transport_failure(desc))  # 但不算取证失败，不影响退出码

    def test_one_live_source_is_not_a_failure(self):
        self.assertEqual(zc.unavailable_sources({"sources": {
            "crossref": {"title": "T"}, "openalex": {"error": "URLError: x"}, "arxiv": None}}), "")

    def test_nothing_attempted_is_not_a_failure(self):
        self.assertEqual(zc.unavailable_sources({"sources": {"crossref": None, "openalex": None, "arxiv": None}}), "")

    def test_all_attempted_failed_returns_description(self):
        desc = zc.unavailable_sources({"sources": {
            "crossref": {"error": "URLError: a"}, "openalex": {"error": "URLError: b"}, "arxiv": None}})
        self.assertIn("crossref: URLError: a", desc)
        self.assertIn("openalex: URLError: b", desc)
        self.assertTrue(zc.is_transport_failure(desc))

    def _item(self, key):
        return {"key": key, "citekey": key, "data": dict(self.DATA)}

    def _precheck(self, items, results_by_key):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "snapshot.json").write_text(
                json.dumps({"meta": {}, "items": items}), encoding="utf-8")
            buf = io.StringIO()
            with mock.patch.object(zc.zc_sources, "precheck_item",
                                   side_effect=lambda it, **_k: results_by_key[it["key"]]), \
                    contextlib.redirect_stdout(buf):
                rc = zc.cmd_precheck(SimpleNamespace(run=tmp, out="", concurrency=1,
                                                     limit=None, only="", no_arxiv=True))
            evidence = json.loads((Path(tmp) / "evidence.json").read_text(encoding="utf-8"))
        return rc, buf.getvalue(), evidence

    def _failed(self, key):
        err = {"error": "URLError: <urlopen error EOF occurred>"}
        return {"key": key, "citekey": key, "sources": {"crossref": err, "openalex": err, "arxiv": None},
                "hints": [{"field": "sources", "note": "Crossref/OpenAlex 都未取到数据", "severity": "warn"}],
                "style_diffs": []}

    def test_all_items_source_failed_exits_1(self):
        rc, text, evidence = self._precheck([self._item("K1")], {"K1": self._failed("K1")})
        self.assertEqual(rc, 1)
        self.assertIn("0 条有告警级差异", text)
        self.assertIn("1 条来源未取到数据", text)
        self.assertIn("✗ K1", text)
        self.assertIn("全部 1 条预检失败", text)
        self.assertNotIn("仅有 info", text)  # 来源失败的提示不能再被说成「中间名首字母之类的 info」
        self.assertEqual(evidence["meta"]["source_unavailable"], 1)

    def test_all_items_404_exits_0_but_is_visible(self):
        nf = {"error": "Crossref HTTP 404"}
        not_found = {"key": "K1", "citekey": "K1", "sources": {"crossref": nf, "openalex": nf, "arxiv": None},
                     "hints": [{"field": "sources", "note": "Crossref/OpenAlex 都未取到数据", "severity": "warn"}],
                     "style_diffs": []}
        rc, text, _evidence = self._precheck([self._item("K1")], {"K1": not_found})
        self.assertEqual(rc, 0)  # 404 = 该源无此 DOI，不算预检失败
        self.assertIn("1 条来源未取到数据", text)
        self.assertIn("✗ K1", text)
        self.assertNotIn("全部 1 条预检失败", text)

    def test_partial_source_failure_exits_0_but_is_counted(self):
        ok = {"key": "K2", "citekey": "K2", "sources": {"crossref": {"title": "Other"}, "openalex": None, "arxiv": None},
              "hints": [{"field": "title", "note": "标题与 crossref 不一致", "severity": "warn"}], "style_diffs": []}
        rc, text, evidence = self._precheck([self._item("K1"), self._item("K2")],
                                            {"K1": self._failed("K1"), "K2": ok})
        self.assertEqual(rc, 0)
        self.assertIn("1 条有告警级差异", text)
        self.assertIn("1 条来源未取到数据", text)
        self.assertNotIn("全部 2 条预检失败", text)
        self.assertEqual(evidence["meta"]["source_unavailable"], 1)


if __name__ == "__main__":
    unittest.main()
