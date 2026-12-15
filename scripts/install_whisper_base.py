"""Install checksum-pinned public ASR weights during image build or offline staging."""

import argparse
import hashlib
import shutil
import tempfile
import urllib.request
from pathlib import Path

REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
ORIGIN = f"https://huggingface.co/Systran/faster-whisper-base/resolve/{REVISION}"
SHA256 = {
    "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
    "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}


def verify(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def install(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, digest in SHA256.items():
        destination = directory / name
        if verify(destination, digest):
            continue
        with tempfile.TemporaryDirectory(dir=directory) as work:
            asset = Path(work) / name
            request = urllib.request.Request(
                f"{ORIGIN}/{name}?download=true", headers={"Cache-Control": "no-cache"}
            )
            with (
                urllib.request.urlopen(request, timeout=120) as source,
                asset.open("wb") as target,
            ):
                shutil.copyfileobj(source, target, length=1024 * 1024)
            if not verify(asset, digest):
                raise ValueError(f"Bad checksum for {name}")
            asset.chmod(0o444)
            asset.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    install(parser.parse_args().destination)
