"""Local Faster-Whisper CPU adapter over fixed-size windows of aligned PCM."""

import importlib.util
import logging
import math
import wave
from pathlib import Path

import numpy as np

from .audio import SpeechObservation
from .diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode

MODEL_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
SAMPLE_RATE = 16_000
WINDOW = 25 * SAMPLE_RATE
OVERLAP = 2 * SAMPLE_RATE
MAX_OBSERVATIONS = 5000


def unavailable_asr() -> MediaDependencyUnavailable:
    return MediaDependencyUnavailable(
        "Local ASR unavailable", code=MediaErrorCode.ASR_ADAPTER_UNAVAILABLE
    )


class FasterWhisperASR:
    name = "faster-whisper-base-cpu-int8"

    def __init__(self, model_directory: Path, cpu_threads: int = 2):
        self.model_directory = model_directory
        self.cpu_threads = cpu_threads
        self._model = None

    def check_available(self) -> None:
        try:
            if importlib.util.find_spec("faster_whisper") is None or any(
                not (asset := self.model_directory / name).is_file() or not asset.stat().st_size
                for name in MODEL_FILES
            ):
                raise unavailable_asr()
        except (OSError, ImportError, ValueError):
            raise unavailable_asr() from None

    def _engine(self):
        if self._model is None:
            self.check_available()
            from faster_whisper import WhisperModel

            # The library's debug logging can include material-derived analysis.
            logging.getLogger("faster_whisper").disabled = True
            self._model = WhisperModel(
                str(self.model_directory.resolve()),
                device="cpu",
                compute_type="int8",
                cpu_threads=self.cpu_threads,
                num_workers=1,
                local_files_only=True,
            )
        return self._model

    def prepare(self) -> None:
        try:
            self._engine()
        except Exception:  # noqa: BLE001 - extension initialization must be sanitized
            raise unavailable_asr() from None

    def verify_inference(self) -> None:
        self.prepare()
        samples = np.sin(np.arange(SAMPLE_RATE, dtype=np.float32) * 0.1) * 0.05
        segments, _ = self._model.transcribe(samples, language="en", beam_size=1)
        tuple(segments)

    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]:
        observations: list[SpeechObservation] = []
        self.prepare()
        try:
            model = self._model
            with wave.open(str(source), "rb") as track:
                if (track.getframerate(), track.getnchannels(), track.getsampwidth()) != (
                    SAMPLE_RATE,
                    1,
                    2,
                ):
                    raise ValueError("Invalid aligned PCM")
                total = track.getnframes()
                duration = (total * 1000) // SAMPLE_RATE
                for offset in range(0, total, WINDOW - OVERLAP):
                    track.setpos(offset)
                    pcm = np.frombuffer(track.readframes(WINDOW), dtype="<i2")
                    if np.any(pcm):
                        samples = pcm.astype(np.float32) / 32768
                        segments, info = model.transcribe(
                            samples,
                            beam_size=3,
                            condition_on_previous_text=False,
                        )
                        base = offset / SAMPLE_RATE
                        if info.language not in ("pl", "en"):
                            # Do not publish unrecognised speech or diagnose it as missing weights.
                            end = min(duration, round((base + len(pcm) / SAMPLE_RATE) * 1000))
                            if end > round(base * 1000):
                                observations.append(
                                    SpeechObservation(
                                        start_ms=round(base * 1000),
                                        end_ms=end,
                                        text="",
                                        requires_silence=True,
                                    )
                                )
                            if track.tell() >= total:
                                break
                            continue
                        for segment in segments:
                            if not (
                                math.isfinite(segment.start)
                                and math.isfinite(segment.end)
                                and 0 <= segment.start < segment.end
                            ):
                                raise ValueError("Invalid speech timing")
                            start = round((base + segment.start) * 1000)
                            end = min(duration, round((base + segment.end) * 1000))
                            if start >= end or not (content := segment.text.strip()):
                                continue
                            if len(observations) >= MAX_OBSERVATIONS:
                                raise MediaError(
                                    "Speech observation budget exceeded",
                                    code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                                )
                            observations.append(
                                SpeechObservation(
                                    start_ms=start,
                                    end_ms=end,
                                    text=content,
                                    speaker="UNCERTAIN",
                                )
                            )
                    if track.tell() >= total:
                        break
        except MediaError:
            raise
        except Exception:  # noqa: BLE001 - model extensions must fail closed
            # Third-party decoding/inference errors may contain paths or transcript text.
            raise MediaError(
                "Local speech analysis failed", code=MediaErrorCode.ASR_INFERENCE_FAILED
            ) from None
        return tuple(sorted(observations, key=lambda span: span.start_ms))
