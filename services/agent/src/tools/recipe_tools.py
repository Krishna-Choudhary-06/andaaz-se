"""Six focused Strands @tool functions for multimodal recipe synthesis."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, TypeVar

import boto3
from pydantic import ValidationError

from ..schemas import Recipe

try:
    from strands import tool
except ImportError:  # pragma: no cover - allows local testing before strands-agents install
    _F = TypeVar("_F", bound=Callable[..., Any])

    def tool(func: _F) -> _F:
        """Fallback no-op decorator when strands-agents is not installed."""
        return func


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VAGUE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("thoda sa", "thoda sa"),
    ("swaad anusar", "swaad anusar"),
    ("swad anusar", "swad anusar"),
    ("andaaz se", "andaaz se"),
    ("mutthi bhar", "mutthi bhar"),
    ("halka sa", "halka sa"),
)
_KNOWN_INGREDIENTS: tuple[str, ...] = (
    "jeera",
    "namak",
    "tel",
    "ghee",
    "haldi",
    "mirch",
    "aloo",
    "pyaaz",
    "tamatar",
    "carrots",
    "milk",
    "sugar",
    "paneer",
    "dhaniya",
    "ginger",
    "garlic",
    "water",
    "paani",
)


def validate_recipe_id(recipe_id: str) -> str:
    """Validate that recipe_id is a safe 1-64 character identifier."""
    cleaned = recipe_id.strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or cleaned.startswith("-"):
        raise ValueError(
            "recipe_id must be 1-64 alphanumeric, underscore, or hyphen characters and cannot start with '-'."
        )
    return cleaned


def resolve_safe_local_file(
    base_dir: str | Path,
    filename: str,
) -> Path:
    """Resolve ``filename`` inside ``base_dir`` and reject any path traversal."""
    root = Path(base_dir).resolve()
    candidate = (root / filename).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Path '{filename}' escapes allowed directory '{root}'.")
    return candidate


def _default_data_dir() -> Path:
    env_dir = os.getenv("ANDAAZ_SE_DATA_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    return (Path(__file__).resolve().parents[4] / "data" / "sample-transcripts").resolve()


def _parse_timestamp_seconds(timestamp: str | float | int | None) -> float:
    if timestamp is None:
        return 0.0
    if isinstance(timestamp, (int, float)):
        return float(timestamp)
    text = str(timestamp).strip()
    if ":" in text:
        parts = text.split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
    return float(text)


def _format_mm_ss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def _read_json_source(
    recipe_id: str,
    local_suffix: str,
    s3_prefix: str,
    *,
    s3_client: Any | None = None,
) -> dict[str, Any]:
    safe_id = validate_recipe_id(recipe_id)
    bucket = os.getenv("UPLOADS_BUCKET", "").strip()
    use_local = os.getenv("ANDAAZ_SE_USE_LOCAL", "").strip().lower() in {"1", "true", "yes"}

    if use_local or not bucket:
        data_dir = _default_data_dir()
        target = resolve_safe_local_file(data_dir, f"{safe_id}_{local_suffix}.json")
        if not target.is_file():
            raise FileNotFoundError(f"Sample data file not found: {target}")
        return json.loads(target.read_text(encoding="utf-8"))

    client = s3_client or boto3.client("s3")
    response = client.get_object(Bucket=bucket, Key=f"{s3_prefix}/{safe_id}.json")
    return json.loads(response["Body"].read())


@tool
def get_transcript(recipe_id: str) -> dict[str, Any]:
    """Load the timestamped speech transcript for ``recipe_id`` from local sample data or S3."""
    return _read_json_source(recipe_id, "transcript", "transcriptions")


@tool
def get_visual_observations(recipe_id: str) -> dict[str, Any]:
    """Load the batched 5-second visual observations for ``recipe_id`` from local sample data or S3."""
    return _read_json_source(recipe_id, "visual", "visual-analysis")


@tool
def align_timestamps(
    transcript: dict[str, Any] | list[dict[str, Any]],
    observations: dict[str, Any] | list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Align speech transcript segments with the nearest visual observation by timestamp."""
    segments: list[dict[str, Any]]
    if isinstance(transcript, dict):
        if isinstance(transcript.get("segments"), list):
            segments = transcript["segments"]
        else:
            results = transcript.get("results") or {}
            segments = results.get("audio_segments") or []
    else:
        segments = transcript

    obs_list: list[dict[str, Any]]
    if isinstance(observations, dict):
        obs_list = observations.get("frames") or []
    else:
        obs_list = observations

    obs_with_sec = [
        (_parse_timestamp_seconds(obs.get("timestamp")), obs) for obs in obs_list
    ]

    aligned: list[dict[str, Any]] = []
    if not segments and obs_with_sec:
        for sec, obs in obs_with_sec:
            action = str(obs.get("action") or "").strip()
            state = str(obs.get("visual_state") or "").strip()
            speech_fallback = "; ".join(part for part in (action, state) if part) or "Visual cooking step"
            aligned.append(
                {
                    "timestamp": _format_mm_ss(sec),
                    "start_time": sec,
                    "end_time": sec + 5.0,
                    "speech": f"[Visual only] {speech_fallback}",
                    "visual_objects": list(obs.get("objects", [])),
                    "visual_action": action,
                    "visual_state": state,
                }
            )
        return aligned

    for seg in segments:
        start_sec = _parse_timestamp_seconds(seg.get("start_time"))
        end_sec = _parse_timestamp_seconds(seg.get("end_time", start_sec))
        text = str(seg.get("text") or seg.get("transcript") or "").strip()
        if not text:
            continue

        nearest_obs: dict[str, Any] | None = None
        if obs_with_sec:
            _, nearest_obs = min(
                obs_with_sec,
                key=lambda item: abs(item[0] - start_sec),
            )

        aligned.append(
            {
                "timestamp": _format_mm_ss(start_sec),
                "start_time": start_sec,
                "end_time": end_sec,
                "speech": text,
                "visual_objects": list(nearest_obs.get("objects", [])) if nearest_obs else [],
                "visual_action": str(nearest_obs.get("action", "")) if nearest_obs else "",
                "visual_state": str(nearest_obs.get("visual_state", "")) if nearest_obs else "",
            }
        )

    return aligned


@tool
def extract_ingredients(aligned_data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract candidate ingredients from aligned speech and visual objects without inventing quantities."""
    seen: dict[str, dict[str, Any]] = {}

    for entry in aligned_data:
        speech = str(entry.get("speech") or "")
        lowered = speech.lower()
        vague_match = next(
            (expr for expr, _ in _VAGUE_PATTERNS if expr in lowered),
            None,
        )

        for name in _KNOWN_INGREDIENTS:
            if name in lowered:
                existing = seen.get(name)
                if not existing:
                    seen[name] = {
                        "name": name,
                        "quantity": vague_match,
                        "confidence": "low" if vague_match else "medium",
                    }
                elif vague_match and not existing.get("quantity"):
                    existing["quantity"] = vague_match
                    existing["confidence"] = "low"

        for obj in entry.get("visual_objects") or []:
            obj_name = str(obj).strip().lower()
            if not obj_name or obj_name in {"cooking pan", "pan", "spoon", "spatula", "bowl"}:
                continue
            if obj_name not in seen:
                seen[obj_name] = {
                    "name": obj_name,
                    "quantity": None,
                    "confidence": "medium",
                }

    return list(seen.values())


@tool
def generate_recipe(
    title: str,
    ingredients: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    uncertain_details: list[str],
) -> dict[str, Any]:
    """Assemble the structured recipe dictionary from extracted components."""
    return {
        "title": title,
        "ingredients": ingredients,
        "steps": steps,
        "uncertain_details": uncertain_details,
    }


@tool
def validate_recipe(recipe_json: dict[str, Any] | str) -> dict[str, Any]:
    """Validate recipe JSON strictly against the Recipe Pydantic v2 schema."""
    try:
        if isinstance(recipe_json, str):
            validated = Recipe.model_validate_json(recipe_json)
        else:
            validated = Recipe.model_validate(recipe_json)
        return {"valid": True, "recipe": validated.model_dump()}
    except ValidationError as exc:
        return {
            "valid": False,
            "errors": exc.errors(include_url=False),
        }
