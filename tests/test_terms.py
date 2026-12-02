#!/usr/bin/env python3
"""Regression: glossary optional tails and term phrase normalization."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import middle  # noqa: E402
import seg  # noqa: E402


class GlossaryTailTest(unittest.TestCase):
    def test_distance_tail_matches_without_distance(self):
        self.assertTrue(middle._term_in_source(
            "vertical separation distance",
            "the vertical separation between propellers",
        ))

    def test_plural_matches(self):
        self.assertTrue(middle._term_in_source(
            "advancing side",
            "on the advancing sides of the disk",
        ))

    def test_base_key_variants_are_available(self):
        variants = middle._term_variants("vertical separation distance")
        self.assertIn("垂向间距", variants)
        self.assertIn("垂直间距", variants)

    def test_tilting_angle_does_not_steal_angle_of_attack(self):
        self.assertNotIn("迎角", middle._term_variants("tilting angle"))
        self.assertNotIn("迎角", middle._term_variants("tilting angle of attack"))


class TermsPhraseTest(unittest.TestCase):
    def test_angle_of_attack_keeps_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            units = [
                {"page": 0, "source": "The angle of attack and the angle of attack."},
                {"page": 1, "source": "The angle of attack is measured."},
            ]
            (workdir / seg.CHUNKS_FILE).write_text(
                json.dumps({"chunks": [{"units": units}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            terms = seg.extract_terms(workdir, top=50)
            joined = " ".join(item["en"] for item in terms)
            self.assertIn("angle of attack", joined)
            self.assertNotIn("angle attack", joined)


if __name__ == "__main__":
    unittest.main()
