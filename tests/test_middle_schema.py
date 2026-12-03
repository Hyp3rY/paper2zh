import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import middle


class MixedCaptionSchemaTest(unittest.TestCase):
    def test_chart_image_caption_is_normalized(self):
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{
                "page_idx": 0,
                "blocks": [{
                    "type": "chart",
                    "index": 0,
                    "bbox": [0, 0, 1, 1],
                    "content": [
                        {"type": "chart_body", "index": 0, "content": "images/chart.jpg"},
                        {"type": "image_caption", "content": [
                            {"type": "text", "content": "(a) test"}]},
                    ],
                }],
            }],
        }
        mj = middle.load_middle(raw)
        block = mj.pages[0].blocks[0]
        self.assertEqual(block.content[1].type, "chart_caption")

    def test_table_math_renders_accent(self):
        html = r"<table><tr><td>$\\dot{\\phi}$</td></tr></table>"
        out = middle.render_table_math(html)
        self.assertNotIn("$", out)
        self.assertIn("\u03c6\u0307", out)

    def test_table_math_has_sub_and_letter_superscript(self):
        html = r"<table><tr><td>$\\alpha_{R75}^{r}$</td></tr></table>"
        out = middle.render_table_math(html)
        self.assertIn("inline-block", out)
        self.assertIn(">r</span>", out)
        self.assertIn(">R75</span>", out)
        self.assertIn("Cambria Math", out)
        slash = middle.render_table_math("<table><tr><td>$\\phi_{/x}$</td></tr></table>")
        self.assertIn("<sub>/x</sub>", slash)
        plain = middle.render_table_math("<table><tr><td>x</td></tr></table>")
        self.assertIn("Cambria Math", plain)
        self.assertIn(">x</span>", plain)

    def test_chart_image_footnote_is_normalized(self):
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{
                "page_idx": 0,
                "blocks": [{
                    "type": "chart",
                    "index": 0,
                    "bbox": [0, 0, 1, 1],
                    "content": [
                        {"type": "chart_body", "index": 0, "content": "images/chart.jpg"},
                        {"type": "image_footnote", "content": [
                            {"type": "text", "content": "note"}]},
                    ],
                }],
            }],
        }
        mj = middle.load_middle(raw)
        block = mj.pages[0].blocks[0]
        self.assertEqual(block.content[1].type, "chart_footnote")


if __name__ == "__main__":
    unittest.main(verbosity=2)
