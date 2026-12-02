#!/usr/bin/env python3
"""Regression: Markdown figure width and Word figure layout."""
from __future__ import annotations

import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import merge  # noqa: E402
import middle  # noqa: E402


def _image_block(left: float, right: float):
    return SimpleNamespace(
        bbox=[left, 0.2, right, 0.4],
        content=[SimpleNamespace(type="image_body", image_path="images/fig.jpg")],
    )


class MarkdownFigureWidthTest(unittest.TestCase):
    def test_half_column_expands_with_cap(self):
        html = middle.make_image_renderer()(_image_block(0.1, 0.5))
        self.assertIn("max-width:min(100%,max(480px,45vw))", html)
        self.assertIn("max-height:min(42vh,420px)", html)

    def test_full_width_stays_proportional(self):
        html = middle.make_image_renderer()(_image_block(0.1, 0.9))
        self.assertIn("width:100%", html)
        self.assertIn("max-height:min(42vh,420px)", html)

    def test_row_level_labels_are_centered_once(self):
        cells = []
        for row, top in enumerate((0.0, 0.2, 0.4)):
            for col in range(2):
                cells.append({"src": f"{row}-{col}.jpg", "label": "", "top": top,
                              "left": 0.1 + col * 0.4, "width": 0.3})
        html = middle._grid_html(cells, {"a": "条件 0", "b": "条件 0.5R", "c": "条件 1R"})
        self.assertEqual(html.count("grid-column:1/-1"), 3)
        self.assertEqual(html.count("(a)"), 1)
        self.assertIn("(a) 条件 0", html)

    def test_html_table_inline_math_renders(self):
        html = middle.render_table_math("<table><tr><td>$x_1$ / $v_\\infty$</td></tr></table>")
        self.assertIn("x<sub>1</sub>", html)
        self.assertIn("v<sub>∞</sub>", html)
        self.assertNotIn("$x_1$", html)

    def test_label_keeps_subscripts(self):
        html = middle._label_html("(a) x_1 = 0, p_2 = 15°")
        self.assertIn("x<sub>1</sub>", html)
        self.assertIn("p<sub>2</sub>", html)

    def test_grid_is_responsive_and_keeps_labels(self):
        html = middle._grid_html([
            {"src": "a.jpg", "label": "(a)", "left": 0.1, "top": 0.1, "width": 0.3},
            {"src": "b.jpg", "label": "(b)", "left": 0.5, "top": 0.1, "width": 0.3},
        ])
        self.assertIn("display:grid", html)
        self.assertIn("repeat(2,minmax(0,1fr))", html)
        self.assertIn("width:100%", html)
        self.assertIn("max-height:min(38vh,380px)", html)
        self.assertIn("max-width:min(100%,640px)", html)
        self.assertIn("(a)", html)
        self.assertIn("(b)", html)
        self.assertLess(html.find("(a)"), html.find("(b)"))


class WordFigureLayoutTest(unittest.TestCase):
    def test_consecutive_images_become_table(self):
        from docx import Document
        from docx.shared import Inches
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "x.png"
            Image.new("RGB", (120, 80), "white").save(image_path)
            doc = Document()
            for _ in range(2):
                doc.add_picture(str(image_path), width=Inches(1))
            target = Path(tmp) / "x.docx"
            doc.save(str(target))

            stats = merge.postprocess_docx_layout(target)

            self.assertEqual(stats["tables"], 1)
            result = Document(str(target))
            self.assertEqual(len(result.tables), 1)
            self.assertEqual((len(result.tables[0].rows), len(result.tables[0].columns)), (1, 2))


if __name__ == "__main__":
    unittest.main()
