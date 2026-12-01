"""zc_patch 作者比较的回归测试（stdlib-only，python -m unittest 运行）。

历史问题：creators_equal 曾对姓名做 casefold，导致提案中仅大小写不同的姓名修正
（如德文前缀 `Von Stechow` → `von Stechow`）被判定为“相同”并静默丢弃。
"""
from __future__ import annotations

import unittest

import zc_patch


CURRENT = [
    {"creatorType": "author", "firstName": "Neeraj", "lastName": "Jain"},
    {"creatorType": "author", "firstName": "Adrian", "lastName": "Von Stechow"},
]
FIXED = [
    {"creatorType": "author", "firstName": "Neeraj", "lastName": "Jain"},
    {"creatorType": "author", "firstName": "Adrian", "lastName": "von Stechow"},
]


class CreatorCompareTest(unittest.TestCase):
    def test_case_only_change_is_detected(self):
        self.assertFalse(zc_patch.creators_equal(CURRENT, FIXED))

    def test_ignore_case_option_keeps_old_behavior(self):
        self.assertTrue(zc_patch.creators_equal(CURRENT, FIXED, ignore_case=True))

    def test_whitespace_and_nfc_are_normalized(self):
        a = [{"creatorType": "author", "firstName": "Jörg", "lastName": "Büchner"}]
        b = [{"creatorType": "author", "firstName": "Jo\u0308rg", "lastName": "  Büchner "}]
        self.assertTrue(zc_patch.creators_equal(a, b))

    def test_order_still_matters(self):
        self.assertFalse(zc_patch.creators_equal(CURRENT, list(reversed(CURRENT))))


class BuildPatchTest(unittest.TestCase):
    def _current(self):
        return {"key": "FXHWG9CX", "version": 7, "itemType": "journalArticle", "creators": CURRENT}

    def test_case_only_change_is_patched(self):
        proposal = {"key": "FXHWG9CX", "version": 7, "creators": FIXED}
        patch, changes, warnings = zc_patch.build_patch(self._current(), proposal)
        self.assertIn("creators", patch)
        self.assertIn("第 2 位", "；".join(changes))
        self.assertEqual(warnings, [])

    def test_identical_creators_are_not_patched(self):
        proposal = {"key": "FXHWG9CX", "version": 7, "creators": CURRENT}
        patch, changes, _ = zc_patch.build_patch(self._current(), proposal)
        self.assertNotIn("creators", patch)
        self.assertEqual(changes, [])


class CslCreatorIssuesTest(unittest.TestCase):
    """BBT 渲染校验：CSL 用 non-dropping-particle 表示 von/van 前缀，不能误报。"""

    def test_particle_name_is_not_flagged(self):
        cur = [{"creatorType": "author", "firstName": "Adrian", "lastName": "von Stechow"}]
        csl = {"author": [{"family": "Stechow", "given": "Adrian", "non-dropping-particle": "von"}]}
        self.assertEqual(zc_patch.csl_creator_issues(cur, csl), [])

    def test_missing_particle_is_flagged(self):
        cur = [{"creatorType": "author", "firstName": "Adrian", "lastName": "von Stechow"}]
        csl = {"author": [{"family": "Stechow", "given": "Adrian"}]}
        self.assertTrue(zc_patch.csl_creator_issues(cur, csl))

    def test_split_surname_is_flagged(self):
        cur = [{"creatorType": "author", "firstName": "Ning", "lastName": "Kang"}]
        csl = {"author": [{"family": "bo Kang", "given": "Ning"}]}
        self.assertTrue(zc_patch.csl_creator_issues(cur, csl))


class ClearFieldTest(unittest.TestCase):
    """显式清空字段：提案 null + --allow-clear 才生效；空串/缺省仍忽略。"""

    def _current(self):
        return {"key": "K", "version": 7, "itemType": "journalArticle",
                "title": "T", "shortTitle": "A long redundant short title"}

    def _proposal(self, fields):
        return {"key": "K", "version": 7, "fields": fields}

    def test_null_without_flag_is_ignored_with_warning(self):
        patch, _, warnings = zc_patch.build_patch(self._current(), self._proposal({"shortTitle": None}))
        self.assertNotIn("shortTitle", patch)
        self.assertTrue(any("--allow-clear" in w for w in warnings))

    def test_null_with_flag_clears_field(self):
        patch, changes, warnings = zc_patch.build_patch(
            self._current(), self._proposal({"shortTitle": None}), allow_clear=True)
        self.assertEqual(patch.get("shortTitle"), "")
        self.assertTrue(any("清空" in c for c in changes))
        self.assertEqual(warnings, [])

    def test_empty_string_ignored_even_with_flag(self):
        patch, _, warnings = zc_patch.build_patch(
            self._current(), self._proposal({"shortTitle": ""}), allow_clear=True)
        self.assertNotIn("shortTitle", patch)
        self.assertTrue(any("空串" in w for w in warnings))

    def test_forbidden_field_cannot_be_cleared(self):
        patch, _, warnings = zc_patch.build_patch(
            self._current(), self._proposal({"extra": None}), allow_clear=True)
        self.assertNotIn("extra", patch)
        self.assertTrue(any("受保护字段" in w for w in warnings))

    def test_clearing_empty_field_is_noop(self):
        cur = self._current()
        cur["shortTitle"] = ""
        patch, changes, _ = zc_patch.build_patch(
            cur, self._proposal({"shortTitle": None}), allow_clear=True)
        self.assertNotIn("shortTitle", patch)
        self.assertEqual(changes, [])


if __name__ == "__main__":
    unittest.main()
