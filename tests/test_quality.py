#!/usr/bin/env python3
"""Regression: continuation detection and author-line validation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import middle  # noqa: E402
import translate  # noqa: E402


def unit(uid: str, kind: str, source: str) -> middle.Unit:
    return middle.Unit(uid, 0, "text" if kind == "paragraph" else "image",
                       kind, source)


class ContinuationLookaheadTest(unittest.TestCase):
    def test_skips_caption_between_fragments(self):
        units = [
            unit("p0b0", "paragraph", "This sentence is"),
            unit("p0b1", "caption", "Fig. 1. A figure."),
            unit("p0b2", "paragraph", "continued here."),
        ]
        middle._mark_continuations(units)
        self.assertTrue(units[0].continues_next)
        self.assertTrue(units[2].continues_prev)


class AuthorLineValidationTest(unittest.TestCase):
    def test_author_line_may_stay_unchanged(self):
        item = {"uid": "p0b11", "kind": "paragraph", "formulas": [],
                "source": "A. Example ∗, B. Sample, C. Demo"}
        self.assertEqual(translate.validate_unit(item, item["source"]), [])

    def test_caption_formula_order_may_change(self):
        item = {"uid": "p1b2#c1", "kind": "caption", "formulas": [r"x_1", r"y_2"],
                "source": "图 1 在 $x_1$ 与 $y_2$ 条件下"}
        problems = translate.validate_unit(
            item, "图 1 在 $y_2$ 与 $x_1$ 条件下")
        self.assertEqual(problems, [])

    def test_plain_english_still_fails(self):
        item = {"uid": "p1b1", "kind": "paragraph", "formulas": [],
                "source": "This is a normal English sentence."}
        problems = translate.validate_unit(item, item["source"])
        self.assertTrue(any("中文" in problem for problem in problems))


class CitationSubpanelTest(unittest.TestCase):
    def test_figure_subpanels_count_the_same(self):
        import qa
        self.assertEqual(qa.citation_counts("Figs. 7(c) and 7(d)")["fig"], 2)
        self.assertEqual(qa.citation_counts("图 7(c) 和图 7(d)")["fig"], 2)
        self.assertEqual(qa.citation_counts("Fig. 7")["fig"], 1)


class ReferenceHeadingTest(unittest.TestCase):
    def test_translated_short_heading_is_stripped(self):
        import qa
        md = "正文 the result\n\n## 参考\n\n[1] English title and journal\n"
        self.assertEqual(qa.strip_references(md).strip(), "正文 the result")

    def test_crop_issue_detects_duplicate_and_missing(self):
        import json
        import tempfile
        import qa
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source").mkdir()
            (root / "images" / "figures").mkdir(parents=True)
            (root / "images" / "figures" / "x.png").write_bytes(b"x")
            (root / "source" / "figure_crops.json").write_text(json.dumps({
                "0:0:1": {"crop": "images/figures/x.png",
                          "sources": ["images/a.jpg"], "bbox": [0, 0, 1, 1]},
            }), encoding="utf-8")
            md = "![x](images/figures/x.png)\n![x](images/figures/x.png)\n" \
                 "![a](images/a.jpg)\n"
            issues = qa.figure_crop_issues(root, md)
            self.assertTrue(any("引用次数为 2" in item for item in issues))
            self.assertTrue(any("原图仍被单独引用" in item for item in issues))

    def test_reference_heading_is_normalized(self):
        import merge
        self.assertEqual(merge.normalize_reference_headings("## 参考", bilingual=False),
                         "## 参考文献")
        self.assertEqual(merge.normalize_reference_headings("## References", bilingual=True),
                         "## References / 参考文献")

    def test_reference_variants_are_stripped(self):
        import qa
        for heading in ("## References", "# Bibliography", "## 参考文献", "## 參考文獻"):
            md = "正文\n\n" + heading + "\n\n[1] English\n"
            self.assertNotIn("[1]", qa.strip_references(md))


if __name__ == "__main__":
    unittest.main()
