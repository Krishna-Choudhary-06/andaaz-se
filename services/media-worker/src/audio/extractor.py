"""FFmpeg-based 16kHz mono WAV audio extraction for local and S3 videos."""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import boto3


class AudioExtractionError(RuntimeError):
    """Raised when FFmpeg fails to extract audio from a video."""


def audio_s3_key(recipe_id: str) -> str:
    """Return the canonical S3 object key for a recipe's extracted WAV audio."""
    cleaned = recipe_id.strip()
    if not cleaned:
        raise ValueError("recipe_id must be a non-empty string.")
    return f"audio/{cleaned}.wav"


def extract_audio_local(
    video_path: str | Path,
    output_wav_path: str | Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Extract 16kHz mono WAV audio (-vn -ac 1 -ar 16000) from a local video file."""
    source = Path(video_path)
    if not source.is_file():
        raise FileNotFoundError(f"Video file not found: {source}")

    destination = Path(output_wav_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    command = [
        ffmpeg_bin,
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
        subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise AudioExtractionError(
            f"FFmpeg binary '{ffmpeg_bin}' was not found on PATH."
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
    client = s3_client or boto3.client("s3")
    target_key = audio_s3_key(recipe_id)

    with tempfile.TemporaryDirectory(prefix="andaaz-se-audio-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        local_video = tmp_path / (Path(video_key).name or f"{recipe_id}.mp4")
        local_wav = tmp_path / f"{recipe_id}.wav"

        client.download_file(bucket, video_key, str(local_video))
        extract_audio_local(local_video, local_wav, ffmpeg_bin=ffmpeg_bin)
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
