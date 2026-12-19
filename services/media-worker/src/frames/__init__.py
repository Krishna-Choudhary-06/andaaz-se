"""Smart video frame extraction and batched vision analysis for Andaaz Se."""

from .extractor import (
    DEFAULT_FRAME_INTERVAL_SECONDS,
    ExtractedFrame,
    FrameExtractionError,
    extract_frames_from_s3,
    extract_frames_local,
    format_timestamp,
    frame_s3_key,
)
from .vision import (
    BedrockVisionProvider,
    FrameInput,
    MockVisionProvider,
    VisionProvider,
    analyze_and_cache_s3_frames,
    analyze_frames_in_batches,
    get_vision_provider,
    load_local_frame_inputs,
    record_frame_references,
    visual_analysis_s3_key,
)

__all__ = [
    "BedrockVisionProvider",
    "DEFAULT_FRAME_INTERVAL_SECONDS",
    "ExtractedFrame",
    "FrameExtractionError",
    "FrameInput",
    "MockVisionProvider",
    "VisionProvider",
    "analyze_and_cache_s3_frames",
    "analyze_frames_in_batches",
    "extract_frames_from_s3",
    "extract_frames_local",
    "format_timestamp",
    "frame_s3_key",
    "get_vision_provider",
    "load_local_frame_inputs",
    "record_frame_references",
    "visual_analysis_s3_key",
]
