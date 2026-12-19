"""FFmpeg-based video frame extraction (1 frame every 5s) for local and S3 videos."""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3

from ..common import (
    resolve_ffmpeg_bin,
    resolve_within_allowed_dir,
    validate_recipe_id,
    validate_s3_key,
)

DEFAULT_FRAME_INTERVAL_SECONDS = 5


class FrameExtractionError(RuntimeError):
    """Raised when FFmpeg fails to extract frames from a video."""


@dataclass(frozen=True)
class ExtractedFrame:
    """Metadata and local path for one extracted video frame."""

    index: int
    seconds: int
    timestamp: str
    path: Path


def format_timestamp(total_seconds: int) -> str:
    """Format non-negative seconds as MM:SS."""
    if total_seconds < 0:
        raise ValueError("total_seconds must be non-negative.")
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"


def frame_s3_key(recipe_id: str, seconds: int) -> str:
    """Return the canonical S3 key frames/{recipe_id}/{seconds:06d}.jpg."""
    if seconds < 0:
        raise ValueError("seconds must be non-negative.")
    return f"frames/{validate_recipe_id(recipe_id)}/{seconds:06d}.jpg"


def extract_frames_local(
    video_path: str | Path,
    output_dir: str | Path | None = None,
    *,
    interval_seconds: int = DEFAULT_FRAME_INTERVAL_SECONDS,
    ffmpeg_bin: str | None = None,
    allowed_dir: str | Path | None = None,
) -> list[ExtractedFrame]:
    """Extract 1 JPEG frame every ``interval_seconds`` using FFmpeg ``fps=1/{interval}``."""
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be a positive integer.")

    source = resolve_within_allowed_dir(
        video_path, allowed_dir, "video_path", must_exist=True
    )
    if not source.is_file():
        raise FileNotFoundError(f"Video file not found: {source}")

    target_dir_raw = (
        Path(output_dir)
        if output_dir is not None
        else Path(tempfile.mkdtemp(prefix="andaaz-se-frames-"))
    )
    target_dir = resolve_within_allowed_dir(target_dir_raw, allowed_dir, "output_dir")
    safe_ffmpeg = resolve_ffmpeg_bin(ffmpeg_bin)
    target_dir.mkdir(parents=True, exist_ok=True)

    temp_pattern = target_dir / "raw_%06d.jpg"
    command = [
        safe_ffmpeg,
        "-y",
        "-i",
        str(source),
        "-vf",
        f"fps=1/{interval_seconds}",
        "-start_number",
        "0",
        "-q:v",
        "2",
        str(temp_pattern),
    ]

    try:
        subprocess.run(command, shell=False, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise FrameExtractionError(
            f"FFmpeg binary '{safe_ffmpeg}' was not found on PATH."
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        raise FrameExtractionError(
            f"FFmpeg failed with exit code {exc.returncode}: {stderr}"
        ) from exc

    raw_files = sorted(target_dir.glob("raw_*.jpg"))
    frames: list[ExtractedFrame] = []
    for idx, raw_file in enumerate(raw_files):
        seconds = idx * interval_seconds
        final_path = (target_dir / f"{seconds:06d}.jpg").resolve()
        if allowed_dir is not None:
            base_dir = Path(allowed_dir).resolve()
            if not final_path.is_relative_to(base_dir):
                raise ValueError(f"Frame path escapes allowed directory: {base_dir}")
        raw_file.replace(final_path)
        frames.append(
            ExtractedFrame(
                index=idx + 1,
                seconds=seconds,
                timestamp=format_timestamp(seconds),
                path=final_path,
            )
        )

    return frames


def extract_frames_from_s3(
    bucket: str,
    video_key: str,
    recipe_id: str,
    *,
    interval_seconds: int = DEFAULT_FRAME_INTERVAL_SECONDS,
    s3_client: Any | None = None,
    ffmpeg_bin: str | None = None,
) -> list[dict[str, Any]]:
    """Download a video from S3, extract frames, and upload to frames/{recipe_id}/{seconds:06d}.jpg."""
    validate_s3_key(video_key, "video_key")
    safe_recipe_id = validate_recipe_id(recipe_id)
    client = s3_client or boto3.client("s3")

    uploaded: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="andaaz-se-frames-") as tmp_dir:
        tmp_path = Path(tmp_dir).resolve()
        safe_name = Path(video_key).name or f"{safe_recipe_id}.mp4"
        if safe_name.startswith("-"):
            safe_name = f"video_{safe_name}"

        local_video = (tmp_path / safe_name).resolve()
        frames_dir = (tmp_path / "out").resolve()
        if not local_video.is_relative_to(tmp_path) or not frames_dir.is_relative_to(tmp_path):
            raise ValueError("Resolved temporary frame path escaped working directory.")

        client.download_file(bucket, video_key, str(local_video))
        frames = extract_frames_local(
            local_video,
            frames_dir,
            interval_seconds=interval_seconds,
            ffmpeg_bin=ffmpeg_bin,
            allowed_dir=tmp_path,
        )

        for frame in frames:
            s3_key = frame_s3_key(safe_recipe_id, frame.seconds)
            client.upload_file(
                str(frame.path),
                bucket,
                s3_key,
                ExtraArgs={"ContentType": "image/jpeg"},
            )
            uploaded.append(
                {
                    "index": frame.index,
                    "seconds": frame.seconds,
                    "timestamp": frame.timestamp,
                    "s3Key": s3_key,
                }
            )

    return uploaded
