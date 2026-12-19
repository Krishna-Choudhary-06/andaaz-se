"""AWS Lambda handler entrypoints invoked by the Step Functions pipeline."""

from __future__ import annotations

import json
import logging
import os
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
            "Transcribe StartTranscriptionJob denied for %s (%s); continuing with visual-only fallback.",
            recipe_id,
            code,
        )
        boto3.client("s3").put_object(
            Bucket=bucket,
            Key=output_key,
            Body=json.dumps(
                {
                    "recipeId": recipe_id,
                    "status": "SKIPPED_SCP",
                    "segments": [],
                }
            ).encode("utf-8"),
            ContentType="application/json",
        )
        record_transcript_reference(
            table_name,
            recipe_id,
            output_key,
            os.getenv("TRANSCRIBE_LANGUAGE_CODE", "hi-IN"),
            "SKIPPED_SCP",
        )
        return {
            "recipeId": recipe_id,
            "audioKey": audio_key,
            "jobName": None,
            "outputKey": output_key,
            "language": os.getenv("TRANSCRIBE_LANGUAGE_CODE", "hi-IN"),
            "status": "SKIPPED_SCP",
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
