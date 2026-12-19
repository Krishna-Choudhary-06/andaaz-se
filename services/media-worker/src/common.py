"""Shared validation and security helpers for media-worker modules."""

from __future__ import annotations

import os
import re
from pathlib import Path

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SHELL_METACHARS = (";", "&", "|", "`", "$", ">", "<", "\n", "\r")


def validate_recipe_id(recipe_id: str) -> str:
    """Validate that recipe_id is a safe 1-64 char identifier."""
    cleaned = recipe_id.strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or cleaned.startswith("-"):
        raise ValueError(
            "recipe_id must be 1-64 alphanumeric, underscore, or hyphen characters and cannot start with '-'."
        )
    return cleaned


def validate_s3_key(object_key: str, label: str = "S3 key") -> str:
    """Reject empty, absolute, or parent-traversal S3 object keys."""
    if not object_key or ".." in object_key.split("/") or object_key.startswith("/"):
        raise ValueError(f"Invalid {label}.")
    return object_key


def validate_cli_arg_path(path: Path, label: str) -> None:
    """Reject paths containing null bytes or leading '-' to prevent argument injection."""
    path_str = str(path)
    if "\x00" in path_str:
        raise ValueError(f"{label} contains an invalid null byte.")
    if path.name.startswith("-") or path_str.startswith("-"):
        raise ValueError(f"{label} cannot start with '-' (argument injection guard).")


def validate_ffmpeg_bin(ffmpeg_bin: str) -> str:
    """Validate the ffmpeg executable name or path."""
    cleaned = ffmpeg_bin.strip()
    if not cleaned or cleaned.startswith("-") or "\x00" in cleaned:
        raise ValueError("Invalid ffmpeg executable name or path.")
    if any(ch in cleaned for ch in _SHELL_METACHARS):
        raise ValueError("Invalid characters in ffmpeg executable path.")
    return cleaned


def resolve_ffmpeg_bin(ffmpeg_bin: str | None = None) -> str:
    """Resolve the ffmpeg executable from argument, FFMPEG_BIN env var, or 'ffmpeg'."""
    candidate = ffmpeg_bin if ffmpeg_bin is not None else os.getenv("FFMPEG_BIN", "ffmpeg")
    return validate_ffmpeg_bin(candidate)


def resolve_within_allowed_dir(
    target_path: str | Path,
    allowed_dir: str | Path | None,
    label: str,
    *,
    must_exist: bool = False,
) -> Path:
    """Canonicalize target_path and verify it stays inside allowed_dir when provided."""
    resolved = Path(target_path).resolve(strict=must_exist)
    if allowed_dir is not None:
        base_dir = Path(allowed_dir).resolve()
        if not resolved.is_relative_to(base_dir):
            raise ValueError(f"{label} escapes allowed directory: {base_dir}")
    validate_cli_arg_path(resolved, label)
    return resolved
