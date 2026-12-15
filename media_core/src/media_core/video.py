"""Decode, redact and encode video without staging raw frames."""

import errno
import time
from collections.abc import Callable, Iterator
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

from .diagnostics import MediaError, MediaErrorCode
from .models import MediaMetadata

TIME_BASE = Fraction(1, 90_000)
MAX_ENCODED_BYTES = 128 * 1024 * 1024
MAX_VIDEO_SECONDS = 600
MAX_DECODE_PIXELS = 4096 * 2304  # Allow codec alignment around the UHD input limit.
STATIC_BACKGROUND_SUFFIX = "-static-background"


def static_background(pixels: np.ndarray, reference: np.ndarray) -> np.ndarray | None:
    """Return only tiles from a previously masked frame whose scene content stayed put."""
    tile = 16
    height, width = pixels.shape[:2]
    rows, cols = height // tile, width // tile
    h, w = rows * tile, cols * tile
    delta = cv2.absdiff(pixels[:h, :w], reference[:h, :w])
    similar = cv2.inRange(delta, (0, 0, 0), (16, 16, 16))
    stable = (
        np.count_nonzero(similar.reshape(rows, tile, cols, tile), axis=(1, 3))
        >= 0.98 * tile**2
    ).astype(np.uint8)
    stable = cv2.erode(stable, np.ones((3, 3), dtype=np.uint8))
    matching = cv2.erode(similar, np.ones((5, 5), dtype=np.uint8))
    visible = np.repeat(np.repeat(stable, tile, axis=0), tile, axis=1).astype(bool)
    visible &= (matching != 0) & np.any(reference[:h, :w] > 3, axis=2)
    if np.count_nonzero(visible) < 0.075 * h * w:
        return None
    result = np.zeros_like(pixels)
    np.copyto(result[:h, :w], reference[:h, :w], where=visible[:, :, None])
    return result


def frame_intervals(
    frames: Iterator[av.VideoFrame],
    origin: Fraction,
    stream_end: Fraction | None,
) -> Iterator[tuple[av.VideoFrame, Fraction, Fraction]]:
    previous: av.VideoFrame | None = None
    start = Fraction(0)
    for frame in frames:
        if frame.is_corrupt or frame.pts is None or not frame.time_base or frame.time_base <= 0:
            raise MediaError("Invalid decoded video frame", code=MediaErrorCode.MEDIA_DECODE_FAILED)
        timestamp = frame.pts * frame.time_base - origin
        # Container start_time is in microseconds, even for streams with finer precision.
        if timestamp < -Fraction(1, av.time_base):
            raise MediaError("Video frame precedes the container timeline")
        timestamp = max(Fraction(0), timestamp)
        if previous is not None:
            if timestamp <= start:
                raise MediaError("Non-increasing video presentation timestamps")
            yield previous, start, timestamp
        previous, start = frame, timestamp
    if previous is None:
        raise MediaError("Empty video stream", code=MediaErrorCode.MEDIA_DECODE_FAILED)
    assert previous.time_base is not None
    end = start + previous.duration * previous.time_base if previous.duration else stream_end
    if end is None or end <= start:
        raise MediaError("Unknown duration of final video frame")
    yield previous, start, end


def render_video(
    source: Path,
    destination: Path,
    metadata: MediaMetadata,
    raw_budget: int,
    redact: Callable[[int, int, int, np.ndarray], None],
) -> None:
    width, height = metadata.width, metadata.height
    if width is None or height is None:
        raise MediaError("Video dimensions are required")
    # Bound simultaneous BGR conversions and copies, independently of the movie length.
    if 4 * width * height * 3 > raw_budget:
        raise MediaError(
            "Frame working set exceeds budget", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
        )
    deadline = time.monotonic() + MAX_VIDEO_SECONDS
    encoded_bytes = 0
    output_phase = False
    try:
        # Supplying an already open file and disabling MOV references prevents nested inputs.
        with (
            source.open("rb") as input_file,
            av.open(
                input_file,
                format="mov",
                mode="r",
                options={"enable_drefs": "0", "protocol_whitelist": "file"},
            ) as input_movie,
        ):
            stream = input_movie.streams.video[0]
            stream.codec_context.thread_count = 1
            stream.codec_context.options = {
                "err_detect": "explode",
                "max_pixels": str(MAX_DECODE_PIXELS),
            }
            origin = Fraction(input_movie.start_time or 0, av.time_base)
            stream_end = (
                (stream.start_time + stream.duration) * stream.time_base - origin
                if stream.start_time is not None
                and stream.duration is not None
                and stream.time_base
                else None
            )
            # The rate is an encoder hint. PTS and durations come only from the input timeline.
            rate_hint = min(stream.average_rate or Fraction(25), Fraction(60))
            output_phase = True
            with av.open(str(destination), "w", format="mp4", options={"use_editlist": "1"}) as out:
                encoder = out.add_stream(
                    "libx264",
                    rate=rate_hint,
                    options={"preset": "ultrafast", "tune": "zerolatency", "crf": "18"},
                )
                encoder.width, encoder.height = width, height
                encoder.pix_fmt = "yuv420p"
                encoder.codec_context.thread_count = 1
                encoder.codec_context.max_b_frames = 0
                encoder.codec_context.time_base = TIME_BASE
                encoder.time_base = TIME_BASE
                intervals = frame_intervals(iter(input_movie.decode(stream)), origin, stream_end)
                index = 0
                while True:
                    output_phase = False
                    interval = next(intervals, None)
                    if interval is None:
                        break
                    frame, start, end = interval
                    if time.monotonic() > deadline:
                        raise MediaError(
                            "Video render exceeded time budget",
                            code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                        )
                    expected = (
                        (height, width) if metadata.rotation in (90, 270) else (width, height)
                    )
                    if (frame.width, frame.height) != expected:
                        raise MediaError("Unexpected video dimensions during decode")
                    start_ms = round(start * 1000)
                    end_ms = min(round(end * 1000), metadata.duration_ms)
                    if end_ms <= start_ms or end * 1000 > metadata.duration_ms + 150:
                        raise MediaError("Invalid presentation interval")
                    pixels = frame.to_ndarray(format="bgr24")
                    if metadata.rotation:
                        pixels = np.ascontiguousarray(np.rot90(pixels, metadata.rotation // 90))
                    redact(index, start_ms, end_ms, pixels)
                    output_phase = True
                    masked = av.VideoFrame.from_ndarray(pixels, format="bgr24")
                    masked.pts = round(start / TIME_BASE)
                    masked.time_base = TIME_BASE
                    packets = encoder.encode(masked)
                    if len(packets) != 1 or packets[0].pts != masked.pts:
                        raise MediaError("Encoder did not preserve the video frame sequence")
                    packet = packets[0]
                    packet.duration = round(end / TIME_BASE) - masked.pts
                    encoded_bytes += packet.size
                    if encoded_bytes > MAX_ENCODED_BYTES:
                        raise MediaError(
                            "Compressed video exceeded temporary storage budget",
                            code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                        )
                    out.mux(packet)
                    del frame, pixels, masked, interval
                    index += 1
                output_phase = True
                if encoder.encode(None):
                    raise MediaError("Unexpected delayed video frames")
    except (OSError, av.FFmpegError) as error:
        if error.errno in (errno.ENOSPC, errno.ENOMEM, errno.EFBIG):
            code = MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
        elif output_phase:
            code = MediaErrorCode.OFFLINE_PROCESSING_FAILED
        else:
            code = MediaErrorCode.MEDIA_DECODE_FAILED
        raise MediaError("Video read or write failed", code=code) from None
