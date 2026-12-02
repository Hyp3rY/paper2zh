#!/usr/bin/env python3
"""Regression: safe passthrough classifier."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import middle  # noqa: E402


class PassthroughTest(unittest.TestCase):
    def test_safe_labels_pass(self):
        for value in ("(a)", "(unit/s)", "ISSN 1876-1100", "https://example.org/x",
                      "ABBR", "AbCd", "XyZz", "C_T", "α", "°", "a/b"):
            self.assertTrue(middle.is_passthrough_unit(value), value)

    def test_broken_fragments_do_not_pass(self):
        for value in ("xp", "al", ",min", ",max", "a longer phrase with words",
                      "NACA 23015", "This is a sentence."):
            self.assertFalse(middle.is_passthrough_unit(value), value)


if __name__ == "__main__":
    unittest.main()
