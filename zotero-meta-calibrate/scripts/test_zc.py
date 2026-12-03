"""zc.py 纯逻辑回归测试（stdlib-only；不连接 Zotero、不联网）。

覆盖：回滚白名单 `build_revert_patch`、非交互 stdin 的 `confirm()`、提案筛选 `select_proposals`。
"""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

import zc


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

    def test_unchanged_whitelist_field_is_not_patched(self):
        patch, ignored = zc.build_revert_patch({"key": "K5", "old": {"title": "Same"}},
                                               {"title": "Same"}, 5)
        self.assertIsNone(patch)
        self.assertEqual(ignored, [])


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


if __name__ == "__main__":
    unittest.main()
