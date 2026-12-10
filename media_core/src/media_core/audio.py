"""Separate ASR/PII/PCM adapters. No raw speech or OCR text enters review JSON."""

import re
import wave
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
from pydantic import Field

from .models import TimeRange
from .probe import MediaDependencyUnavailable


class SpeechObservation(TimeRange):
    text: str = Field(repr=False, exclude=True)
    speaker: Literal["REPORTER", "OTHER", "UNCERTAIN"] = "UNCERTAIN"


class ASRAdapter(Protocol):
    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]: ...


class UnavailableASRAdapter:
    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]:
        raise MediaDependencyUnavailable("ASR_ADAPTER_UNAVAILABLE: no local ASR model configured")


PII_PATTERNS = (
    re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE),
    re.compile(r"(?<!\d)(?:\+48[ -]?)?(?:\d[ -]?){9,11}(?!\d)"),
)


def contains_pii(text: str) -> bool:
    """Baseline regex only: it does not detect all names, addresses or spoken spellings."""
    return any(pattern.search(text) for pattern in PII_PATTERNS)


def pii_intervals(observations: tuple[SpeechObservation, ...]) -> tuple[TimeRange, ...]:
    return tuple(
        TimeRange(start_ms=s.start_ms, end_ms=s.end_ms)
        for s in observations
        if contains_pii(s.text)
    )


def silence_pcm(
    source: Path, destination: Path, intervals: tuple[TimeRange, ...], *, margin_ms: int = 80
) -> None:
    with wave.open(str(source), "rb") as wav:
        channels, sample_width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        if sample_width != 2 or channels != 1:
            raise ValueError("PCM adapter requires mono signed16 WAV")
        params = wav.getparams()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").copy()
    for interval in intervals:
        start = max(0, (interval.start_ms - margin_ms) * rate // 1000)
        end = min(len(samples), (interval.end_ms + margin_ms) * rate // 1000)
        samples[start:end] = 0
    with wave.open(str(destination), "wb") as wav:
        wav.setparams(params)
        wav.writeframes(samples.tobytes())
