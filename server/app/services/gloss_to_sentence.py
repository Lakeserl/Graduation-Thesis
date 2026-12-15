"""LLM post-processing service to convert VSL gloss sequences into natural Vietnamese.

Supports any OpenAI-compatible Chat Completions endpoint via environment variables:
- ``LLM_API_KEY``: API key (if unset, uses deterministic rule-based fallback).
- ``LLM_BASE_URL``: Base URL (default ``https://api.openai.com/v1``).
- ``LLM_MODEL``: Model name (default ``gpt-4o-mini``).
- ``LLM_TIMEOUT_S``: Request timeout in seconds (default ``8.0``).
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are a Vietnamese Sign Language (VSL) linguistic post-processor. "
    "Convert the provided sequence of VSL gloss tokens into a single natural, "
    "grammatically correct Vietnamese sentence without adding new facts. "
    "Return only the Vietnamese sentence."
)


@dataclass(frozen=True)
class GlossTranslationResult:
    sentence: str
    glosses: List[str]
    provider: str
    model: Optional[str]
    latency_ms: float


def _normalize_glosses(glosses: List[str]) -> List[str]:
    cleaned: List[str] = []
    for item in glosses:
        token = re.sub(r"\s+", " ", item.strip())
        if token:
            cleaned.append(token)
    return cleaned


def _rule_based_fallback(glosses: List[str]) -> str:
    """Join normalized gloss tokens into a readable Vietnamese sentence."""
    if not glosses:
        return ""

    # Collapse consecutive duplicate signs emitted by sliding-window inference.
    deduped: List[str] = []
    for token in glosses:
        if not deduped or deduped[-1].lower() != token.lower():
            deduped.append(token)

    joined = " ".join(deduped).replace("_", " ").strip()
    if not joined:
        return ""
    sentence = joined[0].upper() + joined[1:].lower()
    if sentence[-1] not in ".!?":
        sentence += "."
    return sentence


def _call_openai_compatible_llm(
    glosses: List[str],
    region: str,
    api_key: str,
    base_url: str,
    model: str,
    timeout_s: float,
) -> str:
    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    parsed_scheme = urllib.parse.urlparse(endpoint).scheme.lower()
    if parsed_scheme not in ("http", "https"):
        raise ValueError(f"Unsupported LLM_BASE_URL scheme: {parsed_scheme!r}")
    user_content = (
        f"Region: {region}\n"
        f"VSL gloss sequence: {' | '.join(glosses)}"
    )
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 128,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    req = urllib.request.Request(  # noqa: S310 - scheme validated above as http/https
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 - scheme validated above as http/https
        body = json.loads(resp.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"].strip()
    if not content:
        raise ValueError("LLM returned empty content")
    return content


def glosses_to_sentence(
    glosses: List[str],
    region: str = "all",
) -> GlossTranslationResult:
    """Convert a sequence of VSL gloss tokens into a natural Vietnamese sentence."""
    start = time.perf_counter()
    normalized = _normalize_glosses(glosses)
    if not normalized:
        return GlossTranslationResult(
            sentence="",
            glosses=[],
            provider="rule_fallback",
            model=None,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )

    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
    timeout_s = float(os.getenv("LLM_TIMEOUT_S", "8.0"))

    if api_key:
        try:
            sentence = _call_openai_compatible_llm(
                glosses=normalized,
                region=region,
                api_key=api_key,
                base_url=base_url,
                model=model,
                timeout_s=timeout_s,
            )
            return GlossTranslationResult(
                sentence=sentence,
                glosses=normalized,
                provider="llm",
                model=model,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            )
        except (urllib.error.URLError, urllib.error.HTTPError, KeyError, IndexError, ValueError, TimeoutError) as exc:
            logger.warning("LLM gloss-to-sentence failed, falling back to rule-based: %s", exc)

    sentence = _rule_based_fallback(normalized)
    return GlossTranslationResult(
        sentence=sentence,
        glosses=normalized,
        provider="rule_fallback",
        model=None,
        latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
    )
