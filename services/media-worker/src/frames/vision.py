"""Batched vision analysis with pluggable provider, S3 caching, and DynamoDB tracking."""

from __future__ import annotations

import base64
import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, Sequence

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

from ..common import validate_recipe_id
from .extractor import ExtractedFrame

DEFAULT_BATCH_SIZE = 5
DEFAULT_BEDROCK_MODEL_ID = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
DEFAULT_GEMINI_MODEL_ID = "gemini-3.5-flash-lite"


class VisionProvider(Protocol):
    """Protocol for batched multimodal frame analysis providers."""

    def analyze_batch(self, frames: Sequence[FrameInput]) -> list[dict[str, Any]]:
        """Analyze a batch of frames and return structured per-timestamp dicts."""


class FrameInput:
    """In-memory frame payload passed to a VisionProvider."""

    def __init__(
        self,
        *,
        index: int,
        timestamp: str,
        image_bytes: bytes,
        s3_key: str = "",
    ) -> None:
        self.index = index
        self.timestamp = timestamp
        self.image_bytes = image_bytes
        self.s3_key = s3_key


def visual_analysis_s3_key(recipe_id: str) -> str:
    """Return the canonical S3 cache key visual-analysis/{recipe_id}.json."""
    return f"visual-analysis/{validate_recipe_id(recipe_id)}.json"


def _normalize_entry(raw: dict[str, Any], fallback_timestamp: str) -> dict[str, Any]:
    objects = raw.get("objects")
    if not isinstance(objects, list):
        objects = []
    return {
        "timestamp": str(raw.get("timestamp") or fallback_timestamp),
        "objects": [str(item) for item in objects],
        "action": str(raw.get("action") or ""),
        "visual_state": str(raw.get("visual_state") or ""),
    }


class MockVisionProvider:
    """Deterministic zero-cost vision provider for local testing and dry runs."""

    def analyze_batch(self, frames: Sequence[FrameInput]) -> list[dict[str, Any]]:
        return [
            {
                "timestamp": frame.timestamp,
                "objects": ["cooking pan", "ingredients"],
                "action": "cooking preparation (mock)",
                "visual_state": f"frame {frame.index} captured at {frame.timestamp}",
            }
            for frame in frames
        ]


class BedrockVisionProvider:
    """Amazon Bedrock Converse multimodal batch analyzer."""

    def __init__(
        self,
        *,
        model_id: str | None = None,
        bedrock_client: Any | None = None,
    ) -> None:
        self.model_id = (
            model_id
            or os.getenv("BEDROCK_VISION_MODEL_ID", DEFAULT_BEDROCK_MODEL_ID)
        ).strip()
        self._client = bedrock_client or boto3.client("bedrock-runtime")

    def analyze_batch(self, frames: Sequence[FrameInput]) -> list[dict[str, Any]]:
        if not frames:
            return []

        timestamps = [frame.timestamp for frame in frames]
        prompt = (
            "Analyze these sequential cooking video frames in order for timestamps "
            f"{', '.join(timestamps)}. Return ONLY a valid JSON array with one object per "
            "frame using this exact schema: "
            '{"timestamp": "MM:SS", "objects": ["item1", "item2"], '
            '"action": "short verb phrase", "visual_state": "short visual state"}.'
        )

        content: list[dict[str, Any]] = [{"text": prompt}]
        for frame in frames:
            content.append({"text": f"Frame at {frame.timestamp}:"})
            content.append(
                {
                    "image": {
                        "format": "jpeg",
                        "source": {"bytes": frame.image_bytes},
                    }
                }
            )

        try:
            response = self._client.converse(
                modelId=self.model_id,
                messages=[{"role": "user", "content": content}],
                inferenceConfig={"temperature": 0.1, "maxTokens": 1024},
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"ValidationException", "AccessDeniedException", "AccessDenied"}:
                logger.warning(
                    "Bedrock Converse unavailable (%s: %s); falling back.",
                    code,
                    exc,
                )
                if os.getenv("GEMINI_API_KEY", "").strip():
                    return GeminiVisionProvider().analyze_batch(frames)
                return MockVisionProvider().analyze_batch(frames)
            raise

        output_parts = response["output"]["message"]["content"]
        raw_text = "".join(part.get("text", "") for part in output_parts).strip()
        parsed = _extract_json_array(raw_text)

        results: list[dict[str, Any]] = []
        for idx, frame in enumerate(frames):
            item = parsed[idx] if idx < len(parsed) and isinstance(parsed[idx], dict) else {}
            results.append(_normalize_entry(item, frame.timestamp))
        return results


class GeminiVisionProvider:
    """Google Gemini REST multimodal batch analyzer using standard-library HTTP."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_id: str | None = None,
    ) -> None:
        self.api_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required for GeminiVisionProvider.")
        raw_model = (
            model_id
            or os.getenv("GEMINI_MODEL_ID")
            or DEFAULT_GEMINI_MODEL_ID
        ).strip()
        if raw_model.startswith("models/"):
            raw_model = raw_model[len("models/") :]
        self.model_id = raw_model or DEFAULT_GEMINI_MODEL_ID

    def _post_generate_content(self, model_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_id}:generateContent"
        )
        req = urllib.request.Request(
            url,
            data=json.dumps(
                {
                    "contents": [{"parts": parts}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1024},
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def analyze_batch(self, frames: Sequence[FrameInput]) -> list[dict[str, Any]]:
        if not frames:
            return []

        timestamps = [frame.timestamp for frame in frames]
        prompt = (
            "Analyze these sequential cooking video frames in order for timestamps "
            f"{', '.join(timestamps)}. Return ONLY a valid JSON array with one object per "
            "frame using this exact schema: "
            '{"timestamp": "MM:SS", "objects": ["item1", "item2"], '
            '"action": "short verb phrase", "visual_state": "short visual state"}.'
        )

        parts: list[dict[str, Any]] = [{"text": prompt}]
        for frame in frames:
            parts.append({"text": f"Frame at {frame.timestamp}:"})
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": base64.b64encode(frame.image_bytes).decode("ascii"),
                    }
                }
            )

        try:
            payload = self._post_generate_content(self.model_id, parts)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            logger.warning(
                "Gemini vision HTTP %s for model '%s': %s",
                exc.code,
                self.model_id,
                body,
            )
            if exc.code == 404 and self.model_id != DEFAULT_GEMINI_MODEL_ID:
                try:
                    payload = self._post_generate_content(DEFAULT_GEMINI_MODEL_ID, parts)
                except (urllib.error.HTTPError, urllib.error.URLError) as fallback_exc:
                    logger.warning(
                        "Gemini vision fallback model '%s' failed (%s); falling back to MockVisionProvider.",
                        DEFAULT_GEMINI_MODEL_ID,
                        fallback_exc,
                    )
                    return MockVisionProvider().analyze_batch(frames)
            else:
                logger.warning(
                    "Gemini vision unavailable (HTTP %s); falling back to MockVisionProvider.",
                    exc.code,
                )
                return MockVisionProvider().analyze_batch(frames)
        except urllib.error.URLError as exc:
            logger.warning(
                "Gemini vision network error (%s); falling back to MockVisionProvider.",
                exc,
            )
            return MockVisionProvider().analyze_batch(frames)

        candidates = payload.get("candidates") or []
        raw_parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        raw_text = "".join(part.get("text", "") for part in raw_parts).strip()
        parsed = _extract_json_array(raw_text)

        results: list[dict[str, Any]] = []
        for idx, frame in enumerate(frames):
            item = parsed[idx] if idx < len(parsed) and isinstance(parsed[idx], dict) else {}
            results.append(_normalize_entry(item, frame.timestamp))
        return results


def _extract_json_array(raw_text: str) -> list[Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    loaded = json.loads(text)
    if not isinstance(loaded, list):
        raise ValueError("Vision model response must be a JSON array.")
    return loaded


def get_vision_provider(provider_name: str | None = None) -> VisionProvider:
    """Instantiate a VisionProvider from ``provider_name`` or ``VISION_PROVIDER`` (defaults to ``bedrock``)."""
    raw = (
        provider_name
        if provider_name is not None
        else os.getenv("VISION_PROVIDER", "bedrock")
    ).strip().lower() or "bedrock"

    if raw in {"mock", "dry-run", "dry_run"}:
        return MockVisionProvider()
    if raw == "gemini":
        return GeminiVisionProvider()
    if raw == "bedrock":
        return BedrockVisionProvider()
    raise ValueError(f"Unsupported VISION_PROVIDER: '{raw}'.")


def analyze_frames_in_batches(
    frames: Sequence[FrameInput],
    *,
    provider: VisionProvider | None = None,
    batch_size: int | None = None,
) -> list[dict[str, Any]]:
    """Process frames in batches so vision calls are minimized."""
    resolved_batch_size = (
        batch_size
        if batch_size is not None
        else int(os.getenv("VISION_BATCH_SIZE", str(DEFAULT_BATCH_SIZE)))
    )
    if resolved_batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    active_provider = provider or get_vision_provider()
    results: list[dict[str, Any]] = []

    for start in range(0, len(frames), resolved_batch_size):
        batch = frames[start : start + resolved_batch_size]
        batch_results = active_provider.analyze_batch(batch)
        for idx, frame in enumerate(batch):
            entry = (
                batch_results[idx]
                if idx < len(batch_results) and isinstance(batch_results[idx], dict)
                else {}
            )
            normalized = _normalize_entry(entry, frame.timestamp)
            if frame.s3_key:
                normalized["s3Key"] = frame.s3_key
            normalized["index"] = frame.index
            results.append(normalized)

    return results


def load_local_frame_inputs(frames: Sequence[ExtractedFrame]) -> list[FrameInput]:
    """Read extracted local JPEG frames into FrameInput objects."""
    return [
        FrameInput(
            index=frame.index,
            timestamp=frame.timestamp,
            image_bytes=Path(frame.path).read_bytes(),
        )
        for frame in frames
    ]


def analyze_and_cache_s3_frames(
    bucket: str,
    recipe_id: str,
    frame_records: Sequence[dict[str, Any]],
    *,
    provider: VisionProvider | None = None,
    batch_size: int | None = None,
    force_refresh: bool = False,
    s3_client: Any | None = None,
) -> dict[str, Any]:
    """Analyze S3 frames in batches and cache the full output at visual-analysis/{recipe_id}.json."""
    safe_recipe_id = validate_recipe_id(recipe_id)
    cache_key = visual_analysis_s3_key(safe_recipe_id)
    client = s3_client or boto3.client("s3")

    if not force_refresh:
        try:
            cached = client.get_object(Bucket=bucket, Key=cache_key)
            return json.loads(cached["Body"].read())
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code not in {"NoSuchKey", "404", "NotFound"}:
                raise

    frame_inputs: list[FrameInput] = []
    for idx, record in enumerate(frame_records, start=1):
        s3_key = str(record["s3Key"])
        obj = client.get_object(Bucket=bucket, Key=s3_key)
        frame_inputs.append(
            FrameInput(
                index=int(record.get("index", idx)),
                timestamp=str(record["timestamp"]),
                image_bytes=obj["Body"].read(),
                s3_key=s3_key,
            )
        )

    observations = analyze_frames_in_batches(
        frame_inputs,
        provider=provider,
        batch_size=batch_size,
    )
    payload = {
        "recipeId": safe_recipe_id,
        "s3Key": cache_key,
        "frames": observations,
    }
    client.put_object(
        Bucket=bucket,
        Key=cache_key,
        Body=json.dumps(payload, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    return payload


def record_frame_references(
    table_name: str,
    recipe_id: str,
    observations: Sequence[dict[str, Any]],
    *,
    dynamodb_resource: Any | None = None,
) -> list[dict[str, Any]]:
    """Write lightweight FRAME#F001 reference items into AndaazSeTable."""
    safe_recipe_id = validate_recipe_id(recipe_id)
    resource = dynamodb_resource or boto3.resource("dynamodb")
    table = resource.Table(table_name)
    now = datetime.now(timezone.utc).isoformat()
    written: list[dict[str, Any]] = []

    with table.batch_writer() as batch:
        for fallback_idx, obs in enumerate(observations, start=1):
            index = int(obs.get("index", fallback_idx))
            item: dict[str, Any] = {
                "PK": f"RECIPE#{safe_recipe_id}",
                "SK": f"FRAME#F{index:03d}",
                "entityType": "FRAME",
                "recipeId": safe_recipe_id,
                "timestamp": str(obs["timestamp"]),
                "action": str(obs.get("action") or ""),
                "visual_state": str(obs.get("visual_state") or ""),
                "s3Key": str(obs.get("s3Key") or ""),
                "updatedAt": now,
            }
            batch.put_item(Item=item)
            written.append(item)

    return written
