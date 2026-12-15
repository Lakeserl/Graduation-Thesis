"""Unit tests for observability (JSON logging, Prometheus metrics) and LLM gloss-to-sentence."""

import json
import logging
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.observability import JsonLogFormatter, MetricsRegistry
from app.services.gloss_to_sentence import glosses_to_sentence


class TestObservability(unittest.TestCase):
    def test_json_log_formatter_outputs_valid_json_with_extra_fields(self) -> None:
        formatter = JsonLogFormatter()
        record = logging.LogRecord(
            name="app.access",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="GET %s -> %d",
            args=("/health", 200),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/health"
        record.status_code = 200
        record.latency_ms = 1.25

        parsed = json.loads(formatter.format(record))
        self.assertEqual(parsed["level"], "INFO")
        self.assertEqual(parsed["logger"], "app.access")
        self.assertEqual(parsed["message"], "GET /health -> 200")
        self.assertEqual(parsed["method"], "GET")
        self.assertEqual(parsed["path"], "/health")
        self.assertEqual(parsed["status_code"], 200)
        self.assertEqual(parsed["latency_ms"], 1.25)
        self.assertIn("timestamp", parsed)

    def test_metrics_registry_renders_prometheus_format(self) -> None:
        reg = MetricsRegistry()
        reg.register_metric("http_requests_total", "counter", "Total HTTP requests")
        reg.register_metric("vsl_active_ws_sessions", "gauge", "Active WS sessions")
        reg.register_metric("vsl_inference_latency_ms", "histogram", "Inference latency")

        reg.inc_counter("http_requests_total", method="GET", path="/health", status="200")
        reg.inc_counter("http_requests_total", method="GET", path="/health", status="200")
        reg.set_gauge("vsl_active_ws_sessions", 3.0)
        reg.observe_histogram("vsl_inference_latency_ms", 18.5, region="all")

        output = reg.render_prometheus()
        self.assertIn("# TYPE http_requests_total counter", output)
        self.assertIn('http_requests_total{method="GET",path="/health",status="200"} 2.0', output)
        self.assertIn("vsl_active_ws_sessions 3.0", output)
        self.assertIn('vsl_inference_latency_ms_bucket{le="25.0",region="all"} 1', output)
        self.assertIn('vsl_inference_latency_ms_count{region="all"} 1', output)


class TestGlossToSentence(unittest.TestCase):
    def test_rule_fallback_deduplicates_and_formats_sentence(self) -> None:
        with patch.dict(os.environ, {"LLM_API_KEY": ""}, clear=False):
            result = glosses_to_sentence(["TÔI", "TÔI", "MUỐN", "UỐNG_NƯỚC", "   "])
        self.assertEqual(result.provider, "rule_fallback")
        self.assertIsNone(result.model)
        self.assertEqual(result.glosses, ["TÔI", "TÔI", "MUỐN", "UỐNG_NƯỚC"])
        self.assertEqual(result.sentence, "Tôi muốn uống nước.")

    def test_llm_provider_used_when_api_key_present(self) -> None:
        with (
            patch.dict(os.environ, {"LLM_API_KEY": "test-key", "LLM_MODEL": "gpt-4o-mini"}, clear=False),
            patch("app.services.gloss_to_sentence._call_openai_compatible_llm", return_value="Tôi muốn uống nước."),
        ):
            result = glosses_to_sentence(["TÔI", "MUỐN", "UỐNG", "NƯỚC"], region="bac")
        self.assertEqual(result.provider, "llm")
        self.assertEqual(result.model, "gpt-4o-mini")
        self.assertEqual(result.sentence, "Tôi muốn uống nước.")

    def test_llm_network_error_falls_back_gracefully(self) -> None:
        with (
            patch.dict(os.environ, {"LLM_API_KEY": "test-key"}, clear=False),
            patch("app.services.gloss_to_sentence._call_openai_compatible_llm", side_effect=TimeoutError("timeout")),
        ):
            result = glosses_to_sentence(["XIN", "CHÀO"])
        self.assertEqual(result.provider, "rule_fallback")
        self.assertEqual(result.sentence, "Xin chào.")


if __name__ == "__main__":
    unittest.main()
