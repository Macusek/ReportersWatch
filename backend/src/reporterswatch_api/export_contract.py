import json
from pathlib import Path

from .main import app
from .models import JobStatus, Role


def export(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "openapi.json").write_text(
        json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (directory / "statuses.json").write_text(
        json.dumps({"statuses": list(JobStatus), "roles": list(Role)}, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    export(parser.parse_args().directory)
