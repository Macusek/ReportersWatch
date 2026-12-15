"""Bounded processing stages shared by the worker, API and media pipeline."""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum


class Stage(StrEnum):
    PREPARE = "PREPARE"
    VIDEO = "VIDEO"
    AUDIO_DECODE = "AUDIO_DECODE"
    ASR = "ASR"
    AUDIO_REDACT = "AUDIO_REDACT"
    ENCODE = "ENCODE"
    STORE = "STORE"


Observer = Callable[[Stage, str, float | None], None]
observer: ContextVar[Observer | None] = ContextVar("offline_stage_observer", default=None)


@contextmanager
def stage(name: Stage, adapter: str) -> Iterator[None]:
    callback = observer.get()
    if callback is None:
        yield
        return
    callback(name, adapter, None)
    start = time.monotonic()
    try:
        yield
    finally:
        callback(name, adapter, time.monotonic() - start)


def run_stage(name, adapter, function, *args, **kwargs):
    with stage(name, adapter):
        return function(*args, **kwargs)
