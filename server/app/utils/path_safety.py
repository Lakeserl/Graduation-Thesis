"""Filesystem path safety helpers for multi-tenant user storage."""

from __future__ import annotations

from pathlib import Path

_FORBIDDEN_PATH_CHARS = frozenset({"/", "\\", "\x00", "*", "?", "[", "]"})


def safe_path_segment(value: str, field_name: str = "identifier") -> str:
    """Validate a single path component against traversal and glob injection."""
    if not isinstance(value, str):
        raise ValueError(f"Invalid {field_name}: must be a string")
    cleaned = value.strip()
    if not cleaned or cleaned in (".", "..") or ".." in cleaned:
        raise ValueError(f"Invalid {field_name}: path traversal not allowed")
    if any(ch in _FORBIDDEN_PATH_CHARS for ch in cleaned):
        raise ValueError(f"Invalid {field_name}: contains forbidden path characters")
    return cleaned


def resolve_within(base_dir: Path, *segments: str) -> Path:
    """Resolve ``base_dir / segments`` and assert it remains inside ``base_dir``."""
    base_resolved = base_dir.resolve()
    target = base_resolved.joinpath(*segments).resolve()
    try:
        target.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError(f"Resolved path escapes base directory: {base_dir}") from exc
    return target


def matches_user_artifact_name(filename: str, user_id: str) -> bool:
    """Return True only when ``filename`` belongs to ``user_id`` on a delimiter boundary.

    Prevents prefix-collision bugs where ``user_1`` would delete ``user_10``.
    """
    safe_uid = safe_path_segment(user_id, "user_id")
    return (
        filename == safe_uid
        or filename.startswith(f"{safe_uid}.")
        or filename.startswith(f"{safe_uid}_")
        or f"_{safe_uid}." in filename
        or f"_{safe_uid}_" in filename
    )
