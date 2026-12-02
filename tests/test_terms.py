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
            "camera distance",
            "the camera between the lenses",
        ))

    def test_plural_matches(self):
        self.assertTrue(middle._term_in_source(
            "measurement unit",
            "the measurement units are listed",
        ))

    def test_user_variants_are_optional(self):
        self.assertEqual(middle._term_variants("camera distance"), [])
        supplied = {"camera": ["相机距离", "相机间距"]}
        variants = middle._term_variants("camera distance", supplied)
        self.assertIn("相机距离", variants)
        self.assertIn("相机间距", variants)

    def test_other_terms_are_not_implicitly_variants(self):
        self.assertEqual(middle._term_variants("unknown term"), [])


class NoTranslateTest(unittest.TestCase):
    def test_read_no_translate(self):
        import translate
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            (workdir / "no_translate.csv").write_text(
                "en\nTERM_A\nTERM_B\n", encoding="utf-8")
            self.assertEqual(translate.read_no_translate(workdir), ["TERM_A", "TERM_B"])


class ScopedGlossaryTest(unittest.TestCase):
    def test_glossary_is_capped_and_longest_first(self):
        import translate
        glossary = {f"term{i:02d}": f"术语{i}" for i in range(20)}
        glossary["a-very-long-term"] = "最长术语"
        source = " ".join(glossary)
        scoped = translate.scoped_glossary(glossary, source)
        self.assertEqual(len(scoped), translate.MAX_SCOPED_GLOSSARY)
        self.assertEqual(next(iter(scoped)), "a-very-long-term")


class TermsPhraseTest(unittest.TestCase):
    def test_angle_of_attack_phrase_keeps_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            units = [
                {"page": 0, "source": "The shape of object is measured at the inlet."},
                {"page": 1, "source": "The shape of object changes with the setting."},
            ]
            (workdir / seg.CHUNKS_FILE).write_text(
                json.dumps({"chunks": [{"units": units}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            terms = [item["en"] for item in seg.extract_terms(workdir, top=50)]
            self.assertIn("shape of object", terms)
            self.assertNotIn("shape object", terms)

    def test_other_prepositions_stay_inside_phrases(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            units = [
                {"page": 0, "source": "The group in larger set is used with the model for task."},
                {"page": 1, "source": "The group in larger set and the model for task are used."},
            ]
            (workdir / seg.CHUNKS_FILE).write_text(
                json.dumps({"chunks": [{"units": units}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            terms = [item["en"] for item in seg.extract_terms(workdir, top=80)]
            self.assertIn("group in larger set", terms)
            self.assertIn("model for task", terms)

    def test_phrase_keeps_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            units = [
                {"page": 0, "source": "The ratio of areas and the ratio of areas."},
                {"page": 1, "source": "The ratio of areas is measured."},
            ]
            (workdir / seg.CHUNKS_FILE).write_text(
                json.dumps({"chunks": [{"units": units}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            terms = seg.extract_terms(workdir, top=50)
            joined = " ".join(item["en"] for item in terms)
            self.assertIn("ratio of area", joined)
            self.assertNotIn("ratio area", joined)


if __name__ == "__main__":
    unittest.main()
