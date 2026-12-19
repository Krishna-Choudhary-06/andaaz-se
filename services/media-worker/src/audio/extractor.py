"""FFmpeg-based 16kHz mono WAV audio extraction for local and S3 videos."""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import boto3

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class AudioExtractionError(RuntimeError):
    """Raised when FFmpeg fails to extract audio from a video."""


def _validate_recipe_id(recipe_id: str) -> str:
    cleaned = recipe_id.strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or cleaned.startswith("-"):
        raise ValueError(
            "recipe_id must be 1-64 alphanumeric, underscore, or hyphen characters and cannot start with '-'."
        )
    return cleaned


def _validate_cli_arg_path(path: Path, label: str) -> None:
    path_str = str(path)
    if "\x00" in path_str:
        raise ValueError(f"{label} contains an invalid null byte.")
    if path.name.startswith("-") or path_str.startswith("-"):
        raise ValueError(f"{label} cannot start with '-' (argument injection guard).")


def _validate_ffmpeg_bin(ffmpeg_bin: str) -> str:
    cleaned = ffmpeg_bin.strip()
    if not cleaned or cleaned.startswith("-") or "\x00" in cleaned:
        raise ValueError("Invalid ffmpeg executable name or path.")
    if any(ch in cleaned for ch in (";", "&", "|", "`", "$", ">", "<", "\n", "\r")):
        raise ValueError("Invalid characters in ffmpeg executable path.")
    return cleaned


def audio_s3_key(recipe_id: str) -> str:
    """Return the canonical S3 object key for a recipe's extracted WAV audio."""
    return f"audio/{_validate_recipe_id(recipe_id)}.wav"


def extract_audio_local(
    video_path: str | Path,
    output_wav_path: str | Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    allowed_dir: str | Path | None = None,
) -> Path:
    """Extract 16kHz mono WAV audio (-vn -ac 1 -ar 16000) from a local video file."""
    source = Path(video_path).resolve(strict=True)
    if not source.is_file():
        raise FileNotFoundError(f"Video file not found: {source}")

    destination = Path(output_wav_path).resolve()

    if allowed_dir is not None:
        base_dir = Path(allowed_dir).resolve()
        if not source.is_relative_to(base_dir):
            raise ValueError(f"Input video path escapes allowed directory: {base_dir}")
        if not destination.is_relative_to(base_dir):
            raise ValueError(f"Output WAV path escapes allowed directory: {base_dir}")

    _validate_cli_arg_path(source, "video_path")
    _validate_cli_arg_path(destination, "output_wav_path")
    safe_ffmpeg = _validate_ffmpeg_bin(ffmpeg_bin)

    destination.parent.mkdir(parents=True, exist_ok=True)

    command = [
        safe_ffmpeg,
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "wav",
        str(destination),
    ]

    try:
        subprocess.run(command, shell=False, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise AudioExtractionError(
            f"FFmpeg binary '{safe_ffmpeg}' was not found on PATH."
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        raise AudioExtractionError(
            f"FFmpeg failed with exit code {exc.returncode}: {stderr}"
        ) from exc

    return destination


def extract_audio_from_s3(
    bucket: str,
    video_key: str,
    recipe_id: str,
    *,
    s3_client: Any | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> str:
    """Download a video from S3, extract 16kHz mono WAV audio, and upload it to audio/{recipe_id}.wav."""
    if not video_key or ".." in video_key.split("/") or video_key.startswith("/"):
        raise ValueError("Invalid S3 video_key.")

    safe_recipe_id = _validate_recipe_id(recipe_id)
    client = s3_client or boto3.client("s3")
    target_key = audio_s3_key(safe_recipe_id)

    with tempfile.TemporaryDirectory(prefix="andaaz-se-audio-") as tmp_dir:
        tmp_path = Path(tmp_dir).resolve()
        safe_name = Path(video_key).name or f"{safe_recipe_id}.mp4"
        if safe_name.startswith("-"):
            safe_name = f"video_{safe_name}"

        local_video = (tmp_path / safe_name).resolve()
        local_wav = (tmp_path / f"{safe_recipe_id}.wav").resolve()
        if not local_video.is_relative_to(tmp_path) or not local_wav.is_relative_to(tmp_path):
            raise ValueError("Resolved temporary media path escaped working directory.")

        client.download_file(bucket, video_key, str(local_video))
        extract_audio_local(
            local_video,
            local_wav,
            ffmpeg_bin=ffmpeg_bin,
            allowed_dir=tmp_path,
        )
        client.upload_file(
            str(local_wav),
            bucket,
            target_key,
            ExtraArgs={"ContentType": "audio/wav"},
        )

    return target_key


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract 16kHz mono WAV audio from a local video file."
    )
    parser.add_argument("video_path", help="Path to the input video file (e.g. sample.mp4)")
    parser.add_argument(
        "-o",
        "--output",
        help="Output WAV path (defaults to <video_stem>.wav next to the input)",
    )
    parser.add_argument(
        "--ffmpeg",
        default="ffmpeg",
        help="Path or name of the ffmpeg executable",
    )
    args = parser.parse_args()

    input_path = Path(args.video_path)
    output_path = Path(args.output) if args.output else input_path.with_suffix(".wav")
    extracted = extract_audio_local(input_path, output_path, ffmpeg_bin=args.ffmpeg)
    print(f"Extracted 16kHz mono WAV to: {extracted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
