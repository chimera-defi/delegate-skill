#!/usr/bin/env python3
"""Focused unit tests for the public helpers in tests/test_skill_md.py.

The contract suite exercises these helpers indirectly; this file pins
`outside_fence_lines`, which had no direct tests: it yields prose lines with
their original 1-based numbers and hides fenced code blocks.

Run: python3 tests/test_skill_helpers.py
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_MODULE_PATH = Path(__file__).with_name("test_skill_md.py")
_spec = importlib.util.spec_from_file_location("test_skill_md", _MODULE_PATH)
_skill = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_skill)

outside_fence_lines = _skill.outside_fence_lines


class OutsideFenceLinesTest(unittest.TestCase):
    def test_yields_prose_lines_with_original_numbers(self):
        text = "first\n```sh\ncmd --effort high\n```\nlast\n"
        self.assertEqual(
            list(outside_fence_lines(text)), [(1, "first"), (5, "last")]
        )

    def test_inline_code_in_prose_is_kept(self):
        text = "run `codex --effort high` now\n```\nx y\n```\n"
        self.assertEqual(
            list(outside_fence_lines(text)), [(1, "run `codex --effort high` now")]
        )

    def test_tilde_fence_is_skipped(self):
        text = "a\n~~~\nb\n~~~\nc\n"
        self.assertEqual([n for n, _ in outside_fence_lines(text)], [1, 5])

    def test_unclosed_fence_does_not_raise_and_hides_the_rest(self):
        text = "before\n```sh\ncmd\nmore\n"
        self.assertEqual(list(outside_fence_lines(text)), [(1, "before")])

    def test_mismatched_closer_does_not_end_the_fence(self):
        text = "```\na\n~~~\nb\n```\nc\n"
        self.assertEqual(list(outside_fence_lines(text)), [(6, "c")])

    def test_empty_input(self):
        self.assertEqual(list(outside_fence_lines("")), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
