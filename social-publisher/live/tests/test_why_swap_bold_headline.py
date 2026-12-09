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
        render = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "render")
        headline = [n.value for n in ast.walk(render) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "text" and len(n.value.args) > 2 and isinstance(n.value.args[2], ast.Call) and isinstance(n.value.args[2].func, ast.Attribute) and n.value.args[2].func.attr == "upper"]
        self.assertEqual(len(headline), 1)
        stroke = next((k.value.value for k in headline[0].keywords if k.arg == "stroke_width" and isinstance(k.value, ast.Constant)), None)
        self.assertGreaterEqual(stroke, 4)

if __name__ == "__main__":
    unittest.main()
