"""Tests for smart frame extraction, batched vision analysis, S3 caching, and DynamoDB tracking."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

MEDIA_WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(MEDIA_WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(MEDIA_WORKER_ROOT))

from src.frames import (  # noqa: E402
    BedrockVisionProvider,
    FrameInput,
    MockVisionProvider,
    analyze_and_cache_s3_frames,
    analyze_frames_in_batches,
    extract_frames_from_s3,
    extract_frames_local,
    frame_s3_key,
    record_frame_references,
    visual_analysis_s3_key,
)


def _create_sample_mp4(target_path: Path, duration_seconds: int = 10) -> None:
    """Create a synthetic MP4 of ``duration_seconds`` via FFmpeg."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=160x120:rate=1:duration={duration_seconds}",
            "-c:v",
            "mpeg4",
            str(target_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def test_extract_frames_local_every_5_seconds(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "sample.mp4"
    out_dir = tmp_path / "frames"
    _create_sample_mp4(sample_mp4, duration_seconds=10)

    frames = extract_frames_local(sample_mp4, out_dir, interval_seconds=5)
    assert len(frames) == 2
    assert [f.seconds for f in frames] == [0, 5]
    assert [f.timestamp for f in frames] == ["00:00", "00:05"]
    assert [f.path.name for f in frames] == ["000000.jpg", "000005.jpg"]
    assert all(f.path.is_file() and f.path.stat().st_size > 0 for f in frames)


def test_extract_frames_local_rejects_traversal_and_dash(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside_mp4 = tmp_path / "outside.mp4"
    _create_sample_mp4(outside_mp4, duration_seconds=2)

    with pytest.raises(ValueError, match="escapes allowed directory"):
        extract_frames_local(
            outside_mp4,
            allowed_dir / "frames",
            allowed_dir=allowed_dir,
        )

    dash_mp4 = allowed_dir / "-bad.mp4"
    dash_mp4.write_bytes(outside_mp4.read_bytes())
    with pytest.raises(ValueError, match="cannot start with '-'"):
        extract_frames_local(
            dash_mp4,
            allowed_dir / "frames",
            allowed_dir=allowed_dir,
        )


def test_extract_frames_from_s3_uploads_expected_keys(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "source.mp4"
    _create_sample_mp4(sample_mp4, duration_seconds=10)

    mock_s3 = MagicMock()
    mock_s3.download_file.side_effect = (
        lambda _b, _k, filename: Path(filename).write_bytes(sample_mp4.read_bytes())
    )

    records = extract_frames_from_s3(
        "andaaz-se-uploads-123456789012",
        "uploads/U001/R001.mp4",
        "R001",
        s3_client=mock_s3,
    )

    assert [r["s3Key"] for r in records] == [
        frame_s3_key("R001", 0),
        frame_s3_key("R001", 5),
    ]
    assert mock_s3.upload_file.call_count == 2


def test_analyze_frames_in_batches_minimizes_calls() -> None:
    frames = [
        FrameInput(index=i + 1, timestamp=f"00:{i * 5:02d}", image_bytes=b"jpg")
        for i in range(5)
    ]
    spy_provider = MagicMock(wraps=MockVisionProvider())

    results = analyze_frames_in_batches(frames, provider=spy_provider, batch_size=2)
    assert len(results) == 5
    assert spy_provider.analyze_batch.call_count == 3
    assert results[0]["timestamp"] == "00:00"
    assert results[4]["timestamp"] == "00:20"


def test_bedrock_vision_provider_parses_structured_json() -> None:
    mock_bedrock = MagicMock()
    mock_bedrock.converse.return_value = {
        "output": {
            "message": {
                "content": [
                    {
                        "text": json.dumps(
                            [
                                {
                                    "timestamp": "00:30",
                                    "objects": ["carrots", "milk", "cooking pan"],
                                    "action": "stirring carrots",
                                    "visual_state": "carrots softening",
                                }
                            ]
                        )
                    }
                ]
            }
        }
    }

    provider = BedrockVisionProvider(bedrock_client=mock_bedrock)
    output = provider.analyze_batch(
        [FrameInput(index=1, timestamp="00:30", image_bytes=b"fake-jpeg")]
    )
    assert output == [
        {
            "timestamp": "00:30",
            "objects": ["carrots", "milk", "cooking pan"],
            "action": "stirring carrots",
            "visual_state": "carrots softening",
        }
    ]


def test_analyze_and_cache_s3_frames_hit_and_miss() -> None:
    cached_payload = {
        "recipeId": "R001",
        "s3Key": visual_analysis_s3_key("R001"),
        "frames": [
            {
                "index": 1,
                "timestamp": "00:00",
                "objects": ["pan"],
                "action": "heating oil",
                "visual_state": "oil shimmering",
                "s3Key": "frames/R001/000000.jpg",
            }
        ],
    }

    # 1. Cache hit skips vision calls
    hit_s3 = MagicMock()
    hit_body = MagicMock()
    hit_body.read.return_value = json.dumps(cached_payload).encode("utf-8")
    hit_s3.get_object.return_value = {"Body": hit_body}
    spy_provider = MagicMock(wraps=MockVisionProvider())

    result = analyze_and_cache_s3_frames(
        "andaaz-se-uploads-123456789012",
        "R001",
        [{"index": 1, "timestamp": "00:00", "s3Key": "frames/R001/000000.jpg"}],
        provider=spy_provider,
        s3_client=hit_s3,
    )
    assert result == cached_payload
    spy_provider.analyze_batch.assert_not_called()

    # 2. Cache miss runs provider and writes visual-analysis/R001.json
    miss_s3 = MagicMock()
    frame_body = MagicMock()
    frame_body.read.return_value = b"jpeg-bytes"
    miss_s3.get_object.side_effect = [
        ClientError({"Error": {"Code": "NoSuchKey", "Message": "Not found"}}, "GetObject"),
        {"Body": frame_body},
    ]

    fresh = analyze_and_cache_s3_frames(
        "andaaz-se-uploads-123456789012",
        "R001",
        [{"index": 1, "timestamp": "00:00", "s3Key": "frames/R001/000000.jpg"}],
        provider=MockVisionProvider(),
        s3_client=miss_s3,
    )
    assert fresh["s3Key"] == "visual-analysis/R001.json"
    assert len(fresh["frames"]) == 1
    miss_s3.put_object.assert_called_once()
    assert miss_s3.put_object.call_args.kwargs["Key"] == "visual-analysis/R001.json"


def test_record_frame_references_writes_ddb_items() -> None:
    mock_batch = MagicMock()
    mock_table = MagicMock()
    mock_table.batch_writer.return_value.__enter__.return_value = mock_batch
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table

    written = record_frame_references(
        "AndaazSeTable",
        "R001",
        [
            {
                "index": 1,
                "timestamp": "00:00",
                "action": "stirring carrots",
                "visual_state": "carrots softening",
                "s3Key": "frames/R001/000000.jpg",
            }
        ],
        dynamodb_resource=mock_ddb,
    )

    assert len(written) == 1
    assert written[0]["PK"] == "RECIPE#R001"
    assert written[0]["SK"] == "FRAME#F001"
    assert written[0]["s3Key"] == "frames/R001/000000.jpg"
    mock_batch.put_item.assert_called_once_with(Item=written[0])


def test_bedrock_vision_provider_falls_back_on_validation_exception() -> None:
    mock_bedrock = MagicMock()
    mock_bedrock.converse.side_effect = ClientError(
        {"Error": {"Code": "ValidationException", "Message": "Operation not allowed"}},
        "Converse",
    )

    provider = BedrockVisionProvider(bedrock_client=mock_bedrock)
    output = provider.analyze_batch(
        [FrameInput(index=1, timestamp="00:00", image_bytes=b"fake-jpeg")]
    )
    assert len(output) == 1
    assert output[0]["timestamp"] == "00:00"
    assert output[0]["action"] == "cooking preparation (mock)"
