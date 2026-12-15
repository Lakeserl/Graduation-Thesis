"""Shared token extraction helpers for HTTP Bearer headers and WebSocket first-frame auth."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Optional


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    """Parse ``Authorization: Bearer <token>`` header."""
    if not authorization:
        return None
    parts = authorization.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1]:
        return parts[1]
    return None


def resolve_http_token(
    authorization: Optional[str],
    legacy_token: Optional[str] = None,
) -> Optional[str]:
    """Prefer ``Authorization: Bearer`` header; fall back to legacy form/query token."""
    bearer = extract_bearer_token(authorization)
    if bearer:
        return bearer
    if legacy_token:
        cleaned = legacy_token.strip()
        if cleaned:
            return cleaned
    return None


async def resolve_ws_token(
    websocket: Any,
    query_token: Optional[str] = None,
    timeout_s: float = 5.0,
) -> Optional[str]:
    """Resolve JWT from WS ``Authorization`` header, query fallback, or first-frame auth."""
    headers = getattr(websocket, "headers", None) or {}
    auth_header = headers.get("authorization") or headers.get("Authorization")
    bearer = extract_bearer_token(auth_header)
    if bearer:
        return bearer

    if query_token and query_token.strip():
        return query_token.strip()

    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=timeout_s)
        msg = json.loads(raw)
    except (asyncio.TimeoutError, TimeoutError, json.JSONDecodeError, Exception):
        return None

    if isinstance(msg, dict) and msg.get("type") == "auth":
        token = msg.get("token")
        if isinstance(token, str) and token.strip():
            return token.strip()
    return None
