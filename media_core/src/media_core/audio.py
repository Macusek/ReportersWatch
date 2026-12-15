"""Separate ASR/PII/PCM adapters. No raw speech or OCR text enters review JSON."""

import wave
from itertools import pairwise
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
from pydantic import Field

from .diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from .models import TimeRange
from .pii import SPOKEN_LABEL, SPOKEN_NUMBER_CONTINUATION, contains_pii


class SpeechObservation(TimeRange):
    text: str = Field(repr=False, exclude=True)
    speaker: Literal["REPORTER", "OTHER", "UNCERTAIN"] = "UNCERTAIN"
    requires_silence: bool = False


class SpeakerInterval(TimeRange):
    speaker: Literal["REPORTER", "OTHER", "UNCERTAIN"]


def speaker_intervals(
    observations: tuple[SpeechObservation, ...], duration_ms: int, *, reporter_authorized: bool
) -> tuple[SpeakerInterval, ...]:
    if len(observations) > 5000 or any(s.end_ms > duration_ms for s in observations):
        raise MediaError("ASR observations exceed the source budget")
    boundaries = sorted(
        {0, duration_ms, *(s.start_ms for s in observations), *(s.end_ms for s in observations)}
    )
    result: list[SpeakerInterval] = []
    for start, end in pairwise(boundaries):
        labels = {s.speaker for s in observations if s.start_ms < end and s.end_ms > start}
        if labels == {"REPORTER"} and reporter_authorized:
            speaker = "REPORTER"
        elif labels == {"OTHER"}:
            speaker = "OTHER"
        else:
            speaker = "UNCERTAIN"
        if result and result[-1].speaker == speaker:
            result[-1] = result[-1].model_copy(update={"end_ms": end})
        else:
            result.append(SpeakerInterval(start_ms=start, end_ms=end, speaker=speaker))
    return tuple(result)


def restore_reporter_pcm(
    original: Path, shifted: Path, destination: Path, intervals: tuple[SpeakerInterval, ...]
) -> None:
    with wave.open(str(original), "rb") as wav:
        rate = wav.getframerate()
        original_samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    with wave.open(str(shifted), "rb") as wav:
        params = wav.getparams()
        if wav.getframerate() != rate or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise MediaError("Incompatible PCM transformation output")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").copy()
    for interval in intervals:
        if interval.speaker == "REPORTER":
            start = interval.start_ms * rate // 1000
            end = min(interval.end_ms * rate // 1000, len(samples), len(original_samples))
            samples[start:end] = original_samples[start:end]
    with wave.open(str(destination), "wb") as wav:
        wav.setparams(params)
        wav.writeframes(samples.tobytes())


class ASRAdapter(Protocol):
    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]: ...


class UnavailableASRAdapter:
    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]:
        raise MediaDependencyUnavailable(
            "ASR_ADAPTER_UNAVAILABLE: no local ASR model configured",
            code=MediaErrorCode.ASR_ADAPTER_UNAVAILABLE,
        )


def pii_intervals(observations: tuple[SpeechObservation, ...]) -> tuple[TimeRange, ...]:
    speech = sorted(observations, key=lambda span: span.start_ms)
    intervals: list[TimeRange] = []
    for index, segment in enumerate(speech):
        marked = segment.requires_silence or contains_pii(segment.text)
        cue = SPOKEN_LABEL.search(segment.text)
        end = segment.end_ms
        if index + 1 < len(speech):
            following = speech[index + 1]
            close = 0 <= following.start_ms - end <= 800
            split_value = (
                close
                and not marked
                and not contains_pii(following.text)
                and contains_pii(f"{segment.text} {following.text}")
            )
            continued_value = (
                close
                and cue
                and (
                    not segment.text[cue.end() :].strip(" ,.:;-")
                    or (cue["phone"] and SPOKEN_NUMBER_CONTINUATION.match(following.text))
                )
            )
            # A number can continue past a segment that already contains part of it.
            if split_value or continued_value:
                end = following.end_ms
                marked = True
        if marked or cue:
            intervals.append(TimeRange(start_ms=segment.start_ms, end_ms=end))
    return tuple(intervals)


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
