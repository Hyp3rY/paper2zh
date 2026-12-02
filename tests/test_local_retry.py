#!/usr/bin/env python3
"""Regression: models that reject the `reasoning` field still translate."""
from __future__ import annotations

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import translate  # noqa: E402


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class HyMT3PromptTest(unittest.TestCase):
    def test_official_default_and_terminology_prompt(self):
        prompt = translate._hy_mt3_prompt(
            "source text", {"term": "术语"}, ["KEEP"], ["previous context"], ["$x$"])
        self.assertIn("参考下面的翻译", prompt)
        self.assertIn("term 翻译成 术语", prompt)
        self.assertIn("将以下文本翻译为简体中文", prompt)
        self.assertIn("KEEP", prompt)
        self.assertIn("$x$", prompt)
        self.assertTrue(prompt.endswith("source text"))


class LocalChatRetryTest(unittest.TestCase):
    def test_reasoning_rejected_then_retried(self):
        calls = []

        def fake_urlopen(request, timeout=0):
            payload = json.loads(request.data.decode("utf-8"))
            calls.append(payload)
            if "reasoning" in payload:
                body = b'{"error":{"message":"does not expose reasoning configuration"}}'
                raise urllib.error.HTTPError(
                    request.full_url, 400, "Bad Request", {}, io.BytesIO(body))
            return FakeResponse({"output": [{"type": "message", "content": "译文"}], "stats": {}})

        with patch("urllib.request.urlopen", fake_urlopen):
            text, stats = translate._native_chat(
                "http://127.0.0.1:1234", "local-translator", "system", "user", 0.2)
        self.assertEqual(text, "译文")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("reasoning", calls[1])


if __name__ == "__main__":
    unittest.main()
