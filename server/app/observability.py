"""Lightweight observability utilities: structured JSON logging and Prometheus metrics.

Provides:
- ``configure_logging()``: configures root logger with JSON or human-readable output
  controlled by ``LOG_FORMAT`` (``"json"`` or ``"text"``) and ``LOG_LEVEL``.
- ``MetricsRegistry`` / ``metrics``: thread-safe in-memory counters, gauges, and
  latency histograms exposed in Prometheus text exposition format at ``/metrics``.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Tuple

try:
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import Response
except ImportError:  # pragma: no cover - allows core unit tests without starlette
    BaseHTTPMiddleware = object  # type: ignore[misc, assignment]
    Request = object  # type: ignore[misc, assignment]
    Response = object  # type: ignore[misc, assignment]


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON objects for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("request_id", "method", "path", "status_code", "latency_ms", "user_id"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    """Configure application logging based on ``LOG_FORMAT`` and ``LOG_LEVEL``."""
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    log_format = os.getenv("LOG_FORMAT", "text").strip().lower()

    root = logging.getLogger()
    root.setLevel(level)

    if not root.handlers:
        handler = logging.StreamHandler()
        root.addHandler(handler)

    formatter: logging.Formatter
    if log_format == "json":
        formatter = JsonLogFormatter()
    else:
        formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s - %(message)s")

    for handler in root.handlers:
        handler.setFormatter(formatter)


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_labels(labels: Tuple[Tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{k}="{_escape_label(v)}"' for k, v in labels)
    return f"{{{inner}}}"


class MetricsRegistry:
    """Thread-safe Prometheus-compatible metrics registry with zero external deps."""

    LATENCY_BUCKETS_MS = (5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 2500.0)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = defaultdict(float)
        self._hist_buckets: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], List[int]] = {}
        self._hist_sum: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = defaultdict(float)
        self._hist_count: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], int] = defaultdict(int)
        self._help: Dict[str, Tuple[str, str]] = {}

    def register_metric(self, name: str, metric_type: str, help_text: str) -> None:
        self._help[name] = (metric_type, help_text)

    def inc_counter(self, name: str, amount: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += amount

    def set_gauge(self, name: str, value: float, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._gauges[key] = value

    def observe_histogram(self, name: str, value: float, **labels: str) -> None:
        label_tuple = tuple(sorted(labels.items()))
        key = (name, label_tuple)
        with self._lock:
            if key not in self._hist_buckets:
                self._hist_buckets[key] = [0] * (len(self.LATENCY_BUCKETS_MS) + 1)
            buckets = self._hist_buckets[key]
            for idx, bound in enumerate(self.LATENCY_BUCKETS_MS):
                if value <= bound:
                    buckets[idx] += 1
            buckets[-1] += 1  # +Inf
            self._hist_sum[key] += value
            self._hist_count[key] += 1

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._hist_buckets.clear()
            self._hist_sum.clear()
            self._hist_count.clear()

    def render_prometheus(self) -> str:
        """Render all recorded metrics in Prometheus text exposition format."""
        lines: List[str] = []
        emitted_headers: set[str] = set()

        def _emit_header(name: str, default_type: str) -> None:
            if name in emitted_headers:
                return
            emitted_headers.add(name)
            m_type, help_text = self._help.get(name, (default_type, name))
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {m_type}")

        with self._lock:
            for (name, labels), val in sorted(self._counters.items()):
                _emit_header(name, "counter")
                lines.append(f"{name}{_format_labels(labels)} {val}")

            for (name, labels), val in sorted(self._gauges.items()):
                _emit_header(name, "gauge")
                lines.append(f"{name}{_format_labels(labels)} {val}")

            for (name, labels), buckets in sorted(self._hist_buckets.items()):
                _emit_header(name, "histogram")
                for idx, bound in enumerate(self.LATENCY_BUCKETS_MS):
                    b_labels = tuple(sorted((*labels, ("le", str(bound)))))
                    lines.append(f"{name}_bucket{_format_labels(b_labels)} {buckets[idx]}")
                inf_labels = tuple(sorted((*labels, ("le", "+Inf"))))
                lines.append(f"{name}_bucket{_format_labels(inf_labels)} {buckets[-1]}")
                lines.append(f"{name}_sum{_format_labels(labels)} {self._hist_sum[(name, labels)]:.4f}")
                lines.append(f"{name}_count{_format_labels(labels)} {self._hist_count[(name, labels)]}")

        return "\n".join(lines) + ("\n" if lines else "")


metrics = MetricsRegistry()
metrics.register_metric("http_requests_total", "counter", "Total HTTP requests processed")
metrics.register_metric("http_request_duration_ms", "histogram", "HTTP request latency in milliseconds")
metrics.register_metric("vsl_inference_total", "counter", "Total VSL sign predictions emitted")
metrics.register_metric("vsl_inference_latency_ms", "histogram", "VSL inference latency in milliseconds")
metrics.register_metric("vsl_active_ws_sessions", "gauge", "Active VSL WebSocket streaming sessions")
metrics.register_metric("vsl_gloss_to_sentence_total", "counter", "Total gloss-to-sentence conversions")


class RequestMetricsMiddleware(BaseHTTPMiddleware):
    """Record HTTP request count, latency, and structured access logs."""

    _logger = logging.getLogger("app.access")

    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            path = request.url.path
            method = request.method
            if path != "/metrics":
                metrics.inc_counter(
                    "http_requests_total",
                    method=method,
                    path=path,
                    status=str(status_code),
                )
                metrics.observe_histogram(
                    "http_request_duration_ms",
                    elapsed_ms,
                    method=method,
                    path=path,
                )
            self._logger.info(
                "%s %s -> %d (%.2fms)",
                method,
                path,
                status_code,
                elapsed_ms,
                extra={
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "latency_ms": round(elapsed_ms, 2),
                },
            )
