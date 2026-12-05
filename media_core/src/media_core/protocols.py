from typing import Literal, Protocol

from .models import AudioSegment, Detection, Frame, ProcessingRequest, ProcessingResult


class MediaProcessor(Protocol):
    def process(self, request: ProcessingRequest) -> ProcessingResult: ...


class ReporterMatcher(Protocol):
    def match(
        self, frame: Frame, detection: Detection
    ) -> Literal["REPORTER", "OTHER", "UNCERTAIN"]: ...


class Detector(Protocol):
    def detect(self, frame: Frame) -> tuple[Detection, ...]: ...


class AudioAnalyzer(Protocol):
    def analyze(self, segment: AudioSegment) -> AudioSegment: ...


class DemoMediaProcessor:
    """Fail-closed placeholder; it never passes the source through as a result."""

    def process(self, request: ProcessingRequest) -> ProcessingResult:
        return ProcessingResult(
            job_id=request.job_id,
            status="SAFE_BLOCKED",
            reason="DEMO_NO_ANONYMIZATION_MODEL: no publishable output was produced",
        )


class UncertainReporterMatcher:
    """Reference photos/audio are not an implemented biometric system."""

    def match(self, frame: Frame, detection: Detection) -> Literal["UNCERTAIN"]:
        return "UNCERTAIN"
