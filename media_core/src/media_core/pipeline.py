"""Bounded offline draft pipeline. Caller owns encrypted persistence and approval."""

import json
import math
import os
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

from .audio import ASRAdapter, pii_intervals, silence_pcm
from .detectors import HaarFaceDetector
from .fixtures import FixtureASRAdapter, FixtureFaceDetector, FixtureOCRAdapter, matching_fixture
from .models import (
    AdapterInfo,
    BoundingBox,
    Frame,
    MediaMetadata,
    ProcessingRequest,
    ProcessingResult,
    ReviewEvent,
    ReviewReport,
)
from .probe import (
    MediaDependencyUnavailable,
    MediaError,
    local_file,
    probe,
    run_binary,
    validate_file,
)
from .protocols import Detector
from .tracking import IoUTracker, expanded_box

MAX_FRAMES = 240
MAX_RAW_BYTES = 128 * 1024 * 1024
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_EVENTS = 5000
WARNING = (
    "Academic draft; manual review required. Fixture detection/OCR/ASR are explicitly manual "
    "synthetic placeholders when listed. Haar/IoU/regex/pitch shift are baselines, not quality or "
    "re-identification guarantees. No biometric reporter exemption. No approval/export."
)


def is_tmpfs(directory: Path) -> bool:
    if sys.platform != "linux":
        return False
    best: tuple[int, str] = (-1, "")
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            fields, filesystem = line.split(" - ", 1)
            mount = Path(fields.split()[4].replace("\\040", " "))
            if directory == mount or mount in directory.parents:
                candidate = (len(mount.parts), filesystem.split()[0])
                if candidate[0] > best[0]:
                    best = candidate
    except (OSError, ValueError, IndexError):
        return False
    return best[1] in ("tmpfs", "ramfs")


def _ffmpeg(options: list[str], *, timeout: float = 60) -> None:
    run_binary(
        [
            os.environ.get("RW_FFMPEG", "ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-y",
            "-threads",
            "1",
            *options,
        ],
        timeout=timeout,
    )


def _input(path: Path) -> list[str]:
    return ["-protocol_whitelist", "file", "-i", str(path)]


def _video_rate(path: Path) -> Fraction:
    raw = run_binary(
        [
            os.environ.get("RW_FFPROBE", "ffprobe"),
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate,r_frame_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        stream = json.loads(raw)["streams"][0]
        rate = Fraction(stream["avg_frame_rate"])
        if not 0 < rate <= 60:
            raise ValueError
        if abs(float(Fraction(stream["r_frame_rate"])) - float(rate)) > 0.01:
            raise MediaError("Variable frame-rate timing needs an explicit adapter")
        return rate
    except (ValueError, KeyError, TypeError, ZeroDivisionError, IndexError):
        raise MediaError("Unsupported video timing metadata") from None


def _normalized_name(path: Path, has_video: bool) -> str:
    if not has_video:
        return "source.mp3"
    with path.open("rb") as stream:
        header = stream.read(12)
    return "source.mov" if header[4:8] != b"ftyp" or header[8:12] == b"qt  " else "source.mp4"


class OfflineMediaProcessor:
    def __init__(
        self,
        *,
        fixture_dir: Path | None = None,
        face_detector: Detector | None = None,
        ocr_adapter: Detector | None = None,
        asr_adapter: ASRAdapter | None = None,
        allow_synthetic_disk: bool = False,
    ) -> None:
        self.fixture_dir = fixture_dir or Path(
            os.environ.get(
                "RW_OFFLINE_FIXTURE_DIR", str(Path(__file__).resolve().parents[3] / "demo_data")
            )
        )
        self.face_detector = face_detector
        self.ocr_adapter = ocr_adapter
        self.asr_adapter = asr_adapter
        # Explicit diagnostic escape only for SHA-verified entirely synthetic fixtures.
        self.allow_synthetic_disk = allow_synthetic_disk

    def process(self, request: ProcessingRequest) -> ProcessingResult:
        output: Path | None = None
        try:
            if not any(
                (
                    request.face_enabled,
                    request.text_enabled,
                    request.voice_enabled,
                    request.audio_pii_enabled,
                )
            ):
                return self._blocked(request, "NO_SELECTED_ANONYMIZATION_POLICY")
            source = local_file(request.source)
            summary = probe(source)
            metadata = validate_file(source, _normalized_name(source, bool(summary.video_codec)))
            fixture = matching_fixture(source, self.fixture_dir)
            face = FixtureFaceDetector(fixture) if fixture else self.face_detector
            ocr = FixtureOCRAdapter(fixture) if fixture else self.ocr_adapter
            asr = FixtureASRAdapter(fixture) if fixture else self.asr_adapter
            if request.text_enabled and metadata.video_codec and ocr is None:
                return self._blocked(request, "OCR_ADAPTER_UNAVAILABLE: no draft can be produced")
            if (
                (request.voice_enabled or request.audio_pii_enabled)
                and metadata.audio_codec
                and asr is None
            ):
                return self._blocked(request, "ASR_ADAPTER_UNAVAILABLE: no draft can be produced")
            if not metadata.video_codec and not (
                request.voice_enabled or request.audio_pii_enabled
            ):
                return self._blocked(request, "NO_EFFECTIVE_AUDIO_POLICY")
            if request.output_dir is None:
                return self._blocked(request, "CONTROLLED_TMPFS_OUTPUT_REQUIRED")
            if fixture is None and not is_tmpfs(source.parent):
                return self._blocked(request, "CONTROLLED_TMPFS_SOURCE_REQUIRED")
            directory = request.output_dir.resolve(strict=True)
            if not directory.is_dir() or not (
                is_tmpfs(directory) or fixture and self.allow_synthetic_disk
            ):
                return self._blocked(request, "CONTROLLED_TMPFS_OUTPUT_REQUIRED")
            output = (
                directory / f"draft-{request.job_id}{'.mp4' if metadata.video_codec else '.mp3'}"
            )
            if output.exists():
                return self._blocked(request, "DRAFT_DESTINATION_ALREADY_EXISTS")
            events: list[ReviewEvent] = []
            adapters: list[AdapterInfo] = []
            with tempfile.TemporaryDirectory(prefix="rw-processing-", dir=directory) as temporary:
                work = Path(temporary)
                video: Path | None = None
                if metadata.video_codec:
                    face = face or HaarFaceDetector()
                    video = self._video(
                        request,
                        source,
                        work,
                        metadata,
                        fixture is not None,
                        face,
                        ocr,
                        events,
                        adapters,
                    )
                audio: Path | None = None
                if metadata.audio_codec:
                    audio = self._audio(
                        request,
                        source,
                        work,
                        metadata.duration_ms,
                        asr,
                        fixture is not None,
                        events,
                        adapters,
                    )
                options = _input(video) if video else []
                if audio:
                    options += _input(audio)
                if video:
                    options += ["-map", "0:v:0", "-c:v", "copy"]
                    if audio:
                        options += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "128k"]
                    options += ["-movflags", "+faststart"]
                elif audio:
                    options += ["-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "128k"]
                else:
                    raise MediaError("No processed streams")
                options += [
                    "-map_metadata",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-t",
                    str(metadata.duration_ms / 1000),
                    str(output),
                ]
                _ffmpeg(options)
                result_metadata = validate_file(output, output.name)
                if abs(result_metadata.duration_ms - metadata.duration_ms) > 150:
                    raise MediaError("Output duration mismatch")
                if video and (result_metadata.width, result_metadata.height) != (
                    metadata.width,
                    metadata.height,
                ):
                    raise MediaError("Output dimensions mismatch")
                if len(events) > MAX_EVENTS:
                    raise MediaError("Review event budget exceeded")
                review = ReviewReport(
                    duration_ms=result_metadata.duration_ms,
                    width=metadata.width,
                    height=metadata.height,
                    media_type="video/mp4" if video else "audio/mpeg",
                    events=tuple(events),
                    adapters=tuple(adapters),
                    warning=WARNING,
                )
            return ProcessingResult(
                job_id=request.job_id,
                status="IN_REVIEW",
                output_path=output,
                review=review,
                reason="Draft requires manual review; export is unavailable",
            )
        except MediaDependencyUnavailable:
            status, reason = "SAFE_BLOCKED", "REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE"
        except MediaError:
            status, reason = "SAFE_BLOCKED", "MEDIA_VALIDATION_OR_PROCESSING_BUDGET_BLOCKED"
        except Exception:  # noqa: BLE001 - security boundary must fail closed for third-party adapters
            # Never include subprocess stderr, OCR, transcript or paths in errors.
            status, reason = "FAILED", "OFFLINE_PROCESSING_FAILED"
        if output is not None:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                reason = "OFFLINE_PROCESSING_FAILED_TMPFS_CLEANUP_REQUIRED"
        return ProcessingResult(job_id=request.job_id, status=status, reason=reason)

    @staticmethod
    def _blocked(request: ProcessingRequest, reason: str) -> ProcessingResult:
        return ProcessingResult(job_id=request.job_id, status="SAFE_BLOCKED", reason=reason)

    @staticmethod
    def _video(
        request: ProcessingRequest,
        source: Path,
        work: Path,
        metadata: MediaMetadata,
        placeholder: bool,
        face: Detector,
        ocr: Detector | None,
        events: list[ReviewEvent],
        adapters: list[AdapterInfo],
    ) -> Path:
        width, height = metadata.width, metadata.height
        if width is None or height is None:
            raise MediaError("Video dimensions are required")
        if request.text_enabled and ocr is None:
            raise MediaDependencyUnavailable("OCR_ADAPTER_UNAVAILABLE")
        rate = _video_rate(source)
        estimated = math.ceil(metadata.duration_ms * float(rate) / 1000)
        frame_bytes = width * height * 3
        frame_limit = min(MAX_FRAMES, MAX_RAW_BYTES // frame_bytes)
        if estimated > MAX_FRAMES or estimated * frame_bytes > MAX_RAW_BYTES:
            raise MediaError("Decoded frame budget exceeded")
        raw, masked, video = work / "decoded.bgr", work / "masked.bgr", work / "video.mp4"
        _ffmpeg(
            [
                *_input(source),
                "-map",
                "0:v:0",
                "-an",
                "-frames:v",
                str(frame_limit + 1),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                str(raw),
            ]
        )
        count, remainder = divmod(raw.stat().st_size, frame_bytes)
        if remainder or not 1 <= count <= frame_limit or raw.stat().st_size > MAX_RAW_BYTES:
            raise MediaError("Invalid decoded frame budget")
        tracker = IoUTracker()
        uncertain = False
        if request.face_enabled:
            adapters.append(
                AdapterInfo(
                    name=getattr(face, "name", "custom-face-detector"),
                    modality="image",
                    is_placeholder=placeholder,
                )
            )
        if request.text_enabled:
            adapters.append(
                AdapterInfo(
                    name=getattr(ocr, "name", "local-ocr-adapter"),
                    modality="image",
                    is_placeholder=placeholder,
                )
            )
        with raw.open("rb") as reader, masked.open("wb") as writer:
            for index in range(count):
                pixels = (
                    np.frombuffer(reader.read(frame_bytes), dtype=np.uint8)
                    .reshape((height, width, 3))
                    .copy()
                )
                start = round(index * 1000 / float(rate))
                end = min(metadata.duration_ms, round((index + 1) * 1000 / float(rate)))
                frame = Frame(
                    index=index,
                    timestamp_ms=start,
                    width=width,
                    height=height,
                    pixel_format="bgr24",
                    data=pixels.tobytes(),
                )
                detections = ()
                if request.face_enabled:
                    detections += face.detect(frame)
                if request.text_enabled:
                    detections += ocr.detect(frame)
                tracked, lost = tracker.update(detections)
                uncertain = (
                    uncertain
                    or lost
                    or request.face_enabled
                    and not placeholder
                    and not any(d.kind == "FACE" for d in tracked)
                )
                if uncertain:
                    pixels[:] = 0
                    events.append(
                        ReviewEvent(
                            id=f"safe-frame-{index:06d}",
                            kind="FACE" if request.face_enabled else "TEXT",
                            start_ms=start,
                            end_ms=end,
                            bbox=BoundingBox(x=0, y=0, width=width, height=height),
                            is_placeholder=False,
                            adapter="conservative-full-frame-on-uncertainty",
                        )
                    )
                else:
                    for detection in tracked:
                        box = expanded_box(detection.bbox, width, height)
                        pixels[box.y : box.y + box.height, box.x : box.x + box.width] = 0
                        events.append(
                            ReviewEvent(
                                id=f"{detection.kind.lower()}-{index:06d}-{detection.track_id}",
                                kind=detection.kind,
                                start_ms=start,
                                end_ms=end,
                                bbox=box,
                                track_id=detection.track_id,
                                confidence=None,
                                is_placeholder=placeholder,
                                adapter=getattr(
                                    ocr if detection.kind == "TEXT" else face,
                                    "name",
                                    "custom-detector",
                                ),
                            )
                        )
                writer.write(pixels.tobytes())
        _ffmpeg(
            [
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "-s",
                f"{width}x{height}",
                "-r",
                str(rate),
                "-i",
                str(masked),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                str(video),
            ]
        )
        return video

    @staticmethod
    def _audio(
        request: ProcessingRequest,
        source: Path,
        work: Path,
        duration_ms: int,
        asr: ASRAdapter | None,
        placeholder: bool,
        events: list[ReviewEvent],
        adapters: list[AdapterInfo],
    ) -> Path:
        if (request.voice_enabled or request.audio_pii_enabled) and asr is None:
            raise MediaDependencyUnavailable("ASR_ADAPTER_UNAVAILABLE")
        if duration_ms * 32 > MAX_AUDIO_BYTES:
            raise MediaError("Decoded audio budget exceeded")
        decoded, shifted, redacted = (
            work / "decoded.wav",
            work / "shifted.wav",
            work / "redacted.wav",
        )
        _ffmpeg(
            [
                *_input(source),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-t",
                str(duration_ms / 1000),
                "-c:a",
                "pcm_s16le",
                str(decoded),
            ]
        )
        observations = (
            asr.transcribe(decoded) if request.voice_enabled or request.audio_pii_enabled else ()
        )
        if request.voice_enabled or request.audio_pii_enabled:
            adapters.append(
                AdapterInfo(
                    name=getattr(asr, "name", "local-asr-adapter"),
                    modality="audio",
                    is_placeholder=placeholder,
                )
            )
        if request.voice_enabled:
            # +3 semitones via sample-rate shift and tempo compensation; not re-ID protection.
            _ffmpeg(
                [
                    *_input(decoded),
                    "-af",
                    "asetrate=19027,aresample=16000,atempo=0.840896,apad",
                    "-t",
                    str(duration_ms / 1000),
                    "-c:a",
                    "pcm_s16le",
                    str(shifted),
                ]
            )
            events.append(
                ReviewEvent(
                    id="voice-000001",
                    kind="VOICE",
                    start_ms=0,
                    end_ms=duration_ms,
                    is_placeholder=False,
                    adapter="prototype-pitch-shift-no-biometric-exemption",
                )
            )
            adapters.append(
                AdapterInfo(name="prototype-pitch-shift", modality="audio", is_placeholder=False)
            )
        else:
            shifted = decoded
        intervals = pii_intervals(observations) if request.audio_pii_enabled else ()
        silence_pcm(shifted, redacted, intervals)
        if request.audio_pii_enabled:
            adapters.append(
                AdapterInfo(
                    name="regex-pii-and-pcm-silence", modality="audio", is_placeholder=False
                )
            )
        for index, interval in enumerate(intervals):
            if interval.end_ms > duration_ms:
                raise MediaError("Speech timestamp outside media")
            events.append(
                ReviewEvent(
                    id=f"audio-pii-{index:06d}",
                    kind="AUDIO_PII",
                    start_ms=max(0, interval.start_ms - 80),
                    end_ms=min(duration_ms, interval.end_ms + 80),
                    is_placeholder=placeholder,
                    adapter="regex-pii-and-pcm-silence",
                )
            )
        return redacted
