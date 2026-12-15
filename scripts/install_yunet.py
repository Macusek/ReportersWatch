"""Install the checksum-pinned OpenCV Zoo face detector and its license."""

import argparse
import hashlib
import tempfile
import urllib.request
from pathlib import Path

REVISION = "47534e27c9851bb1128ccc0102f1145e27f23f98"
DIRECTORY = f"opencv/opencv_zoo/{REVISION}/models/face_detection_yunet"
MODEL = "face_detection_yunet_2023mar.onnx"
SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


def install(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        staging = Path(temporary)
        with urllib.request.urlopen(
            f"https://media.githubusercontent.com/media/{DIRECTORY}/{MODEL}", timeout=60
        ) as response:
            weights = response.read(232590)
        if len(weights) != 232589 or hashlib.sha256(weights).hexdigest() != SHA256:
            raise ValueError("Invalid YuNet model size or checksum")
        with urllib.request.urlopen(
            f"https://raw.githubusercontent.com/{DIRECTORY}/LICENSE", timeout=60
        ) as response:
            license_text = response.read(8192)
        if not license_text.startswith(b"MIT License"):
            raise ValueError("Missing YuNet license")
        (staging / MODEL).write_bytes(weights)
        (staging / "LICENSE").write_bytes(license_text)
        for asset in staging.iterdir():
            asset.chmod(0o444)
            asset.replace(destination / asset.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    install(parser.parse_args().destination)
