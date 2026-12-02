#!/usr/bin/env python3
"""Regression: detect prose swallowed into a table."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import qa  # noqa: E402


class TableProseTest(unittest.TestCase):
    def test_heading_and_long_prose_in_table(self):
        html = (
            "<table><tr><td>1. Introduction</td></tr>"
            "<tr><td>" + "This is a long prose sentence. " * 10 + "</td></tr></table>"
        )
        block = SimpleNamespace(
            type="table",
            content=[SimpleNamespace(type="table_body", content=html)],
        )
        source = SimpleNamespace(pages=[SimpleNamespace(page_idx=0, blocks=[block])])
        warnings = qa.table_prose_warnings(source)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["table"], "p0b0")
        self.assertEqual(warnings[0]["heading"], "1. Introduction")

    def test_normal_notation_table_is_not_flagged(self):
        html = (
            "<table><tr><td>C<sub>P</sub></td><td>power coefficient</td></tr>"
            "<tr><td>C<sub>T</sub></td><td>thrust coefficient</td></tr></table>"
        )
        block = SimpleNamespace(
            type="table",
            content=[SimpleNamespace(type="table_body", content=html)],
        )
        source = SimpleNamespace(pages=[SimpleNamespace(page_idx=0, blocks=[block])])
        self.assertEqual(qa.table_prose_warnings(source), [])


if __name__ == "__main__":
    unittest.main()
