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


if __name__ == "__main__":
    unittest.main()
