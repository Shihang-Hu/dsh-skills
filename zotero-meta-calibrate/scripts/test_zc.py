"""zc.py 纯逻辑回归测试（stdlib-only；不连接 Zotero、不联网）。

覆盖：回滚白名单 `build_revert_patch`、非交互 stdin 的 `confirm()`、提案筛选 `select_proposals`、
apply 写后 CSL 覆盖与失败可见性、precheck 失败分类。
"""
from __future__ import annotations

import contextlib
import copy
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

    def test_non_string_creator_fields_are_ignored(self):
        cases = [
            [{"creatorType": 5, "firstName": "A", "lastName": "B"}],
            [{"creatorType": "author", "firstName": 5, "lastName": "B"}],
            [{"creatorType": "author", "firstName": "A", "lastName": "B", "name": 5}],
        ]
        for bad in cases:
            with self.subTest(bad=bad):
                patch, ignored = zc.build_revert_patch(
                    {"key": "K7", "old": {"creators": bad}}, {"creators": []}, 7)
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


class NameTokenDiffTest(unittest.TestCase):
    """只有单字母首字母才是缩写风格；任意词前缀（Li/Liu、Chen/Cheng）是真实差异。"""

    def test_single_letter_initial_stays_style(self):
        for cur, src in (("P Lu", "Philip Lu"), ("J. Lu", "John Lu")):
            with self.subTest(cur=cur, src=src):
                diff = zc_sources._token_diff(cur, src)
                self.assertIsNotNone(diff)
                self.assertEqual(diff["kind"], "style")

    def test_surname_prefix_is_a_real_diff(self):
        for cur, src in (("Wei Li", "Wei Liu"), ("Ying Chen", "Ying Cheng"),
                         ("A Smith", "A Smit")):
            with self.subTest(cur=cur, src=src):
                diff = zc_sources._token_diff(cur, src)
                self.assertIsNotNone(diff)
                self.assertEqual(diff["kind"], "diff")

    def test_build_hints_warns_instead_of_style_for_prefix_surname(self):
        data = {"title": "T", "date": "2024", "volume": "1", "issue": "1",
                "pages": "1-2", "DOI": "10.1000/x",
                "creators": [{"creatorType": "author", "firstName": "Wei", "lastName": "Li"}]}
        crossref = {"title": "T", "authors": [{"given": "Wei", "family": "Liu"}],
                    "volume": "1", "issue": "1", "page": "1-2", "issued": "2024",
                    "doi": "10.1000/x"}
        out = zc_sources.build_hints(data, crossref=crossref, openalex=None)
        self.assertEqual(out["style_diffs"], [])
        self.assertTrue(any(h["field"] == "creators" and h["severity"] == "warn"
                            for h in out["hints"]))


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


class ApplyRenderValidationTest(unittest.TestCase):
    """cmd_apply：写入成功但 BBT CSL 未覆盖已改 creators 时，不能静默算校验通过。"""

    PROPOSAL = {
        "key": "K1", "version": 7, "citekey": "Lu2021a", "confidence": "high",
        "evidence": [{"field": "creators", "source": "https://example.invalid"}],
    }

    def _proposal(self, **extra):
        proposal = copy.deepcopy(self.PROPOSAL)
        proposal.update(extra)
        return proposal

    def _run_apply(self, proposal, *, export_csl, bbt_ok=True):
        state = {"version": 7, "data": {
            "key": "K1", "version": 7, "itemType": "journalArticle", "title": "Old Title",
            "creators": [{"creatorType": "author", "firstName": "Ning", "lastName": "Kang"}],
        }}
        writes = []

        class FakeZ:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def ping(self):
                return "server-id"

            def items_by_keys(self, keys):
                return [{"key": "K1", "version": state["version"],
                         "data": copy.deepcopy(state["data"])}]

        class FakeBbt:
            def available(self):
                return bbt_ok

            def citation_keys(self, keys):
                return {"K1": "Lu2021a"} if bbt_ok else {}

            def export_csl_json(self, citekeys):
                return copy.deepcopy(export_csl) if bbt_ok else {}

        def fake_write(z, patches):
            writes.extend(p["key"] for p in patches)
            for p in patches:
                state["data"].update(copy.deepcopy(
                    {k: v for k, v in p.items() if k not in ("key", "version")}))
            state["version"] += 1
            state["data"]["version"] = state["version"]
            return {"success": {p["key"]: p["key"] for p in patches},
                    "unchanged": {}, "failed": {}}

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "snapshot.json").write_text(json.dumps(
                {"meta": {"library_version": 7},
                 "items": [{"key": "K1", "version": 7, "citekey": "Lu2021a"}]}),
                encoding="utf-8")
            (d / "proposal.json").write_text(json.dumps(proposal), encoding="utf-8")
            args = SimpleNamespace(
                run=tmp, proposals=str(d / "proposal.json"), only="", skip="",
                min_confidence="low", fields="", allow_type_change=False,
                allow_clear=False, allow_url_change=False, dry_run=False,
                yes=True, out=str(d / "out"))
            buf = io.StringIO()
            with mock.patch.object(zc.zz, "ZoteroLocal", FakeZ), \
                    mock.patch.object(zc.zc_bbt, "Bbt", FakeBbt), \
                    mock.patch.object(zc.zz, "write_items_chunked", fake_write), \
                    contextlib.redirect_stdout(buf):
                rc = zc.cmd_apply(args)
            logs = sorted((d / "out").glob("applied-*.json"))
            log = json.loads(logs[0].read_text(encoding="utf-8")) if logs else None
        return rc, buf.getvalue(), log, state, writes

    def test_missing_csl_for_changed_creators_is_written_but_unverified(self):
        creators = [{"creatorType": "author", "firstName": "Ning bo", "lastName": "Kang"}]
        for export_csl in ({}, {"OtherKey": {"id": "OtherKey"}}):
            with self.subTest(export_csl=export_csl):
                rc, text, log, state, writes = self._run_apply(
                    self._proposal(creators=creators), export_csl=export_csl)
                self.assertEqual(rc, 1)
                self.assertEqual(writes, ["K1"])
                self.assertEqual(log["status"], "written")
                self.assertEqual(log["results"]["success"], {"K1": "K1"})
                self.assertIn("CSL", "；".join(log["render_skipped"]["K1"]))
                self.assertEqual(log["render_issues"], {})
                self.assertIn("BBT 渲染校验未完成", text)
                self.assertIn("写入已成功", text)
                self.assertIn("K1", text)
                self.assertEqual(state["data"]["creators"], creators)

    def test_missing_csl_for_title_only_change_warns_without_nonzero_exit(self):
        rc, text, log, state, _writes = self._run_apply(
            self._proposal(fields={"title": "New Title"}), export_csl={})
        self.assertEqual(rc, 0)
        self.assertEqual(log["status"], "written")
        self.assertIn("K1", log["render_skipped"])
        self.assertEqual(log["render_issues"], {})
        self.assertIn("BBT 渲染校验未完成", text)
        self.assertNotIn("按写后校验异常计", text)
        self.assertEqual(state["data"]["title"], "New Title")

    def test_complete_csl_coverage_keeps_success_log_semantics(self):
        creators = [{"creatorType": "author", "firstName": "Ning bo", "lastName": "Kang"}]
        export_csl = {"Lu2021a": {
            "id": "Lu2021a",
            "author": [{"family": "Kang", "given": "Ning bo"}],
        }}
        rc, text, log, _state, _writes = self._run_apply(
            self._proposal(creators=creators), export_csl=export_csl)
        self.assertEqual(rc, 0)
        self.assertEqual(log["status"], "written")
        self.assertEqual(log["render_skipped"], {})
        self.assertEqual(log["render_issues"], {})
        self.assertNotIn("BBT 渲染校验未完成", text)

    def test_bbt_unavailable_records_skip_but_keeps_existing_degraded_exit(self):
        creators = [{"creatorType": "author", "firstName": "Ning bo", "lastName": "Kang"}]
        rc, text, log, _state, _writes = self._run_apply(
            self._proposal(creators=creators), export_csl={}, bbt_ok=False)
        self.assertEqual(rc, 0)
        self.assertEqual(log["status"], "written")
        self.assertIn("BBT 不可用", "；".join(log["render_skipped"]["K1"]))
        self.assertIn("BBT 渲染校验未完成", text)

    def test_zero_exit_with_render_skipped_prints_unverified_notice(self):
        rc, text, log, _state, _writes = self._run_apply(
            self._proposal(fields={"title": "New Title"}), export_csl={})
        self.assertEqual(rc, 0)
        self.assertTrue(log["render_skipped"])
        self.assertIn("本次退出码 0", text)
        self.assertIn("不得视为已校验", text)

    def test_nonzero_exit_with_render_skipped_omits_zero_exit_notice(self):
        creators = [{"creatorType": "author", "firstName": "Ning bo", "lastName": "Kang"}]
        rc, text, _log, _state, _writes = self._run_apply(
            self._proposal(creators=creators), export_csl={})
        self.assertEqual(rc, 1)
        self.assertNotIn("本次退出码 0", text)

    def test_missing_evidence_warns_even_with_notes_without_blocking(self):
        for value in (None, []):
            with self.subTest(evidence=value):
                proposal = self._proposal(fields={"title": "New Title"}, notes="只有说明，没有可核对来源")
                if value is None:
                    proposal.pop("evidence", None)
                else:
                    proposal["evidence"] = value
                rc, text, log, state, writes = self._run_apply(proposal, export_csl={})
                self.assertEqual(rc, 0)
                self.assertEqual(writes, ["K1"])
                self.assertIn("无来源可追溯", text)
                self.assertIn("无来源可追溯", "；".join(log["items"][0]["warnings"]))
                self.assertEqual(state["data"]["title"], "New Title")

    def test_evidence_present_suppresses_unsourced_warning(self):
        rc, text, _log, _state, _writes = self._run_apply(
            self._proposal(fields={"title": "New Title"}), export_csl={})
        self.assertEqual(rc, 0)
        self.assertNotIn("无来源可追溯", text)

    def test_invalid_creator_type_is_skipped_without_traceback(self):
        bad = [{"creatorType": 5, "firstName": "A", "lastName": "B"}]
        rc, text, log, state, writes = self._run_apply(
            self._proposal(creators=bad), export_csl={})
        self.assertEqual(rc, 0)
        self.assertEqual(writes, [])
        self.assertIsNone(log)
        self.assertIn("提案无效", text)
        self.assertIn("creatorType 必须是字符串", text)
        self.assertEqual(state["data"]["creators"][0]["lastName"], "Kang")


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

    def test_non_string_creator_fields_are_skipped_in_cmd_revert(self):
        current_creators = [{"creatorType": "author", "firstName": "San", "lastName": "Lu"}]

        class FakeZ:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def items_by_keys(self, keys):
                return [{"key": "K1", "version": 8,
                         "data": {"creators": copy.deepcopy(current_creators)}}]

        log = {"versions_after": {"K1": 8}, "items": [{
            "key": "K1",
            "old": {"creators": [{"creatorType": 5, "firstName": "A", "lastName": "B"}]},
            "new": {"creators": current_creators},
        }]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "applied-20261214-000000000.json"
            path.write_text(json.dumps(log), encoding="utf-8")
            buf = io.StringIO()
            with mock.patch.object(zc.zz, "ZoteroLocal", FakeZ), contextlib.redirect_stdout(buf):
                rc = zc.cmd_revert(SimpleNamespace(log=str(path), out="", dry_run=True, yes=True))
        text = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("非法字段已忽略", text)
        self.assertIn("creators（作者项非法）", text)
        self.assertIn("没有需要回滚的条目", text)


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
        self.assertFalse(zc.is_transport_failure(desc, sources={
            "crossref": {"error": "Crossref HTTP 404"},
            "openalex": {"error": "OpenAlex HTTP 404"}, "arxiv": None}))

    def test_404_plus_transport_failure_is_not_downgraded(self):
        sources = {"crossref": {"error": "Crossref HTTP 404"},
                   "openalex": {"error": "URLError: offline"}, "arxiv": None}
        desc = zc.unavailable_sources({"sources": sources})
        self.assertTrue(zc.is_transport_failure(desc))
        self.assertTrue(zc.is_transport_failure(desc, sources=sources))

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
        rc, text, evidence = self._precheck([self._item("K1")], {"K1": not_found})
        self.assertEqual(rc, 0)  # 404 = 该源无此 DOI，不算预检失败
        self.assertIn("1 条来源未取到数据", text)
        self.assertIn("✗ K1", text)
        self.assertNotIn("全部 1 条预检失败", text)
        self.assertEqual(evidence["meta"]["source_unavailable"], 1)
        self.assertEqual(evidence["meta"]["errors"], 0)
        self.assertEqual(evidence["meta"]["failed"], 0)

    def _top_error(self, key):
        return {"key": key, "citekey": key, "error": "RuntimeError: boom", "hints": []}

    def test_mixed_top_error_and_source_failure_exits_1_and_counts_both(self):
        rc, text, evidence = self._precheck(
            [self._item("K1"), self._item("K2")],
            {"K1": self._top_error("K1"), "K2": self._failed("K2")})
        self.assertEqual(rc, 1)
        self.assertIn("✗ K1: 预检异常", text)
        self.assertIn("RuntimeError: boom", text)
        self.assertIn("1 条预检异常", text)
        self.assertIn("未取到结果合计 2 条", text)
        self.assertIn("全部 2 条预检失败", text)
        self.assertEqual(evidence["meta"]["source_unavailable"], 2)
        self.assertEqual(evidence["meta"]["errors"], 1)
        self.assertEqual(evidence["meta"]["failed"], 2)

    def test_all_items_404_plus_network_failure_exits_1(self):
        mixed = {"key": "K1", "citekey": "K1",
                 "sources": {"crossref": {"error": "Crossref HTTP 404"},
                             "openalex": {"error": "URLError: offline"}, "arxiv": None},
                 "hints": [{"field": "sources", "note": "Crossref/OpenAlex 都未取到数据", "severity": "warn"}],
                 "style_diffs": []}
        rc, text, evidence = self._precheck([self._item("K1")], {"K1": mixed})
        self.assertEqual(rc, 1)
        self.assertIn("全部 1 条预检失败", text)
        self.assertEqual(evidence["meta"]["source_unavailable"], 1)
        self.assertEqual(evidence["meta"]["errors"], 0)
        self.assertEqual(evidence["meta"]["failed"], 1)

    def test_partial_top_level_error_is_printed_without_all_failed_exit(self):
        ok = {"key": "K2", "citekey": "K2", "sources": {"crossref": {"title": "Other"}, "openalex": None, "arxiv": None},
              "hints": [{"field": "title", "note": "标题与 crossref 不一致", "severity": "warn"}], "style_diffs": []}
        rc, text, evidence = self._precheck(
            [self._item("K1"), self._item("K2")],
            {"K1": self._top_error("K1"), "K2": ok})
        self.assertEqual(rc, 0)
        self.assertIn("✗ K1: 预检异常", text)
        self.assertIn("1 条预检异常", text)
        self.assertNotIn("全部 2 条预检失败", text)
        self.assertEqual(evidence["meta"]["source_unavailable"], 1)
        self.assertEqual(evidence["meta"]["errors"], 1)
        self.assertEqual(evidence["meta"]["failed"], 1)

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
