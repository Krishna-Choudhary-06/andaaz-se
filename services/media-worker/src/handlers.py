"""AWS Lambda handler entrypoints invoked by the Step Functions pipeline."""

from __future__ import annotations

import base64
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any

import boto3
from botocore.exceptions import ClientError

from .audio import (
    extract_audio_from_s3,
    get_transcription_job_status,
    record_transcript_reference,
    start_transcription_job,
    transcription_s3_key,
)
from .frames import (
    analyze_and_cache_s3_frames,
    extract_frames_from_s3,
    record_frame_references,
)

logger = logging.getLogger(__name__)
DEFAULT_GEMINI_AUDIO_MODEL = "gemini-3.5-flash-lite"


def _transcribe_audio_with_gemini(
    s3_client: Any,
    bucket: str,
    audio_key: str,
) -> list[dict[str, Any]]:
    """Fallback speech-to-text via Gemini when Amazon Transcribe is blocked by SCP."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return []
    model_id = (os.getenv("GEMINI_MODEL_ID") or DEFAULT_GEMINI_AUDIO_MODEL).strip()

    audio_obj = s3_client.get_object(Bucket=bucket, Key=audio_key)
    audio_bytes = audio_obj["Body"].read()
    if not audio_bytes or len(audio_bytes) > 15 * 1024 * 1024:
        logger.warning(
            "Skipping Gemini audio fallback for %s (size=%d bytes).",
            audio_key,
            len(audio_bytes),
        )
        return []

    prompt = (
        "Transcribe the spoken cooking instructions in this audio clip in Hindi/Hinglish "
        "(use Latin/Roman script or Devanagari as spoken, preserving culinary phrases like "
        "'thoda sa', 'swad anusar', 'tadka', 'bhunna'). Return ONLY a JSON array of "
        'timestamped segments: [{"start_time": 0.0, "end_time": 5.0, "text": "..."}]. '
        "If there is no speech, return []."
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_id}:generateContent"
    )
    req = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {
                                "inline_data": {
                                    "mime_type": "audio/wav",
                                    "data": base64.b64encode(audio_bytes).decode("ascii"),
                                }
                            },
                        ]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    candidates = payload.get("candidates") or []
    raw_parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    raw_text = "".join(part.get("text", "") for part in raw_parts).strip()
    if raw_text.startswith("```"):
        lines = raw_text.splitlines()
        if len(lines) >= 3:
            raw_text = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(raw_text)
    if not isinstance(parsed, list):
        return []
    return [
        {
            "start_time": float(seg.get("start_time", 0.0)),
            "end_time": float(seg.get("end_time", seg.get("start_time", 0.0))),
            "text": str(seg.get("text", "")).strip(),
        }
        for seg in parsed
        if isinstance(seg, dict) and str(seg.get("text", "")).strip()
    ]


def audio_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Extract 16kHz mono WAV audio from S3 video and start Amazon Transcribe."""
    bucket = event.get("bucket") or os.environ["UPLOADS_BUCKET"]
    table_name = event.get("tableName") or os.environ["TABLE_NAME"]
    recipe_id = event["recipeId"]
    object_key = event["objectKey"]

    audio_key = extract_audio_from_s3(bucket, object_key, recipe_id)
    output_key = transcription_s3_key(recipe_id)

    try:
        started = start_transcription_job(bucket, recipe_id, audio_key=audio_key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code not in {"AccessDeniedException", "AccessDenied"}:
            raise
        logger.warning(
            "Transcribe StartTranscriptionJob denied for %s (%s); attempting Gemini audio fallback.",
            recipe_id,
            code,
        )
        s3_client = boto3.client("s3")
        segments: list[dict[str, Any]] = []
        fallback_status = "SKIPPED_SCP"
        try:
            segments = _transcribe_audio_with_gemini(s3_client, bucket, audio_key)
            if segments:
                fallback_status = "COMPLETED_GEMINI"
        except (urllib.error.HTTPError, urllib.error.URLError, ValueError, json.JSONDecodeError) as gemini_exc:
            logger.warning("Gemini audio fallback failed for %s: %s", recipe_id, gemini_exc)

        s3_client.put_object(
            Bucket=bucket,
            Key=output_key,
            Body=json.dumps(
                {
                    "recipeId": recipe_id,
                    "status": fallback_status,
                    "segments": segments,
                }
            ).encode("utf-8"),
            ContentType="application/json",
        )
        record_transcript_reference(
            table_name,
            recipe_id,
            output_key,
            os.getenv("TRANSCRIBE_LANGUAGE_CODE", "hi-IN"),
            fallback_status,
        )
        return {
            "recipeId": recipe_id,
            "audioKey": audio_key,
            "jobName": None,
            "outputKey": output_key,
            "language": os.getenv("TRANSCRIBE_LANGUAGE_CODE", "hi-IN"),
            "status": fallback_status,
        }

    record_transcript_reference(
        table_name,
        recipe_id,
        started["outputKey"],
        started["language"],
        started["status"],
        job_name=started["jobName"],
    )
    return {
        "recipeId": recipe_id,
        "audioKey": audio_key,
        "jobName": started["jobName"],
        "outputKey": started["outputKey"],
        "language": started["language"],
        "status": started["status"],
    }


def check_transcribe_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Poll Amazon Transcribe job status and update TRANSCRIPT#V01 when finished."""
    if event.get("status") == "SKIPPED_SCP" or not event.get("jobName"):
        return {
            **event,
            "status": "COMPLETED",
            "transcriptSkippedReason": "SKIPPED_SCP",
        }

    table_name = event.get("tableName") or os.environ["TABLE_NAME"]
    recipe_id = event["recipeId"]
    job_name = event["jobName"]
    output_key = event.get("outputKey") or transcription_s3_key(recipe_id)

    status_info = get_transcription_job_status(job_name)
    if status_info["status"] in {"COMPLETED", "FAILED"}:
        record_transcript_reference(
            table_name,
            recipe_id,
            output_key,
            status_info.get("languageCode") or event.get("language") or "hi-IN",
            status_info["status"],
            job_name=job_name,
        )
    return {
        **event,
        "status": status_info["status"],
        "failureReason": status_info.get("failureReason"),
    }


def frames_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Extract 5-second frames from S3 video, run batched vision analysis, and record FRAME# items."""
    bucket = event.get("bucket") or os.environ["UPLOADS_BUCKET"]
    table_name = event.get("tableName") or os.environ["TABLE_NAME"]
    recipe_id = event["recipeId"]
    object_key = event["objectKey"]

    frame_records = extract_frames_from_s3(bucket, object_key, recipe_id)
    analysis = analyze_and_cache_s3_frames(bucket, recipe_id, frame_records)
    record_frame_references(table_name, recipe_id, analysis["frames"])
    return {
        "recipeId": recipe_id,
        "frameCount": len(frame_records),
        "visualAnalysisKey": analysis["s3Key"],
    }
