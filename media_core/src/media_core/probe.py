"""Bounded local-only FFprobe adapter. Never persist raw subprocess stderr."""

import json
import math
import os
import re
import subprocess
from pathlib import Path

from .diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from .models import MediaMetadata


class MediaCommandRejected(MediaError):
    """Local tool returned a failure without exposing its stderr."""


def local_file(source: Path) -> Path:
    raw = str(source)
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]{1,}:", raw) or raw.startswith(("\\\\", "//")):
        raise MediaError("Only local regular files are permitted")
    try:
        path = source.resolve(strict=True)
    except OSError:
        raise MediaError("Local input is unavailable") from None
    if str(path).startswith(("\\\\", "//")):
        raise MediaError("Only local regular files are permitted")
    if not path.is_file():
        raise MediaError("Input must be a regular file")
    return path


def run_binary(args: list[str], *, timeout: float = 15) -> str:
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        raise MediaDependencyUnavailable(
            "Required local FFmpeg/FFprobe binary is unavailable"
        ) from None
    except OSError:
        raise MediaDependencyUnavailable("Local media binary could not be executed") from None
    except subprocess.TimeoutExpired:
        raise MediaError(
            "Media command timed out", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
        ) from None
    except subprocess.CalledProcessError:
        raise MediaCommandRejected("Media command rejected the input") from None
    return result.stdout


def run_decode(args: list[str], **kwargs) -> str:
    try:
        return run_binary(args, **kwargs)
    except MediaCommandRejected:
        raise MediaError("Media decoding failed", code=MediaErrorCode.MEDIA_DECODE_FAILED) from None


def _probe_document(source: Path, *, binary: str | None = None) -> dict:
    path = local_file(source)
    raw = run_binary(
        [
            binary or os.environ.get("RW_FFPROBE", "ffprobe"),
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_entries",
            (
                "format=format_name,duration:"
                "stream=index,codec_type,codec_name,width,height,duration:"
                "stream_side_data=rotation"
            ),
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data["streams"], list):
            raise TypeError
        return data
    except (KeyError, ValueError, TypeError):
        raise MediaError("Invalid FFprobe metadata") from None


def _metadata(data: dict) -> MediaMetadata:
    try:
        fmt = data["format"]
        duration = float(fmt["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError
        video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
        rotation = (
            next(
                (
                    entry["rotation"]
                    for entry in video.get("side_data_list", [])
                    if "rotation" in entry
                ),
                0,
            )
            % 360
        )
        width, height = video.get("width"), video.get("height")
        if rotation in (90, 270):
            width, height = height, width
        return MediaMetadata(
            container=fmt["format_name"],
            duration_ms=round(duration * 1000),
            video_codec=video.get("codec_name"),
            audio_codec=audio.get("codec_name"),
            width=width,
            height=height,
            rotation=rotation,
        )
    except (KeyError, ValueError, TypeError):
        raise MediaError("Invalid FFprobe metadata") from None


def probe(source: Path, *, binary: str | None = None) -> MediaMetadata:
    """Diagnostic metadata summary; use validate_file before accepting an upload."""
    return _metadata(_probe_document(source, binary=binary))


def _signature(path: Path, extension: str) -> None:
    with path.open("rb") as stream:
        header = stream.read(32)
    if extension == ".mp3":
        # ID3 is not sufficient by itself: FFprobe and decode must also succeed.
        valid = header.startswith(b"ID3") or (
            len(header) >= 2 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0
        )
    else:
        # Common ISO BMFF/QuickTime atoms. The demuxer verifies the entire structure.
        valid = len(header) >= 12 and (
            header[4:8] == b"ftyp"
            or extension == ".mov"
            and header[4:8] in (b"moov", b"mdat", b"wide", b"free")
        )
        if valid and header[4:8] == b"ftyp":
            brand = header[8:12]
            if extension == ".mov":
                valid = brand == b"qt  "
            else:
                valid = brand in (
                    b"isom",
                    b"iso2",
                    b"iso4",
                    b"iso5",
                    b"iso6",
                    b"mp41",
                    b"mp42",
                    b"avc1",
                    b"hvc1",
                    b"hev1",
                )
    if not valid:
        raise MediaError("File signature does not match the MP4/MOV/MP3 input profile")


def _duration_seconds(raw: object) -> float:
    try:
        duration = float(raw)
        if not math.isfinite(duration) or duration <= 0 or duration > 1800:
            raise ValueError
        return duration
    except (TypeError, ValueError):
        raise MediaError("Invalid or unsupported media duration (maximum 30 minutes)") from None


def _validate_streams(data: dict, extension: str) -> None:
    streams = data["streams"]
    if not 1 <= len(streams) <= 8:
        raise MediaError("Prototype supports one to eight media streams")
    _duration_seconds(data["format"].get("duration"))
    video_count = 0
    for stream in streams:
        if not isinstance(stream, dict):
            raise MediaError("Invalid stream metadata")
        # Missing per-stream duration is common in MP3; the demuxer format
        # duration remains mandatory. Any present stream duration is checked.
        if stream.get("duration") not in (None, "N/A"):
            _duration_seconds(stream["duration"])
        kind = stream.get("codec_type")
        codec = stream.get("codec_name")
        if kind == "video" and extension != ".mp3":
            video_count += 1
            width, height = stream.get("width"), stream.get("height")
            if codec not in ("h264", "hevc"):
                raise MediaError("Unsupported video codec in a media stream")
            if not supported_dimensions(width, height):
                raise MediaError("Every video stream must be within 720p-4K")
        elif kind == "audio":
            if codec != ("mp3" if extension == ".mp3" else "aac"):
                raise MediaError("Unsupported audio codec in a media stream")
        else:
            raise MediaError("Unsupported stream type; only video/audio are accepted")
    if extension != ".mp3" and not video_count:
        raise MediaError("MP4/MOV input must contain video")


def decode_smoke(source: Path) -> None:
    """Decode only initial frames from ALL audio/video tracks; not a full integrity scan."""
    path = local_file(source)
    run_decode(
        [
            os.environ.get("RW_FFMPEG", "ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-abort_on",
            "empty_output+empty_output_stream",
            "-threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            "-map",
            "0:v?",
            "-map",
            "0:a?",
            "-t",
            "0.5",
            "-threads",
            "1",
            "-f",
            "null",
            "-",
        ]
    )


def validate_file(source: Path, original_filename: str) -> MediaMetadata:
    """Accept only known local profiles with valid signatures, all tracks and decode smoke.

    source may have an opaque staging filename. original_filename is used solely
    for extension validation; it is never passed to a subprocess or returned.
    """
    if not original_filename or any(c in original_filename for c in ("/", "\\", "\x00", ":")):
        raise MediaError("Invalid original filename")
    extension = Path(original_filename).suffix.lower()
    if extension not in (".mp4", ".mov", ".mp3"):
        raise MediaError("Only MP4, MOV and MP3 files are supported")
    path = local_file(source)
    try:
        _signature(path, extension)
    except OSError:
        raise MediaError("Local input is unavailable") from None
    data = _probe_document(path)
    metadata = _metadata(data)
    containers = set(metadata.container.split(","))
    if extension == ".mp3" and "mp3" not in containers:
        raise MediaError("Input container does not match its extension")
    if extension != ".mp3" and not containers.intersection({"mov", "mp4"}):
        raise MediaError("Input container does not match its extension")
    _validate_streams(data, extension)
    validate_input(metadata)
    decode_smoke(path)
    return metadata


def supported_dimensions(width: object, height: object) -> bool:
    if not isinstance(width, int) or not isinstance(height, int):
        return False
    short, long = sorted((width, height))
    return 720 <= short <= 2160 and 1280 <= long <= 3840


def validate_input(metadata: MediaMetadata) -> None:
    """Server-side reusable profile check; does not trust the filename suffix."""
    containers = set(metadata.container.split(","))
    if metadata.duration_ms > 1_800_000:
        raise MediaError("Duration exceeds 30 minutes")
    if metadata.video_codec is None:
        if "mp3" not in containers or metadata.audio_codec != "mp3":
            raise MediaError("Only MP3 standalone audio is supported")
        return
    if not containers.intersection({"mov", "mp4"}):
        raise MediaError("Only MP4/MOV video containers are supported")
    if metadata.video_codec not in ("h264", "hevc"):
        raise MediaError("Unsupported video codec")
    if metadata.audio_codec not in (None, "aac"):
        raise MediaError("Unsupported embedded audio codec")
    if not (metadata.width and metadata.height):
        raise MediaError("Video dimensions missing")
    if not supported_dimensions(metadata.width, metadata.height):
        raise MediaError("Video dimensions must be within 720p-4K")


def preview(source: Path, destination: Path) -> None:
    """Decode a short diagnostic preview. Must only be used with synthetic fixtures."""
    metadata = probe(source)
    validate_input(metadata)
    path = local_file(source)
    destination = destination.resolve()
    if destination == path or destination.exists():
        raise MediaError("Preview destination must be a new file")
    suffix = ".png" if metadata.video_codec else ".wav"
    if destination.suffix.lower() != suffix:
        raise MediaError(f"Preview destination must have suffix {suffix}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    options = ["-frames:v", "1"] if metadata.video_codec else ["-t", "1", "-c:a", "pcm_s16le"]
    run_binary(
        [
            os.environ.get("RW_FFMPEG", "ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            *options,
            str(destination),
        ]
    )
