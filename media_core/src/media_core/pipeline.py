"""Bounded offline draft pipeline. Caller owns encrypted persistence and approval."""

import os
import sys
import tempfile
from pathlib import Path

import numpy as np

from .audio import ASRAdapter, pii_intervals, restore_reporter_pcm, silence_pcm, speaker_intervals
from .corrections import apply_frame_corrections, box_at, fits, validate_corrections
from .detectors import HaarFaceDetector
from .diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from .fixtures import (
    FixtureASRAdapter,
    FixtureFaceDetector,
    FixtureOCRAdapter,
    FixtureReporterMatcher,
    matching_fixture,
)
from .models import (
    FAIL_SAFE_ADAPTER,
    FAIL_SAFE_ID_PREFIX,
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
    local_file,
    probe,
    run_binary,
    run_decode,
    validate_file,
)
from .protocols import Detector, ReporterMatcher, UncertainReporterMatcher
from .stages import Stage, run_stage, stage
from .tracking import IoUTracker, RecoveringFaceTracker, RecoveringTextTracker, expanded_box
from .video import STATIC_BACKGROUND_SUFFIX, render_video, static_background

MAX_RAW_BYTES = 128 * 1024 * 1024
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_EVENTS = 5000
MAX_OVERFLOW_PROTECTED_INTERVALS = 128
WARNING = (
    "Academic draft; manual review required. Fixture detection/OCR/ASR are explicitly manual "
    "synthetic placeholders when listed. Face tracking, regex and pitch shift are baselines, not quality or "
    "re-identification guarantees. No biometric reporter exemption. Manual SHA-fixture reporter "
    "exceptions are placeholders only. No approval/export is granted by this processor; "
    "the backend enforces separate version approval."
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


def _ffmpeg(options: list[str], *, timeout: float = 60, decoding: bool = False) -> None:
    command = run_decode if decoding else run_binary
    command(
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
            validate_corrections(request.mask_corrections, metadata)
            for decision in request.manual_verifications:
                if (
                    not metadata.video_codec
                    or decision.end_ms > metadata.duration_ms
                    or any(
                        not fits(mask, metadata.width or 0, metadata.height or 0)
                        for mask in decision.timed_boxes
                    )
                    or any(
                        box.x + box.width > (metadata.width or 0)
                        or box.y + box.height > (metadata.height or 0)
                        for box in (*decision.boxes, *(mask.bbox for mask in decision.timed_boxes))
                    )
                ):
                    raise MediaError("Manual verification is outside the material")
            reporter_authorized = bool(
                fixture
                and fixture.reporter_profile_id
                and request.reporter_profile_id == fixture.reporter_profile_id
            )
            reporter_matcher = (
                FixtureReporterMatcher(fixture, request.reporter_profile_id)
                if reporter_authorized
                else UncertainReporterMatcher()
            )
            face = FixtureFaceDetector(fixture) if fixture else self.face_detector
            ocr = FixtureOCRAdapter(fixture) if fixture else self.ocr_adapter
            asr = FixtureASRAdapter(fixture) if fixture else self.asr_adapter
            if request.text_enabled and metadata.video_codec and ocr is None:
                return self._blocked(request, MediaErrorCode.OCR_ADAPTER_UNAVAILABLE)
            if (
                (request.voice_enabled or request.audio_pii_enabled)
                and metadata.audio_codec
                and asr is None
            ):
                return self._blocked(request, MediaErrorCode.ASR_ADAPTER_UNAVAILABLE)
            if not metadata.video_codec and not (
                request.voice_enabled or request.audio_pii_enabled
            ):
                return self._blocked(request, "NO_EFFECTIVE_AUDIO_POLICY")
            if (
                metadata.video_codec
                and not metadata.audio_codec
                and not (request.face_enabled or request.text_enabled or request.mask_corrections)
            ):
                return self._blocked(request, "NO_EFFECTIVE_VIDEO_POLICY")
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
                directory
                / f"draft-{request.job_id}{f'-v{request.version}' if request.version > 1 else ''}{'.mp4' if metadata.video_codec else '.mp3'}"
            )
            if output.exists():
                return self._blocked(request, "DRAFT_DESTINATION_ALREADY_EXISTS")
            with stage(Stage.PREPARE, "ffprobe-and-local-adapters"):
                if (
                    request.face_enabled
                    and metadata.video_codec
                    and hasattr(face, "check_available")
                ):
                    face.check_available()
                if (
                    request.text_enabled
                    and metadata.video_codec
                    and hasattr(ocr, "check_available")
                ):
                    ocr.check_available()
                if (
                    metadata.audio_codec
                    and (request.voice_enabled or request.audio_pii_enabled)
                    and hasattr(asr, "prepare")
                ):
                    asr.prepare()
            events: list[ReviewEvent] = []
            adapters: list[AdapterInfo] = []
            with tempfile.TemporaryDirectory(prefix="rw-processing-", dir=directory) as temporary:
                work = Path(temporary)
                video: Path | None = None
                report_limited = False
                audio: Path | None = None
                if metadata.audio_codec:
                    audio_events: list[ReviewEvent] = []
                    audio = self._audio(
                        request,
                        source,
                        work,
                        metadata.duration_ms,
                        asr,
                        fixture is not None,
                        audio_events,
                        adapters,
                        reporter_authorized,
                    )
                    if len(audio_events) > MAX_EVENTS:
                        raise MediaError(
                            "Audio event budget exceeded",
                            code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                        )
                if metadata.video_codec:
                    face = face or HaarFaceDetector()
                    names = ["pyav"]
                    if request.face_enabled:
                        names.append(getattr(face, "name", "face"))
                    if request.text_enabled:
                        names.append(getattr(ocr, "name", "ocr"))
                    with stage(Stage.VIDEO, "+".join(names)):
                        video, report_limited = self._video(
                            request,
                            source,
                            work,
                            metadata,
                            fixture is not None,
                            face,
                            ocr,
                            events,
                            adapters,
                            reporter_matcher,
                            reporter_authorized,
                        )
                if audio:
                    events.extend(audio_events)
                options = ["-copyts", *_input(video)] if video else []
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
                options += ["-map_metadata", "-1", "-map_chapters", "-1"]
                if not video:
                    options += ["-t", str(metadata.duration_ms / 1000)]
                options.append(str(output))
                with stage(Stage.ENCODE, "ffmpeg"):
                    _ffmpeg(options)
                    result_metadata = validate_file(output, output.name)
                if abs(result_metadata.duration_ms - metadata.duration_ms) > 150:
                    raise MediaError("Output duration mismatch")
                if video and (result_metadata.width, result_metadata.height) != (
                    metadata.width,
                    metadata.height,
                ):
                    raise MediaError("Output dimensions mismatch")
                review = ReviewReport(
                    duration_ms=result_metadata.duration_ms,
                    width=metadata.width,
                    height=metadata.height,
                    media_type="video/mp4" if video else "audio/mpeg",
                    events=tuple(events),
                    adapters=tuple(adapters),
                    warning=WARNING
                    + (
                        " Lista zdarzeń obrazu jest ograniczona. Maski działają przez cały plik. "
                        "Przed akceptacją zweryfikuj cały wynik."
                        if report_limited
                        else ""
                    ),
                )
            return ProcessingResult(
                job_id=request.job_id,
                status="IN_REVIEW",
                output_path=output,
                review=review,
                reason="Draft requires manual review; export needs separate backend version approval",
            )
        except MediaError as error:
            status, code = "SAFE_BLOCKED", error.code
        except Exception:  # noqa: BLE001 - security boundary must fail closed for third-party adapters
            # Never include subprocess stderr, OCR, transcript or paths in errors.
            status, code = "FAILED", MediaErrorCode.OFFLINE_PROCESSING_FAILED
        reason = code.value
        if output is not None:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                reason = "OFFLINE_PROCESSING_FAILED_TMPFS_CLEANUP_REQUIRED"
                code = MediaErrorCode.OFFLINE_PROCESSING_FAILED
        return ProcessingResult(
            job_id=request.job_id, status=status, reason=reason, error_code=code
        )

    @staticmethod
    def _blocked(request: ProcessingRequest, reason: str | MediaErrorCode) -> ProcessingResult:
        return ProcessingResult(
            job_id=request.job_id,
            status="SAFE_BLOCKED",
            reason=reason,
            error_code=(
                reason if isinstance(reason, MediaErrorCode) else MediaErrorCode.INVALID_MEDIA
            ),
        )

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
        reporter_matcher: ReporterMatcher,
        reporter_authorized: bool,
    ) -> tuple[Path, bool]:
        width, height = metadata.width, metadata.height
        if width is None or height is None:
            raise MediaError("Video dimensions are required")
        if request.text_enabled and ocr is None:
            raise MediaDependencyUnavailable(
                "OCR adapter is unavailable", code=MediaErrorCode.OCR_ADAPTER_UNAVAILABLE
            )
        tracker = IoUTracker()
        observed_ids: set[str] = set()
        observed_tracks: set[str] = set()
        legacy_uncertain = False
        face_tracker = (
            RecoveringFaceTracker()
            if request.face_enabled
            and not placeholder
            and getattr(face, "supports_track_recovery", False)
            else None
        )
        text_tracker = (
            RecoveringTextTracker()
            if request.text_enabled
            and not placeholder
            and getattr(ocr, "supports_track_recovery", False)
            else None
        )
        if request.face_enabled:
            adapters.append(
                AdapterInfo(
                    name=getattr(face, "name", "custom-face-detector"),
                    modality="image",
                    is_placeholder=placeholder,
                )
            )
            if reporter_authorized:
                adapters.append(
                    AdapterInfo(
                        name="fixture-manual-reporter-face-match",
                        modality="image",
                        is_placeholder=True,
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
        if request.mask_corrections:
            adapters.append(
                AdapterInfo(
                    name="editor-manual-mask-correction", modality="image", is_placeholder=False
                )
            )
        report_limited = False
        overflow_protected: list[ReviewEvent] = []
        masked_reference: np.ndarray | None = None
        checkpoints: list[tuple[int, np.ndarray]] = []
        used_background = False

        def redact(index: int, start: int, end: int, pixels: np.ndarray) -> None:
            nonlocal legacy_uncertain, report_limited, masked_reference, used_background
            frame = Frame(
                index=index,
                timestamp_ms=start,
                width=width,
                height=height,
                pixel_format="bgr24",
                data=pixels.tobytes(),
            )
            edge_probe = getattr(face, "detect_with_edge_evidence", None)
            edge_candidates = None
            if face_tracker is not None and edge_probe is not None and not reporter_authorized:
                faces, edge_candidates = edge_probe(
                    frame, face_tracker.boundary_search(width, height)
                )
            else:
                faces = (
                    tuple(
                        d
                        for d in face.detect(frame)
                        if not reporter_authorized or reporter_matcher.match(frame, d) != "REPORTER"
                    )
                    if request.face_enabled
                    else ()
                )
            text = ocr.detect(frame) if request.text_enabled else ()
            tracked, lost = tracker.update(
                (faces if face_tracker is None else ()) + (text if text_tracker is None else ())
            )
            legacy_uncertain |= lost or (
                face_tracker is None and request.face_enabled and not placeholder and not faces
            )
            uncertain = legacy_uncertain
            text_uncertain = legacy_uncertain
            for recoverable, detections in ((face_tracker, faces), (text_tracker, text)):
                if recoverable is not None:
                    associated, missing = recoverable.update(
                        detections,
                        start,
                        pixels,
                        edge_candidates=edge_candidates if recoverable is face_tracker else None,
                    )
                    tracked += associated
                    uncertain |= missing
                    if recoverable is text_tracker:
                        text_uncertain |= missing

            guards = face_tracker.exit_guards() if face_tracker is not None else ()
            decision = (
                next(
                    (
                        item
                        for item in request.manual_verifications
                        if item.start_ms <= start and end <= item.end_ms
                    ),
                    None,
                )
                if uncertain
                else None
            )
            # Show only pixels copied from the preceding automatically masked
            # frame. Neither newly appearing texture nor motion can pass this fallback.
            background = (
                static_background(pixels, masked_reference)
                if uncertain
                and not text_uncertain
                and decision is None
                and guards
                and masked_reference is not None
                else None
            )
            if (
                background is None and uncertain and not text_uncertain
                and decision is None and guards
            ):
                for _, reference in reversed(checkpoints):
                    background = static_background(pixels, reference)
                    if background is not None:
                        break
            used_background |= background is not None

            frame_events = []
            if uncertain:
                frame_events.append(
                    ReviewEvent(
                        id=f"{FAIL_SAFE_ID_PREFIX}{index:06d}"
                        + (STATIC_BACKGROUND_SUFFIX if background is not None else ""),
                        kind="FACE" if request.face_enabled else "TEXT",
                        start_ms=start,
                        end_ms=end,
                        bbox=BoundingBox(x=0, y=0, width=width, height=height),
                        is_placeholder=False,
                        adapter=FAIL_SAFE_ADAPTER,
                        is_fail_safe=True,
                    )
                )
            if not uncertain or face_tracker is not None or text_tracker is not None:
                for detection in tracked:
                    is_face = detection.kind == "FACE"
                    stabilize = is_face and face_tracker is not None
                    margin = (
                        max(16, round(0.20 * max(detection.bbox.width, detection.bbox.height)))
                        if stabilize
                        else 16
                    )
                    # Align outward to H.264 macroblocks to keep mixed edges outside the face.
                    box = expanded_box(
                        detection.bbox, width, height, margin, 16 if stabilize else 1
                    )
                    frame_events.append(
                        ReviewEvent(
                            id=f"{detection.kind.lower()}-{index:06d}-{detection.track_id}",
                            kind=detection.kind,
                            start_ms=start,
                            end_ms=end,
                            bbox=box,
                            track_id=detection.track_id,
                            confidence=(
                                detection.confidence
                                if (is_face and getattr(face, "has_detector_scores", False))
                                or (not is_face and text_tracker is not None)
                                else None
                            ),
                            is_placeholder=placeholder,
                            adapter=getattr(
                                face if is_face else ocr,
                                "name",
                                "custom-detector",
                            ),
                        )
                    )
            if not uncertain and guards and pixels.nbytes <= 1920 * 1080 * 3:
                # Capture before corrections so an ordinary edit cannot weaken the reference.
                masked_reference = pixels.copy()
                for box in (*guards, *(event.bbox for event in frame_events if event.bbox)):
                    masked_reference[box.y : box.y + box.height, box.x : box.x + box.width] = 0
                if not checkpoints or start - checkpoints[-1][0] >= 600:
                    checkpoints.append((start, masked_reference))
                    if len(checkpoints) > 2:
                        checkpoints.pop(0)
            if background is not None:
                pixels[:] = background

            frame_events = apply_frame_corrections(
                frame_events,
                request.mask_corrections,
                index,
                start,
                end,
                observed_ids,
                observed_tracks,
            )
            # A decision applies only to actual fallback frames fully within the reviewed range.
            if decision is not None:
                frame_events = [event for event in frame_events if not event.is_fail_safe]
                boxes = (
                    *decision.boxes,
                    *(
                        box_at(mask, start)
                        for mask in decision.timed_boxes
                        if mask.start_ms < end and start < mask.end_ms
                    ),
                )
                for box in boxes:
                    pixels[box.y : box.y + box.height, box.x : box.x + box.width] = 0
            for event in frame_events:
                if event.is_fail_safe and background is not None:
                    continue
                box = event.bbox
                if box is None:
                    raise MediaError("Image mask has no bounding box")
                pixels[box.y : box.y + box.height, box.x : box.x + box.width] = 0
            # Departures retain a non-editable safety margin, even after ordinary corrections.
            for box in guards:
                pixels[box.y : box.y + box.height, box.x : box.x + box.width] = 0
            if len(frame_events) > MAX_EVENTS:
                raise MediaError(
                    "Per-frame event budget exceeded", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
                )
            remaining = MAX_EVENTS - len(events)
            events.extend(frame_events[:remaining])
            for event in frame_events[remaining:]:
                report_limited = True
                if event.is_fail_safe:
                    if (
                        overflow_protected
                        and overflow_protected[-1].end_ms == event.start_ms
                        and overflow_protected[-1].id.endswith(STATIC_BACKGROUND_SUFFIX)
                        == event.id.endswith(STATIC_BACKGROUND_SUFFIX)
                    ):
                        overflow_protected[-1] = overflow_protected[-1].model_copy(
                            update={"end_ms": event.end_ms}
                        )
                    elif len(overflow_protected) < MAX_OVERFLOW_PROTECTED_INTERVALS:
                        overflow_protected.append(event)
                    else:
                        raise MediaError(
                            "Protected interval report budget exceeded",
                            code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                        )

        video = work / "video.mp4"
        render_video(source, video, metadata, MAX_RAW_BYTES, redact)
        if used_background:
            adapters.append(
                AdapterInfo(
                    name="protected-static-background", modality="image", is_placeholder=False
                )
            )
        events.extend(overflow_protected)
        if any(
            (c.event_id is not None and c.event_id not in observed_ids)
            or (c.track_id is not None and c.track_id not in observed_tracks)
            for c in request.mask_corrections
        ):
            raise MediaError("Correction target is not a source or current manual event")
        return video, report_limited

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
        reporter_authorized: bool,
    ) -> Path:
        if (request.voice_enabled or request.audio_pii_enabled) and asr is None:
            raise MediaDependencyUnavailable(
                "ASR adapter is unavailable", code=MediaErrorCode.ASR_ADAPTER_UNAVAILABLE
            )
        if duration_ms * 32 > MAX_AUDIO_BYTES:
            raise MediaError(
                "Decoded audio budget exceeded", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
            )
        decoded, shifted, redacted = (
            work / "decoded.wav",
            work / "shifted.wav",
            work / "redacted.wav",
        )
        run_stage(
            Stage.AUDIO_DECODE,
            "ffmpeg",
            _ffmpeg,
            [
                "-copyts",
                "-start_at_zero",
                *_input(source),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-af",
                "aresample=16000:async=1:first_pts=0",
                "-t",
                str(duration_ms / 1000),
                "-c:a",
                "pcm_s16le",
                str(decoded),
            ],
            decoding=True,
        )
        observations = (
            run_stage(Stage.ASR, getattr(asr, "name", "asr"), asr.transcribe, decoded)
            if request.voice_enabled or request.audio_pii_enabled
            else ()
        )
        segments = speaker_intervals(
            observations, duration_ms, reporter_authorized=reporter_authorized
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
            run_stage(
                Stage.AUDIO_REDACT,
                "pitch-shift",
                _ffmpeg,
                [
                    *_input(decoded),
                    "-af",
                    "asetrate=19027,aresample=16000,atempo=0.840896,apad",
                    "-t",
                    str(duration_ms / 1000),
                    "-c:a",
                    "pcm_s16le",
                    str(shifted),
                ],
            )
            if reporter_authorized:
                restored = work / "reporter-restored.wav"
                restore_reporter_pcm(decoded, shifted, restored, segments)
                shifted = restored
                adapters.append(
                    AdapterInfo(
                        name="fixture-manual-speaker-reporter-exemption",
                        modality="audio",
                        is_placeholder=True,
                    )
                )
            for index, segment in enumerate(segments):
                if segment.speaker != "REPORTER":
                    events.append(
                        ReviewEvent(
                            id=f"voice-{index + 1:06d}",
                            kind="VOICE",
                            start_ms=segment.start_ms,
                            end_ms=segment.end_ms,
                            is_placeholder=placeholder,
                            adapter=f"prototype-pitch-shift-{segment.speaker.lower()}",
                        )
                    )
            adapters.append(
                AdapterInfo(name="prototype-pitch-shift", modality="audio", is_placeholder=False)
            )
        else:
            shifted = decoded
        intervals = pii_intervals(observations) if request.audio_pii_enabled else ()
        run_stage(Stage.AUDIO_REDACT, "pcm-redaction", silence_pcm, shifted, redacted, intervals)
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
                    adapter=(
                        "uncertain-language-silence"
                        if any(
                            item.requires_silence
                            and item.start_ms < interval.end_ms
                            and interval.start_ms < item.end_ms
                            for item in observations
                        )
                        else "regex-pii-and-pcm-silence"
                    ),
                )
            )
        return redacted
