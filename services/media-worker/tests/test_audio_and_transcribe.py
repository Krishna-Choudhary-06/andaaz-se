"""Tests for FFmpeg audio extraction, Amazon Transcribe helpers, and DynamoDB tracking."""

from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path
from unittest.mock import MagicMock

from botocore.exceptions import ClientError
import pytest

MEDIA_WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(MEDIA_WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(MEDIA_WORKER_ROOT))

from src.audio import (  # noqa: E402
    audio_s3_key,
    extract_audio_from_s3,
    extract_audio_local,
    get_transcription_job_status,
    load_and_parse_transcript_from_s3,
    parse_transcribe_json,
    record_transcript_reference,
    resolve_language_config,
    start_transcription_job,
    transcription_s3_key,
)


def _create_sample_mp4(target_path: Path) -> None:
    """Create a 1-second synthetic MP4 with video + 44kHz stereo audio via FFmpeg."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x120:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=1",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            str(target_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def test_extract_audio_local_produces_16khz_mono_wav(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "sample.mp4"
    output_wav = tmp_path / "out" / "sample.wav"
    _create_sample_mp4(sample_mp4)

    result = extract_audio_local(sample_mp4, output_wav)
    assert result == output_wav
    assert output_wav.is_file()

    with wave.open(str(output_wav), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getframerate() == 16000
        assert wav_file.getnframes() > 0


def test_extract_audio_local_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        extract_audio_local(tmp_path / "missing.mp4", tmp_path / "out.wav")


def test_extract_audio_local_rejects_traversal_and_dash_injection(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside_mp4 = tmp_path / "outside.mp4"
    _create_sample_mp4(outside_mp4)

    with pytest.raises(ValueError, match="escapes allowed directory"):
        extract_audio_local(
            outside_mp4,
            allowed_dir / "out.wav",
            allowed_dir=allowed_dir,
        )

    inside_mp4 = allowed_dir / "-evil.mp4"
    inside_mp4.write_bytes(outside_mp4.read_bytes())
    with pytest.raises(ValueError, match="cannot start with '-'"):
        extract_audio_local(
            inside_mp4,
            allowed_dir / "out.wav",
            allowed_dir=allowed_dir,
        )


def test_extract_audio_from_s3_uploads_to_audio_prefix(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "source.mp4"
    _create_sample_mp4(sample_mp4)

    mock_s3 = MagicMock()

    def fake_download(bucket: str, key: str, filename: str) -> None:
        assert bucket == "andaaz-se-uploads-123456789012"
        assert key == "uploads/U001/R001.mp4"
        Path(filename).write_bytes(sample_mp4.read_bytes())

    mock_s3.download_file.side_effect = fake_download

    uploaded_key = extract_audio_from_s3(
        "andaaz-se-uploads-123456789012",
        "uploads/U001/R001.mp4",
        "R001",
        s3_client=mock_s3,
    )

    assert uploaded_key == audio_s3_key("R001") == "audio/R001.wav"
    mock_s3.upload_file.assert_called_once()
    upload_args, upload_kwargs = mock_s3.upload_file.call_args
    assert upload_args[1] == "andaaz-se-uploads-123456789012"
    assert upload_args[2] == "audio/R001.wav"
    assert upload_kwargs["ExtraArgs"] == {"ContentType": "audio/wav"}


def test_resolve_language_config_defaults_and_hinglish_toggle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE_CODE", raising=False)
    monkeypatch.delenv("TRANSCRIBE_LANGUAGE_OPTIONS", raising=False)
    assert resolve_language_config() == {"LanguageCode": "hi-IN", "label": "hi-IN"}

    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_CODE", "hinglish")
    assert resolve_language_config() == {
        "IdentifyLanguage": True,
        "LanguageOptions": ["hi-IN", "en-IN"],
        "label": "hi-IN,en-IN",
    }


def test_start_and_check_transcription_job() -> None:
    mock_transcribe = MagicMock()
    mock_transcribe.start_transcription_job.return_value = {
        "TranscriptionJob": {
            "TranscriptionJobName": "andaaz-se-R001",
            "TranscriptionJobStatus": "IN_PROGRESS",
        }
    }

    started = start_transcription_job(
        "andaaz-se-uploads-123456789012",
        "R001",
        transcribe_client=mock_transcribe,
    )
    assert started == {
        "jobName": "andaaz-se-R001",
        "outputKey": "transcriptions/R001.json",
        "language": "hi-IN",
        "status": "IN_PROGRESS",
    }
    mock_transcribe.start_transcription_job.assert_called_once_with(
        TranscriptionJobName="andaaz-se-R001",
        Media={"MediaFileUri": "s3://andaaz-se-uploads-123456789012/audio/R001.wav"},
        MediaFormat="wav",
        OutputBucketName="andaaz-se-uploads-123456789012",
        OutputKey=transcription_s3_key("R001"),
        LanguageCode="hi-IN",
    )

    mock_transcribe.get_transcription_job.return_value = {
        "TranscriptionJob": {
            "TranscriptionJobName": "andaaz-se-R001",
            "TranscriptionJobStatus": "COMPLETED",
            "LanguageCode": "hi-IN",
            "Transcript": {
                "TranscriptFileUri": "s3://andaaz-se-uploads-123456789012/transcriptions/R001.json"
            },
        }
    }
    status = get_transcription_job_status(
        "andaaz-se-R001", transcribe_client=mock_transcribe
    )
    assert status["status"] == "COMPLETED"
    assert status["languageCode"] == "hi-IN"


def test_parse_transcribe_json_segments_and_items_fallback() -> None:
    payload_with_segments = {
        "results": {
            "audio_segments": [
                {
                    "id": 0,
                    "start_time": "0.5",
                    "end_time": "3.2",
                    "transcript": "Thoda sa jeera daaliye.",
                }
            ]
        }
    }
    assert parse_transcribe_json(payload_with_segments) == [
        {
            "start_time": 0.5,
            "end_time": 3.2,
            "text": "Thoda sa jeera daaliye.",
        }
    ]

    payload_items_only = {
        "results": {
            "items": [
                {
                    "type": "pronunciation",
                    "start_time": "1.0",
                    "end_time": "1.4",
                    "alternatives": [{"content": "Namak", "confidence": "0.95"}],
                },
                {
                    "type": "pronunciation",
                    "start_time": "1.5",
                    "end_time": "1.9",
                    "alternatives": [{"content": "daalein", "confidence": "0.91"}],
                },
                {
                    "type": "punctuation",
                    "alternatives": [{"content": "."}],
                },
            ]
        }
    }
    assert parse_transcribe_json(json.dumps(payload_items_only)) == [
        {
            "start_time": 1.0,
            "end_time": 1.9,
            "text": "Namak daalein.",
            "confidence": 0.93,
        }
    ]


def test_load_and_parse_transcript_from_s3() -> None:
    body = MagicMock()
    body.read.return_value = json.dumps(
        {
            "results": {
                "audio_segments": [
                    {
                        "start_time": "0.0",
                        "end_time": "2.0",
                        "transcript": "Tel garam karein.",
                    }
                ]
            }
        }
    ).encode("utf-8")
    mock_s3 = MagicMock()
    mock_s3.get_object.return_value = {"Body": body}

    segments = load_and_parse_transcript_from_s3(
        "andaaz-se-uploads-123456789012",
        "transcriptions/R001.json",
        s3_client=mock_s3,
    )
    assert segments == [{"start_time": 0.0, "end_time": 2.0, "text": "Tel garam karein."}]


def test_record_transcript_reference_writes_ddb_item() -> None:
    mock_table = MagicMock()
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table

    item = record_transcript_reference(
        "AndaazSeTable",
        "R001",
        "transcriptions/R001.json",
        "hi-IN",
        "IN_PROGRESS",
        job_name="andaaz-se-R001",
        dynamodb_resource=mock_ddb,
    )

    mock_ddb.Table.assert_called_once_with("AndaazSeTable")
    mock_table.put_item.assert_called_once_with(Item=item)
    assert item["PK"] == "RECIPE#R001"
    assert item["SK"] == "TRANSCRIPT#V01"
    assert item["s3Key"] == "transcriptions/R001.json"
    assert item["language"] == "hi-IN"
    assert item["status"] == "IN_PROGRESS"


def test_handlers_fallback_on_transcribe_access_denied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src import handlers

    mock_s3 = MagicMock()
    monkeypatch.setattr(handlers, "extract_audio_from_s3", lambda _b, _k, r: f"audio/{r}.wav")
    monkeypatch.setattr(
        handlers,
        "start_transcription_job",
        MagicMock(
            side_effect=ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "SCP deny"}},
                "StartTranscriptionJob",
            )
        ),
    )
    mock_record = MagicMock()
    monkeypatch.setattr(handlers, "record_transcript_reference", mock_record)
    monkeypatch.setattr(handlers.boto3, "client", lambda _svc: mock_s3)

    audio_out = handlers.audio_handler(
        {
            "bucket": "andaaz-se-uploads-123456789012",
            "tableName": "AndaazSeTable",
            "recipeId": "R001",
            "objectKey": "uploads/U001/R001.mp4",
        },
        None,
    )
    assert audio_out["status"] == "SKIPPED_SCP"
    assert audio_out["jobName"] is None
    mock_s3.put_object.assert_called_once()
    assert mock_s3.put_object.call_args.kwargs["Key"] == "transcriptions/R001.json"

    mock_get_status = MagicMock()
    monkeypatch.setattr(handlers, "get_transcription_job_status", mock_get_status)
    poll_out = handlers.check_transcribe_handler(audio_out, None)
    assert poll_out["status"] == "COMPLETED"
    mock_get_status.assert_not_called()
