"""Package the Git-visible source tree; never include private dev configuration."""

import argparse
import subprocess
import zipfile
from pathlib import Path, PurePosixPath


def package(root: Path, destination: Path) -> int:
    paths = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=root,
        )
        .decode("utf-8")
        .split("\0")
    )
    sources: list[tuple[str, Path]] = []
    for name in sorted(set(filter(None, paths))):
        relative = PurePosixPath(name)
        if relative == PurePosixPath("compose.uat-test.yaml"):
            continue
        if (
            any(
                part in {".git", "secrets", "node_modules", "tmp", "dist"}
                for part in relative.parts
            )
            or (relative.name.startswith(".env") and relative.name != ".env.example")
            or relative.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".kdbx"}
            or relative.name.startswith("credentials.")
        ):
            raise ValueError(
                "Private or generated path is Git-visible; refusing package"
            )
        source = root / relative
        if source.is_symlink():
            raise ValueError("Symlinks require explicit packaging review")
        if source.is_file():
            sources.append((name, source))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, source in sources:
            archive.write(source, arcname="ReportersWatch/" + name)
    return len(sources)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=root / "dist/reporterswatch-v0.1.0-beta.zip"
    )
    args = parser.parse_args()
    print(
        f"Packaged {package(root, args.output)} source files; no local credentials included"
    )


if __name__ == "__main__":
    main()
