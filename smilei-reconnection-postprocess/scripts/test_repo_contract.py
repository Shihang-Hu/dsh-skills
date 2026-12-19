"""Contract tests for local Python repo interfaces used by this skill.

Checks call shapes, the strBar label convention, and the default colormap/style
wiring. Smilei2D is never constructed and no Smilei data is read; without the
repository the class is skipped.
"""

import ast, inspect, os, re, sys, unittest
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
REPO = Path(os.environ.get("SMILEI_REPO") or r"C:\Users\shiha\Documents\Files\Python")

def _repo_module(name):
    """Import a module from the repository's utils or scripts directory."""
    for sub in ("utils", "scripts"):
        if str(REPO / sub) not in sys.path:
            sys.path.insert(0, str(REPO / sub))
    return __import__(name)

@unittest.skipUnless((REPO / "utils" / "smilei.py").is_file(), "Python repo not found")
class RepoContractTest(unittest.TestCase):
    def test_utils_helpers_callable(self):
        utils = _repo_module("utils")
        calls = {  # representative driver calls; only these call shapes must bind
            "set_colormap": (("rainbow2",), {}),
            "label_adjust": ((object(), 0, 1, 0, 1), dict(xNum=5, yNum=5, ticksSize=26,
                xLabel="", xLabelSize=30, yLabel="", yLabelSize=30)),
            "colorbar_adjust": ((object(), object()), dict(loc="right", size=0.3, pad=0.1,
                strBar="", strSize=30, ticks=[0, 1], ticksSize=26)),
            "set_twinx": ((object(),), {}),
            "imgaussfilt": (([0.0],), {}),
        }
        for name, (args, kwargs) in calls.items():
            with self.subTest(helper=name):
                fn = getattr(utils, name, None)
                self.assertTrue(callable(fn), f"utils.{name} missing or not callable")
                inspect.signature(fn).bind(*args, **kwargs)

    def test_smilei2d_and_constant_contract(self):
        smilei = _repo_module("smilei")
        inspect.signature(smilei.Smilei2D.__init__).bind(
            object(), index=200, fileDir=".", cacheDir=".", useCache=False, moments=False)
        self.assertTrue(hasattr(smilei.Smilei2D, "iterations"), "Smilei2D.iterations missing")
        constant = _repo_module("constant")
        missing = [n for n in ("idCase", "fileDir", "cacheDir", "di", "wci", "B0", "E0",
                               "MOMENTS", "ElectronName", "IonName", "fields") if not hasattr(constant, n)]
        self.assertEqual(missing, [], f"constant missing: {missing}")

    def test_rate_contract(self):
        fn = getattr(_repo_module("rate"), "reconnection_rate", None)
        self.assertTrue(callable(fn), "reconnection_rate missing or not callable")
        sig = inspect.signature(fn)
        sig.bind([])  # frames are passed positionally by the driver
        self.assertIn("point", sig.parameters)
        self.assertIsNone(sig.parameters["point"].default, "point default must be None")

    def test_style_default_colormap_contract(self):
        """Both call forms must select the repository rainbow2 table as default."""
        import matplotlib as mpl
        import matplotlib.pyplot as plt
        import numpy as np
        utils = _repo_module("utils")
        raw = np.load(REPO / "colormap" / "rainbow2.npy")
        keys = ("image.cmap", "figure.dpi", "axes.formatter.use_mathtext",
                "axes.formatter.limits")
        saved = {key: mpl.rcParams[key] for key in keys}
        cmap_name = "my_rainbow2"
        previous = mpl.colormaps[cmap_name] if cmap_name in mpl.colormaps else None
        try:
            calls = (("default", utils.set_colormap),
                     ("explicit-rainbow2", lambda: utils.set_colormap("rainbow2")))
            for name, call in calls:
                with self.subTest(call=name):
                    call()
                    self.assertEqual(mpl.rcParams["image.cmap"], cmap_name)
                    self.assertEqual(mpl.rcParams["figure.dpi"], 300)
                    self.assertTrue(mpl.rcParams["axes.formatter.use_mathtext"])
                    self.assertEqual(list(mpl.rcParams["axes.formatter.limits"]), [-3, 3])
                    self.assertIn(cmap_name, mpl.colormaps)
                    np.testing.assert_allclose(mpl.colormaps[cmap_name].colors, raw)
                    fig, ax = plt.subplots()
                    try:
                        mesh = ax.pcolormesh(np.arange(4.0).reshape(2, 2))
                        self.assertEqual(mesh.cmap.name, cmap_name)
                    finally:
                        plt.close(fig)
        finally:
            if cmap_name in mpl.colormaps:
                mpl.colormaps.unregister(cmap_name)
            if previous is not None:
                mpl.colormaps.register(previous, name=cmap_name)
            for key, value in saved.items():
                mpl.rcParams[key] = value

    def test_recon2d_cases_label_convention(self):
        tree = ast.parse((REPO / "scripts" / "Recon2D.py").read_text(encoding="utf-8"))
        func = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                     and n.name == "get_reconnection_data"), None)
        self.assertIsNotNone(func, "get_reconnection_data not found")
        node = next((s for s in func.body if isinstance(s, ast.Match)
                     and isinstance(s.subject, ast.Name) and s.subject.id == "quantity"), None)
        self.assertIsNotNone(node, "match quantity: not found in get_reconnection_data")
        self.assertTrue(node.cases, "get_reconnection_data has no case branches")
        label = re.compile(r"\\\(.+\\\)", re.S)
        for case in node.cases:
            pattern = case.pattern
            if isinstance(pattern, ast.MatchAs) and pattern.pattern is None:
                continue  # `case _:` is a fallback, never a labelled quantity
            name = (pattern.value.value if isinstance(pattern, ast.MatchValue)
                    and isinstance(pattern.value, ast.Constant) and isinstance(pattern.value.value, str)
                    else ast.unparse(pattern))
            with self.subTest(quantity=name):
                str_bars = [s.value for s in ast.walk(case) if isinstance(s, ast.Assign)
                            and any(isinstance(t, ast.Name) and t.id == "strBar" for t in s.targets)]
                self.assertEqual(len(str_bars), 1, f"{name}: 应恰好给 strBar 赋值一次")
                self.assertIsInstance(getattr(str_bars[0], "value", None), str,
                                      f"{name}: strBar 应为 \\(...\\) 字符串常量")
                self.assertIsNotNone(label.fullmatch(str_bars[0].value),
                                     f"{name}: strBar 应为 \\(...\\) 形式，实际为 {str_bars[0].value!r}")
