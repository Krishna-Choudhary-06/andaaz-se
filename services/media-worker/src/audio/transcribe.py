"""Amazon Transcribe integration and DynamoDB transcript reference tracking."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

import boto3

from .extractor import audio_s3_key

DEFAULT_LANGUAGE_CODE = "hi-IN"
DEFAULT_HINGLISH_OPTIONS = ["hi-IN", "en-IN"]


def transcription_s3_key(recipe_id: str) -> str:
    """Return the canonical S3 object key for a recipe's Transcribe JSON output."""
    cleaned = recipe_id.strip()
    if not cleaned:
        raise ValueError("recipe_id must be a non-empty string.")
    return f"transcriptions/{cleaned}.json"


def _sanitize_job_name(raw_name: str) -> str:
    chars: list[str] = []
    prev_dash = False
    for ch in raw_name:
        if ch.isascii() and (ch.isalnum() or ch in "._-"):
            chars.append(ch)
            prev_dash = False
        elif not prev_dash:
            chars.append("-")
            prev_dash = True
    sanitized = "".join(chars).strip("-")
    if not sanitized:
        raise ValueError("job_name must contain at least one alphanumeric character.")
    return sanitized[:200]


def resolve_language_config(
    language_code: str | None = None,
    language_options: list[str] | None = None,
) -> dict[str, Any]:
    """Build Amazon Transcribe language settings from args or environment variables.

    Defaults to ``hi-IN``. Set ``TRANSCRIBE_LANGUAGE_CODE`` to ``auto`` or
    ``hinglish`` (or pass ``language_code="hinglish"``) to enable multi-language
    identification across ``hi-IN`` and ``en-IN`` (overridable via
    ``TRANSCRIBE_LANGUAGE_OPTIONS``).
    """
    configured = (
        language_code
        if language_code is not None
        else os.getenv("TRANSCRIBE_LANGUAGE_CODE", DEFAULT_LANGUAGE_CODE)
    ).strip()

    if configured.lower() in {"auto", "hinglish"}:
        env_options = os.getenv("TRANSCRIBE_LANGUAGE_OPTIONS", "")
        options = (
            language_options
            if language_options is not None
            else [item.strip() for item in env_options.split(",") if item.strip()]
        )
        if not options:
            options = list(DEFAULT_HINGLISH_OPTIONS)
        return {
            "IdentifyLanguage": True,
            "LanguageOptions": options,
            "label": ",".join(options),
        }

    resolved = configured or DEFAULT_LANGUAGE_CODE
    return {
        "LanguageCode": resolved,
        "label": resolved,
    }


def start_transcription_job(
    bucket: str,
    recipe_id: str,
    *,
    audio_key: str | None = None,
    job_name: str | None = None,
    language_code: str | None = None,
    language_options: list[str] | None = None,
    transcribe_client: Any | None = None,
) -> dict[str, Any]:
    """Start an asynchronous Amazon Transcribe job outputting to transcriptions/{recipe_id}.json."""
    client = transcribe_client or boto3.client("transcribe")
    source_key = audio_key or audio_s3_key(recipe_id)
    output_key = transcription_s3_key(recipe_id)
    resolved_job_name = _sanitize_job_name(job_name or f"andaaz-se-{recipe_id}")
    lang_config = resolve_language_config(language_code, language_options)

    request_kwargs: dict[str, Any] = {
        "TranscriptionJobName": resolved_job_name,
        "Media": {"MediaFileUri": f"s3://{bucket}/{source_key}"},
        "MediaFormat": "wav",
        "OutputBucketName": bucket,
        "OutputKey": output_key,
    }
    if lang_config.get("IdentifyLanguage"):
        request_kwargs["IdentifyLanguage"] = True
        request_kwargs["LanguageOptions"] = lang_config["LanguageOptions"]
    else:
        request_kwargs["LanguageCode"] = lang_config["LanguageCode"]

    response = client.start_transcription_job(**request_kwargs)
    job = response.get("TranscriptionJob", {})
    return {
        "jobName": job.get("TranscriptionJobName", resolved_job_name),
        "outputKey": output_key,
        "language": lang_config["label"],
        "status": job.get("TranscriptionJobStatus", "IN_PROGRESS"),
    }


def get_transcription_job_status(
    job_name: str,
    *,
    transcribe_client: Any | None = None,
) -> dict[str, Any]:
    """Fetch the current status and metadata of an Amazon Transcribe job."""
    client = transcribe_client or boto3.client("transcribe")
    response = client.get_transcription_job(TranscriptionJobName=job_name)
    job = response["TranscriptionJob"]
    transcript = job.get("Transcript") or {}
    return {
        "jobName": job.get("TranscriptionJobName", job_name),
        "status": job.get("TranscriptionJobStatus", "UNKNOWN"),
        "languageCode": job.get("LanguageCode"),
        "transcriptFileUri": transcript.get("TranscriptFileUri"),
        "failureReason": job.get("FailureReason"),
    }


def _parse_items_fallback(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group word-level Transcribe items into sentence-like timestamped segments."""
    segments: list[dict[str, Any]] = []
    tokens: list[str] = []
    confidences: list[float] = []
    start_time: float | None = None
    end_time: float | None = None

    def flush() -> None:
        nonlocal tokens, confidences, start_time, end_time
        if not tokens or start_time is None or end_time is None:
            tokens = []
            confidences = []
            start_time = None
            end_time = None
            return
        segment: dict[str, Any] = {
            "start_time": start_time,
            "end_time": end_time,
            "text": " ".join(tokens).strip(),
        }
        if confidences:
            segment["confidence"] = round(sum(confidences) / len(confidences), 4)
        segments.append(segment)
        tokens = []
        confidences = []
        start_time = None
        end_time = None

    for item in items:
        item_type = item.get("type")
        alternatives = item.get("alternatives") or []
        content = (alternatives[0].get("content") if alternatives else "") or ""
        if not content:
            continue

        if item_type == "punctuation":
            if tokens:
                tokens[-1] = f"{tokens[-1]}{content}"
            if content in {".", "!", "?", "।"}:
                flush()
            continue

        raw_start = item.get("start_time")
        raw_end = item.get("end_time")
        if raw_start is not None and raw_end is not None:
            item_start = float(raw_start)
            item_end = float(raw_end)
            if start_time is None:
                start_time = item_start
            end_time = item_end

        tokens.append(content)
        raw_conf = alternatives[0].get("confidence") if alternatives else None
        if raw_conf is not None:
            confidences.append(float(raw_conf))

    flush()
    return segments


def parse_transcribe_json(payload: dict[str, Any] | str | bytes) -> list[dict[str, Any]]:
    """Extract timestamped text segments from an Amazon Transcribe JSON payload."""
    if isinstance(payload, (str, bytes)):
        data = json.loads(payload)
    else:
        data = payload

    results = data.get("results") or {}
    audio_segments = results.get("audio_segments")
    if isinstance(audio_segments, list) and audio_segments:
        parsed: list[dict[str, Any]] = []
        for seg in audio_segments:
            text = (seg.get("transcript") or "").strip()
            if not text:
                continue
            parsed.append(
                {
                    "start_time": float(seg["start_time"]),
                    "end_time": float(seg["end_time"]),
                    "text": text,
                }
            )
        return parsed

    items = results.get("items")
    if isinstance(items, list) and items:
        return _parse_items_fallback(items)

    return []


def load_and_parse_transcript_from_s3(
    bucket: str,
    output_key: str,
    *,
    s3_client: Any | None = None,
) -> list[dict[str, Any]]:
    """Download a Transcribe output JSON from S3 and return timestamped segments."""
    client = s3_client or boto3.client("s3")
    response = client.get_object(Bucket=bucket, Key=output_key)
    raw_body = response["Body"].read()
    return parse_transcribe_json(raw_body)


def record_transcript_reference(
    table_name: str,
    recipe_id: str,
    s3_key: str,
    language: str,
    status: str,
    *,
    job_name: str | None = None,
    dynamodb_resource: Any | None = None,
) -> dict[str, Any]:
    """Write or update the TRANSCRIPT#V01 reference item in AndaazSeTable."""
    resource = dynamodb_resource or boto3.resource("dynamodb")
    table = resource.Table(table_name)
    item: dict[str, Any] = {
        "PK": f"RECIPE#{recipe_id}",
        "SK": "TRANSCRIPT#V01",
        "entityType": "TRANSCRIPT",
        "recipeId": recipe_id,
        "s3Key": s3_key,
        "language": language,
        "status": status,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if job_name:
        item["jobName"] = job_name

    table.put_item(Item=item)
    return item
