"""Local CLI entrypoint for `python -m src.frames`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .extractor import DEFAULT_FRAME_INTERVAL_SECONDS, extract_frames_local
from .vision import (
    DEFAULT_BATCH_SIZE,
    analyze_frames_in_batches,
    get_vision_provider,
    load_local_frame_inputs,
)


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract 1 frame every 5 seconds and run batched vision analysis locally."
    )
    parser.add_argument("video_path", help="Path to local input video file")
    parser.add_argument(
        "-o",
        "--output-dir",
        help="Directory for extracted JPEG frames (defaults to a temporary directory)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_FRAME_INTERVAL_SECONDS,
        help="Seconds between extracted frames (default: 5)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help="Frames per vision batch (default: 5)",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Vision provider override ('mock' or 'bedrock'; defaults to VISION_PROVIDER env var)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use the zero-cost mock vision provider (equivalent to --provider mock)",
    )
    parser.add_argument(
        "--ffmpeg",
        default="ffmpeg",
        help="Path or name of the ffmpeg executable",
    )
    args = parser.parse_args()

    frames = extract_frames_local(
        Path(args.video_path),
        Path(args.output_dir) if args.output_dir else None,
        interval_seconds=args.interval,
        ffmpeg_bin=args.ffmpeg,
    )
    provider_name = "mock" if args.dry_run else args.provider
    provider = get_vision_provider(provider_name)
    frame_inputs = load_local_frame_inputs(frames)
    observations = analyze_frames_in_batches(
        frame_inputs,
        provider=provider,
        batch_size=args.batch_size,
    )
    print(
        json.dumps(
            {
                "frameCount": len(frames),
                "outputDir": str(frames[0].path.parent) if frames else "",
                "frames": observations,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
