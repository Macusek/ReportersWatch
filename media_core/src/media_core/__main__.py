import argparse
import sys
from pathlib import Path

from .probe import MediaError, preview, probe, validate_input


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Local synthetic-media diagnostic; no anonymization"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("probe")
    p.add_argument("source", type=Path)
    p = sub.add_parser("preview")
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--synthetic-fixture", action="store_true", required=True)
    args = parser.parse_args()
    try:
        if args.command == "probe":
            metadata = probe(args.source)
            validate_input(metadata)
            print(metadata.model_dump_json(indent=2))
        else:
            preview(args.source, args.destination)
            print("Synthetic diagnostic preview decoded; NOT an anonymized output")
    except (MediaError, OSError) as exc:
        print(
            str(exc) if isinstance(exc, MediaError) else "Local file unavailable", file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
