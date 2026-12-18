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
        self.assertIn("inline-table", out)
        self.assertIn(">r</td>", out)
        self.assertIn(">R75</td>", out)
        self.assertIn("Cambria Math", out)
        slash = middle.render_table_math("<table><tr><td>$\\phi_{/x}$</td></tr></table>")
        self.assertIn("<sub>/x</sub>", slash)
        plain = middle.render_table_math("<table><tr><td>x</td></tr></table>")
        self.assertIn("Cambria Math", plain)
        self.assertIn(">x</span>", plain)

    def test_figure_group_resets_after_main_caption(self):
        def chart(index, captions, top=0.0):
            return {"type": "chart", "index": index, "bbox": [0, top, 1, top + 0.1], "content": [
                {"type": "chart_body", "index": index,
                 "image_path": f"images/{index}.jpg", "content": ""},
                *[{"type": "chart_caption", "content": [
                    {"type": "text", "content": text}]} for text in captions],
            ]}
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{"page_idx": 0, "blocks": [
                chart(0, ["(a)"]),
                chart(1, ["(b)", "Fig. 1. first"]),
                chart(2, [], top=0.2),
                chart(3, ["(b)", "Fig. 2. second"], top=0.2),
            ]}],
        }
        mj = middle.load_middle(raw)
        plan = middle.detect_figure_grids(mj)
        self.assertEqual(plan[(0, 1)]["group"], "0:0:1")
        self.assertEqual(plan[(0, 3)]["group"], "0:2:3")

    def test_private_use_symbols_are_normalized(self):
        self.assertEqual(
            middle.normalize_private_use_symbols("\uf064q/q\uf0a5 and \uf064\uf071; U\uf03d1; s\uf03c7; d\uf0a32"),
            "δq/q∞ and δθ; U=1; s<7; d≤2",
        )

    def test_private_use_less_than_in_table_is_escaped(self):
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{"page_idx": 0, "blocks": [{
                "type": "table", "index": 0, "bbox": [0, 0, 1, 1],
                "content": [{"type": "table_body", "index": 0,
                             "content": "<table><tr><td>s\uf03c7 m</td></tr></table>"}],
            }]}],
        }
        mj = middle.load_middle(raw)
        self.assertIn("s&lt;7 m", str(mj.pages[0].blocks[0].content[0].content))

    def test_pipe_table_math_is_rendered(self):
        md = "| a | $x$ |\n| --- | --- |\n| b | $\\alpha_{R75}^{r}$ |\n"
        out = middle.render_table_math(md)
        self.assertNotIn("$", out)
        self.assertIn(">R75</td>", out)
        self.assertIn("inline-table", out)

    def test_bilingual_table_cell_is_not_interleaved(self):
        markup = "<table><tr><td>Hello <eq>T</eq> world</td></tr></table>"
        out = middle.replace_table_cells_bilingual(markup, {6: "你好", 10: "世界"})
        self.assertEqual(out.count("<br>"), 1)
        self.assertIn("Hello <eq>T</eq> world<br>你好", out)
        self.assertIn("世界", out)

    def test_image_chart_subtypes_are_normalized(self):
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{"page_idx": 0, "blocks": [{
                "type": "image", "index": 0, "bbox": [0, 0, 1, 1],
                "content": [
                    {"type": "chart_body", "index": 0, "content": "images/x.jpg"},
                    {"type": "chart_caption", "content": [
                        {"type": "text", "content": "(a)"}]},
                    {"type": "chart_footnote", "content": [
                        {"type": "text", "content": "note"}]},
                ],
            }]}],
        }
        mj = middle.load_middle(raw)
        block = mj.pages[0].blocks[0]
        self.assertEqual([item.type for item in block.content],
                         ["image_body", "image_caption", "image_footnote"])

    def test_subfigure_caption_with_text_is_recognized(self):
        raw = {
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru",
                                                               "version": "4.2.2"}},
            "is_full_document": True,
            "pages": [{"page_idx": 0, "blocks": [{
                "type": "chart", "index": 0, "bbox": [0, 0, 1, 1],
                "content": [
                    {"type": "chart_body", "index": 0, "content": "images/x.jpg"},
                    {"type": "chart_caption", "content": [
                        {"type": "text", "content": "(b) J = 0.50 - Inboard up"}]},
                ],
            }]}],
        }
        mj = middle.load_middle(raw)
        caption = mj.pages[0].blocks[0].content[1]
        self.assertTrue(middle._is_subfigure_caption(caption))

    def test_paper_metadata_adds_journal_and_doi(self):
        raw = {
            "metadata": {
                "file_suffix": "pdf",
                "producer": {"name": "mineru", "version": "4.2.2"},
                "document": {"subject": "Journal Name, 1 (2024) 1. doi:10.1/x"},
            },
            "is_full_document": True,
            "pages": [],
        }
        mj = middle.load_middle(raw)
        lines = middle.paper_metadata_lines(mj, bilingual=True)
        self.assertIn("Journal Name, 1 (2024) 1", lines[0])
        self.assertIn("10.1/x", lines[1])

    def test_grouped_table_header_gets_colspan(self):
        markup = (
            "<table><tr><td></td><td>A</td><td>param</td><td>= 1</td>"
            "<td>B</td><td>param</td><td>= 2</td></tr>"
            "<tr><td>Mode</td><td>p</td><td>q</td><td>r</td>"
            "<td>p</td><td>q</td><td>r</td></tr></table>"
        )
        out, count = middle._merge_grouped_header(markup)
        self.assertEqual(count, 1)
        self.assertIn('colspan="3"', out)
        self.assertIn('<td></td><td colspan="3">A param = 1</td>', out)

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
