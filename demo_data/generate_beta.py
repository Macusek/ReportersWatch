"""Original CC0 beta fixtures. Tones/cartoons and manual labels, never biometrics."""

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
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")

    def ffmpeg(args: list[str]) -> None:
        subprocess.run(
            [binary, "-nostdin", "-v", "error", "-y", *args],
            check=True,
            capture_output=True,
            timeout=60,
        )

    with tempfile.TemporaryDirectory(prefix="rw-original-beta-synthetic-") as temporary:
        temporary = Path(temporary)
        raw, wav = temporary / "frames.bgr", temporary / "tones.wav"
        with raw.open("wb") as writer:
            for index in range(18):
                image = np.full((720, 1280, 3), (190, 210, 230), dtype=np.uint8)
                cv2.putText(
                    image,
                    "BETA / SYNTHETIC MANUAL REPORTER FIXTURE",
                    (35, 55),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (20, 20, 20),
                    2,
                )
                for x, label, color in [
                    (140 + index * 6, "OTHER", (140, 180, 210)),
                    (820, "REPORTER (manual)", (200, 190, 140)),
                ]:
                    cv2.putText(
                        image,
                        label,
                        (x, 150),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (20, 20, 20),
                        2,
                    )
                    cv2.ellipse(image, (x + 90, 290), (86, 108), 0, 0, 360, color, -1)
                    for eye_x in (x + 60, x + 120):
                        cv2.circle(image, (eye_x, 265), 10, (20, 20, 20), -1)
                    cv2.ellipse(
                        image, (x + 90, 320), (38, 20), 0, 0, 180, (20, 20, 20), 4
                    )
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
                    "0-1s REPORTER / 1-2s OTHER / 2-3s UNCERTAIN: tones, NOT speech",
                    (35, 660),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (20, 20, 20),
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
                            10000
                            * math.sin(
                                2
                                * math.pi
                                * (440, 550, 660)[min(2, i // 16000)]
                                * i
                                / 16000
                            )
                        ),
                    )
                    for i in range(48000)
                )
            )
        ffmpeg(
            [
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
                str(root / "beta-demo.mp4"),
            ]
        )
        ffmpeg(
            [
                "-i",
                str(root / "beta-demo.mp4"),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-c",
                "copy",
                "-map_metadata",
                "-1",
                str(root / "beta-demo.mov"),
            ]
        )
        ffmpeg(
            [
                "-i",
                str(wav),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                "-map_metadata",
                "-1",
                str(root / "beta-demo.mp3"),
            ]
        )
    base = {
        "duration_ms": 3000,
        "fps": 6,
        "width": 1280,
        "height": 720,
        "face_bbox": {"x": 140, "y": 180, "width": 180, "height": 220},
        "face_dx_per_frame": 6,
        "reporter_face_bbox": {"x": 820, "y": 180, "width": 180, "height": 220},
        "reporter_face_dx_per_frame": 0,
        "reporter_profile_id": "demo-reporter",
        "text_bbox": {"x": 630, "y": 420, "width": 500, "height": 65},
        "text": "demo@example.invalid",
        "speech": [
            {
                "start_ms": 0,
                "end_ms": 1000,
                "speaker": "REPORTER",
                "text": "synthetic reporter tone",
            },
            {
                "start_ms": 550,
                "end_ms": 750,
                "speaker": "REPORTER",
                "text": "reporter@example.invalid",
            },
            {
                "start_ms": 1000,
                "end_ms": 2000,
                "speaker": "OTHER",
                "text": "synthetic bystander tone",
            },
            {
                "start_ms": 1450,
                "end_ms": 1650,
                "speaker": "OTHER",
                "text": "demo@example.invalid",
            },
            {
                "start_ms": 2000,
                "end_ms": 3000,
                "speaker": "UNCERTAIN",
                "text": "synthetic uncertain tone",
            },
        ],
        "warning": "CC0 original cartoons/tones. Reporter/face/OCR/ASR labels are manual fixtures, not identity recognition.",
    }
    for extension, name in [
        ("mp4", "beta-demo.json"),
        ("mov", "beta-demo-mov.json"),
        ("mp3", "beta-demo-mp3.json"),
    ]:
        with (root / f"beta-demo.{extension}").open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        (root / name).write_text(
            json.dumps({"sha256": digest, **base}, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
