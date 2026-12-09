"""Regression checks for the approved Why Swap v2 headline renderer."""
import ast
from pathlib import Path
import unittest

BUILDER = Path(__file__).resolve().parents[1] / "build_why_swap_v2.py"

class TestBoldHeadline(unittest.TestCase):
    def test_asset_name_uses_heavy_stroke_and_black_font(self):
        tree = ast.parse(BUILDER.read_text(encoding="utf-8"))
        constants = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)}
        self.assertTrue(constants["FONT"].endswith("/Lato-Black.ttf"))
        self.assertGreaterEqual(constants["HEADLINE_STROKE_PX"], 4)
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        def calls(fn, target):
            return [n for n in ast.walk(functions[fn]) if isinstance(n, ast.Call)
                    and (getattr(n.func, "id", None) == target or getattr(n.func, "attr", None) == target)]
        self.assertEqual(len(calls("render", "orange_headline")), 1)
        font = calls("orange_headline", "truetype")
        self.assertEqual(len(font), 1)
        self.assertEqual(font[0].args[0].id, "FONT")
        stroke = next(k.value for k in calls("orange_headline", "text")[0].keywords if k.arg == "stroke_width")
        self.assertEqual(stroke.id, "stroke")
        self.assertTrue(any(isinstance(n, ast.Assign) and n.targets[0].id == "stroke"
                            and n.value.id == "HEADLINE_STROKE_PX" for n in functions["orange_headline"].body
                            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                            and isinstance(n.value, ast.Name)))

if __name__ == "__main__":
    unittest.main()
