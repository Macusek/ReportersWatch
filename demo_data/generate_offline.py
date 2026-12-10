"""Create original canonical CC0 demo and SHA manifest; never run during image builds."""

import hashlib
import json
import math
import os
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    root = Path(__file__).resolve().parent
    output = root / "offline-demo.mp4"
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")
    with tempfile.TemporaryDirectory(prefix="rw-original-synthetic-") as temporary:
        temporary = Path(temporary)
        raw, wav = temporary / "frames.bgr", temporary / "tone.wav"
        with raw.open("wb") as writer:
            for index in range(18):
                image = np.full((720, 1280, 3), (190, 210, 230), dtype=np.uint8)
                cv2.putText(
                    image,
                    "SYNTHETIC DEMO / MANUAL FIXTURE ADAPTERS",
                    (35, 55),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (30, 30, 30),
                    2,
                )
                x = 140 + index * 6
                cv2.ellipse(
                    image, (x + 90, 290), (86, 108), 0, 0, 360, (140, 180, 210), -1
                )
                for eye_x in (x + 60, x + 120):
                    cv2.circle(image, (eye_x, 265), 10, (20, 20, 20), -1)
                cv2.ellipse(image, (x + 90, 320), (38, 20), 0, 0, 180, (20, 20, 20), 4)
                cv2.putText(
                    image,
                    "demo@example.invalid",
                    (640, 465),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1,
                    (15, 15, 15),
                    2,
                )
                cv2.putText(
                    image,
                    "Synthetic tone: NOT speech / NOT biometric reference",
                    (35, 660),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (30, 30, 30),
                    2,
                )
                writer.write(image.tobytes())
        with wave.open(str(wav), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(
                b"".join(
                    struct.pack(
                        "<h",
                        int(
                            10000 * math.sin(2 * math.pi * 440 * i / 16000)
                            + 2000 * math.sin(2 * math.pi * 660 * i / 16000)
                        ),
                    )
                    for i in range(48000)
                )
            )
        subprocess.run(
            [
                binary,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "-s",
                "1280x720",
                "-r",
                "6",
                "-i",
                str(raw),
                "-i",
                str(wav),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-t",
                "3",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-map_metadata",
                "-1",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=True,
            timeout=60,
            capture_output=True,
        )
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest = {
        "sha256": digest,
        "duration_ms": 3000,
        "fps": 6,
        "width": 1280,
        "height": 720,
        "face_bbox": {"x": 140, "y": 180, "width": 180, "height": 220},
        "face_dx_per_frame": 6,
        "text_bbox": {"x": 630, "y": 420, "width": 500, "height": 65},
        "text": "demo@example.invalid",
        "speech": [
            {
                "start_ms": 1000,
                "end_ms": 1700,
                "text": "demo@example.invalid",
                "speaker": "UNCERTAIN",
            }
        ],
        "warning": "Entirely synthetic CC0 clip. Face/OCR/ASR annotations are manual placeholders; audio is tones, not speech.",
    }
    (root / "offline-demo.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
