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

    def test_repair_moves_prose_out_of_table(self):
        import json
        import tempfile
        from pathlib import Path
        import middle
        raw = {"pages": [{"page_idx": 0, "blocks": [
            {"type": "table", "index": 0, "bbox": [0, 0, 1, 1], "content": [
                {"type": "table_body", "index": 0, "content":
                 "<table><tr><td>1. Introduction</td></tr>"
                 "<tr><td>" + "This is a long prose sentence. " * 10 + "</td></tr></table>"}
            ]},
            {"type": "page_footnote", "index": 1, "bbox": [0, 0, 1, 1],
             "content": [{"type": "text", "content": "note"}]},
        ]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "middle.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(middle.repair_table_prose_file(path), 1)
            data = json.loads(path.read_text(encoding="utf-8"))
            blocks = data["pages"][0]["blocks"]
            self.assertEqual([b["type"] for b in blocks[:3]],
                             ["table", "paragraph_title", "text"])
            self.assertNotIn("1. Introduction", blocks[0]["content"][0]["content"])

    def test_repair_keeps_visual_body_index_in_sync(self):
        import json
        import tempfile
        from pathlib import Path
        import middle
        raw = {"pages": [{"page_idx": 0, "blocks": [
            {"type": "table", "index": 3, "bbox": [0, 0, 1, 1], "content": [
                {"type": "table_body", "index": 3, "bbox": [0, 0, 1, 1], "content":
                 "<table><tr><td>1. Introduction</td></tr>"
                 "<tr><td>" + "This is a long prose sentence. " * 10 + "</td></tr></table>"}
            ]},
            {"type": "page_footnote", "index": 4, "bbox": [0, 0, 1, 1],
             "content": [{"type": "text", "content": "note"}]},
        ]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "middle.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(middle.repair_table_prose_file(path), 1)
            data = json.loads(path.read_text(encoding="utf-8"))
            blocks = data["pages"][0]["blocks"]
            table = blocks[0]
            self.assertEqual(table["content"][0]["index"], table["index"])

    def test_split_caption_is_joined(self):
        import json
        import tempfile
        from pathlib import Path
        import middle
        raw = {"pages": [{"page_idx": 0, "blocks": [{
            "type": "image", "index": 0, "bbox": [0, 0, 1, 1],
            "content": [
                {"type": "image_caption", "content": [
                    {"type": "text", "content": "(b) horizontal axis - Counter-"}]},
                {"type": "image_caption", "content": [
                    {"type": "text", "content": "rotating"}]},
            ],
        }]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "middle.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(middle.repair_split_captions_file(path), 1)
            data = json.loads(path.read_text(encoding="utf-8"))
            content = data["pages"][0]["blocks"][0]["content"]
            self.assertEqual(len(content), 1)
            self.assertIn("Counter-rotating", middle._raw_caption_text(content[0]))

    def test_extra_main_caption_moves_to_previous_visual(self):
        import json
        import tempfile
        from pathlib import Path
        import middle
        raw = {"pages": [{"page_idx": 0, "blocks": [
            {"type": "chart", "index": 0, "bbox": [0, 0, 1, 1], "content": [
                {"type": "chart_caption", "content": [
                    {"type": "text", "content": "Fig. 1. first"}]}]},
            {"type": "chart", "index": 1, "bbox": [0, 0, 1, 1], "content": [
                {"type": "chart_caption", "content": [
                    {"type": "text", "content": "Fig. 1. first"}]},
                {"type": "chart_caption", "content": [
                    {"type": "text", "content": "Fig. 2. second"}]}]},
        ]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "middle.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(middle.split_multi_main_captions_file(path), 1)
            data = json.loads(path.read_text(encoding="utf-8"))
            blocks = data["pages"][0]["blocks"]
            self.assertIn("Fig. 1. first", middle._raw_caption_text(blocks[0]["content"][0]))
            self.assertIn("Fig. 2. second", middle._raw_caption_text(blocks[1]["content"][0]))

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
