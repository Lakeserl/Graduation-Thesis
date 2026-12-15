"""Unit tests for filesystem path safety and multi-tenant isolation."""

import sys
import tempfile
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.utils.auth_helpers import (
    extract_bearer_token,
    resolve_http_token,
    resolve_ws_token,
)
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


class _FakeWebSocket:
    def __init__(self, headers=None, messages=None):
        self.headers = headers or {}
        self._messages = list(messages or [])

    async def receive_text(self) -> str:
        if not self._messages:
            raise TimeoutError("no message")
        return self._messages.pop(0)


class TestAuthHelpers(unittest.IsolatedAsyncioTestCase):
    def test_extract_bearer_token_parses_valid_and_invalid_headers(self) -> None:
        self.assertEqual(extract_bearer_token("Bearer abc.def.ghi"), "abc.def.ghi")
        self.assertEqual(extract_bearer_token("bearer  tok123 "), "tok123")
        self.assertIsNone(extract_bearer_token(None))
        self.assertIsNone(extract_bearer_token("Basic xyz"))
        self.assertIsNone(extract_bearer_token("Bearer"))

    def test_resolve_http_token_prefers_header_over_legacy_param(self) -> None:
        self.assertEqual(resolve_http_token("Bearer hdr_tok", "legacy_tok"), "hdr_tok")
        self.assertEqual(resolve_http_token(None, "legacy_tok"), "legacy_tok")
        self.assertIsNone(resolve_http_token(None, "   "))

    async def test_resolve_ws_token_supports_header_first_frame_and_query_fallback(self) -> None:
        ws_hdr = _FakeWebSocket(headers={"authorization": "Bearer hdr_ws"})
        self.assertEqual(await resolve_ws_token(ws_hdr, query_token="q_tok"), "hdr_ws")

        ws_ff = _FakeWebSocket(messages=['{"type": "auth", "token": "ff_tok"}'])
        self.assertEqual(await resolve_ws_token(ws_ff, query_token=None), "ff_tok")

        ws_bad = _FakeWebSocket(messages=['{"type": "ping"}'])
        self.assertIsNone(await resolve_ws_token(ws_bad, query_token=None))

        ws_q = _FakeWebSocket()
        self.assertEqual(await resolve_ws_token(ws_q, query_token="q_tok"), "q_tok")


if __name__ == "__main__":
    unittest.main()
