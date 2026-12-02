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


if __name__ == "__main__":
    unittest.main()
