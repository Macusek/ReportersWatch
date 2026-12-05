"""Generate original, synthetic CC0 fixtures. No real voice, face or personal information."""

import math
import os
import struct
import subprocess
import wave
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent
    with wave.open(str(root / "reporter_voice_reference.wav"), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(
            b"".join(
                struct.pack("<h", int(5000 * math.sin(2 * math.pi * 440 * i / 16000)))
                for i in range(16000)
            )
        )
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")
    for extension in ("mp4", "mov"):
        subprocess.run(
            [
                binary,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1280x720:rate=10",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000",
                "-t",
                "2",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(root / f"synthetic.{extension}"),
            ],
            check=True,
            timeout=60,
            capture_output=True,
        )
    subprocess.run(
        [
            binary,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(root / "reporter_voice_reference.wav"),
            "-c:a",
            "libmp3lame",
            str(root / "synthetic.mp3"),
        ],
        check=True,
        timeout=15,
        capture_output=True,
    )


if __name__ == "__main__":
    main()
