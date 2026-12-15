"""Unit tests for filesystem path safety and multi-tenant isolation."""

import sys
import tempfile
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.utils.path_safety import (
    matches_user_artifact_name,
    resolve_within,
    safe_path_segment,
)


class TestPathSafety(unittest.TestCase):
    def test_safe_path_segment_rejects_traversal_and_globs(self) -> None:
        bad_inputs = [
            "",
            "   ",
            ".",
            "..",
            "../other",
            "word/sub",
            "word\\sub",
            "user_*",
            "user_?",
            "user_[0]",
            "bad\x00name",
        ]
        for bad in bad_inputs:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    safe_path_segment(bad, "test_field")

    def test_safe_path_segment_allows_vietnamese_and_clerk_ids(self) -> None:
        self.assertEqual(safe_path_segment("user_2abcXYZ123", "user_id"), "user_2abcXYZ123")
        self.assertEqual(safe_path_segment("xinlỗi", "word"), "xinlỗi")

    def test_resolve_within_blocks_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            valid = resolve_within(base, "user_1", "samples")
            self.assertTrue(str(valid).startswith(str(base.resolve())))
            with self.assertRaises(ValueError):
                resolve_within(base, "..", "outside")

    def test_matches_user_artifact_name_avoids_prefix_collision(self) -> None:
        # Must match user_1's own files
        self.assertTrue(matches_user_artifact_name("user_1.pth", "user_1"))
        self.assertTrue(matches_user_artifact_name("user_1_bac.pth", "user_1"))
        self.assertTrue(matches_user_artifact_name("vsl_user_1.pth", "user_1"))
        self.assertTrue(matches_user_artifact_name("vsl_user_1_bac.pth", "user_1"))
        # Must NEVER match user_10 or user_100 (multi-tenant data loss bug)
        self.assertFalse(matches_user_artifact_name("user_10.pth", "user_1"))
        self.assertFalse(matches_user_artifact_name("user_10_bac.pth", "user_1"))
        self.assertFalse(matches_user_artifact_name("vsl_user_100.pth", "user_1"))


if __name__ == "__main__":
    unittest.main()
