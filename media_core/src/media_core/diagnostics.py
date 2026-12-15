"""Stable, non-sensitive failure codes shared with the API."""

from enum import StrEnum


class MediaErrorCode(StrEnum):
    INVALID_MEDIA = "INVALID_MEDIA"
    OCR_ADAPTER_UNAVAILABLE = "OCR_ADAPTER_UNAVAILABLE"
    ASR_ADAPTER_UNAVAILABLE = "ASR_ADAPTER_UNAVAILABLE"
    ASR_INFERENCE_FAILED = "ASR_INFERENCE_FAILED"
    WORKER_UNAVAILABLE = "WORKER_UNAVAILABLE"
    REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE = "REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE"
    UNSUPPORTED_VFR = "UNSUPPORTED_VFR"
    RESOURCE_BUDGET_EXCEEDED = "RESOURCE_BUDGET_EXCEEDED"
    MEDIA_DECODE_FAILED = "MEDIA_DECODE_FAILED"
    FAIL_SAFE_MASK_PROTECTED = "FAIL_SAFE_MASK_PROTECTED"
    OFFLINE_PROCESSING_FAILED = "OFFLINE_PROCESSING_FAILED"


class MediaError(RuntimeError):
    default_code = MediaErrorCode.INVALID_MEDIA

    def __init__(self, message: str, *, code: MediaErrorCode | None = None):
        super().__init__(message)
        self.code = code or self.default_code


class MediaDependencyUnavailable(MediaError):
    """A required local adapter or binary is unavailable."""

    default_code = MediaErrorCode.REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE
