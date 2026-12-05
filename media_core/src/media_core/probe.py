"""Bounded local-only FFprobe adapter. Never persist raw subprocess stderr."""

import json
import math
import os
import re
import subprocess
from pathlib import Path

from .models import MediaMetadata


class MediaError(RuntimeError):
    pass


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
        raise MediaError("Required local FFmpeg/FFprobe binary is unavailable") from None
    except subprocess.TimeoutExpired:
        raise MediaError("Media command timed out") from None
    except subprocess.CalledProcessError:
        raise MediaError("Media command rejected the input") from None
    return result.stdout


def probe(source: Path, *, binary: str | None = None) -> MediaMetadata:
    path = local_file(source)
    raw = run_binary(
        [
            binary or os.environ.get("RW_FFPROBE", "ffprobe"),
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_entries",
            "format=format_name,duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        data = json.loads(raw)
        fmt = data["format"]
        duration = float(fmt["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError
        video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
        return MediaMetadata(
            container=fmt["format_name"],
            duration_ms=round(duration * 1000),
            video_codec=video.get("codec_name"),
            audio_codec=audio.get("codec_name"),
            width=video.get("width"),
            height=video.get("height"),
        )
    except (KeyError, ValueError, TypeError):
        raise MediaError("Invalid FFprobe metadata") from None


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
    if not (1280 <= metadata.width <= 3840 and 720 <= metadata.height <= 2160):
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
