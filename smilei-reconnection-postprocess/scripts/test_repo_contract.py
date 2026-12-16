"""Contract tests for the local Python repo interfaces this skill relies on.

The tests only inspect signatures and source code; they never construct
Smilei2D or read simulation data. On machines without the repository the
whole test class is skipped.
"""

import ast
import inspect
import os
import re
import sys
import unittest
from pathlib import Path

REPO = Path(os.environ.get("SMILEI_REPO") or r"C:\Users\shiha\Documents\Files\Python")


def _repo_module(name):
    """Import a module from the repository's utils directory."""
    utils_dir = str(REPO / "utils")
    if utils_dir not in sys.path:
        sys.path.insert(0, utils_dir)
    return __import__(name)


@unittest.skipUnless((REPO / "utils" / "smilei.py").is_file(), "Python repo not found")
class RepoContractTest(unittest.TestCase):
    def test_utils_helpers(self):
        utils_dir = str(REPO / "utils")
        sys.path.insert(0, utils_dir)
        import utils

        expected = {
            "set_colormap": ["filename"],
            "label_adjust": [
                "ax", "xMin", "xMax", "yMin", "yMax", "xNum", "yNum",
                "ticksSize", "xLabel", "xLabelSize", "yLabel", "yLabelSize",
            ],
            "colorbar_adjust": [
                "ax", "pcm", "loc", "size", "pad", "strBar", "strSize",
                "ticks", "ticksSize",
            ],
            "set_twinx": ["ax", "color"],
            "imgaussfilt": ["value", "sigma"],
        }
        for name, params in expected.items():
            with self.subTest(helper=name):
                sig = inspect.signature(getattr(utils, name))
                self.assertEqual(list(sig.parameters), params)

    def test_recon2d_cases_label_convention(self):
        source = (REPO / "scripts" / "Recon2D.py").read_text(encoding="utf-8")
        tree = ast.parse(source, filename="Recon2D.py")
        match_node = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "get_reconnection_data":
                for stmt in node.body:
                    if (isinstance(stmt, ast.Match) and isinstance(stmt.subject, ast.Name)
                            and stmt.subject.id == "quantity"):
                        match_node = stmt
                        break
                break
        self.assertIsNotNone(match_node, "match quantity: not found in get_reconnection_data")
        self.assertTrue(match_node.cases, "get_reconnection_data has no case branches")

        label = re.compile(r"\\\(.+\\\)", re.S)
        for case in match_node.cases:
            pattern = case.pattern
            if (isinstance(pattern, ast.MatchValue)
                    and isinstance(pattern.value, ast.Constant)
                    and isinstance(pattern.value.value, str)):
                name = pattern.value.value
            elif isinstance(pattern, ast.MatchAs) and pattern.pattern is None:
                continue  # `case _:` is a fallback, never a labelled quantity
            else:
                name = ast.unparse(pattern)
            with self.subTest(quantity=name):
                str_bars = []
                for stmt in ast.walk(case):
                    if (isinstance(stmt, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == "strBar"
                                    for target in stmt.targets)):
                        str_bars.append(stmt.value)
                self.assertEqual(len(str_bars), 1, f"{name}: 应恰好给 strBar 赋值一次")
                value = str_bars[0]
                self.assertIsInstance(
                    value, ast.Constant,
                    f"{name}: strBar 应为 r\"\\(...\\)\" 形式的字符串常量",
                )
                self.assertIsInstance(value.value, str)
                self.assertIsNotNone(
                    label.fullmatch(value.value),
                    f"{name}: strBar 应以 \\( 开头、\\) 结尾，实际为 {value.value!r}",
                )

    def test_rate_signature(self):
        source = (REPO / "scripts" / "rate.py").read_text(encoding="utf-8")
        tree = ast.parse(source, filename="rate.py")
        func = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "reconnection_rate":
                func = node
                break
        self.assertIsNotNone(func, "reconnection_rate not found")
        positional = func.args.posonlyargs + func.args.args
        names = [a.arg for a in positional] + [a.arg for a in func.args.kwonlyargs]
        self.assertEqual(names, ["frames", "point"])
        defaults = [None] * (len(positional) - len(func.args.defaults)) + list(func.args.defaults)
        default = defaults[names.index("point")]
        self.assertIsInstance(default, ast.Constant)
        self.assertIsNone(default.value)

    def test_rate_default_node_and_psi_contour(self):
        rate = (REPO / "scripts" / "rate.py").read_text(encoding="utf-8")
        self.assertIn("point = frame.nx // 2, frame.ny // 2", rate)
        recon = (REPO / "scripts" / "Recon2D.py").read_text(encoding="utf-8")
        self.assertRegex(recon, r"contour\(\s*data\.xN\s*,\s*data\.yN\s*,\s*data\.Psi\b")

    def test_smilei2d_init(self):
        smilei = _repo_module("smilei")
        sig = inspect.signature(smilei.Smilei2D.__init__)
        required = ["self", "index", "fileDir", "cacheDir", "useCache", "moments"]
        self.assertTrue(set(required).issubset(sig.parameters), list(sig.parameters))
        self.assertIsInstance(smilei.Smilei2D.__dict__.get("iterations"), staticmethod)

    def test_constant_names(self):
        constant = _repo_module("constant")
        for name in ["idCase", "fileDir", "cacheDir", "di", "wci", "B0", "E0",
                     "MOMENTS", "ElectronName", "IonName", "fields"]:
            with self.subTest(name=name):
                self.assertTrue(hasattr(constant, name), name)


if __name__ == "__main__":
    unittest.main()
