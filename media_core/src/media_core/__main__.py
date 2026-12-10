import argparse
import json
import sys
from pathlib import Path

from .probe import MediaError, preview, probe, validate_file, validate_input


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
    p = sub.add_parser("validate")
    p.add_argument("source", type=Path)
    p.add_argument("--original-filename")
    p = sub.add_parser("detect")
    p.add_argument("source", type=Path)
    p.add_argument("--overlay", type=Path)
    p.add_argument("--synthetic-fixture", action="store_true", required=True)
    p = sub.add_parser("process")
    p.add_argument("source", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("--synthetic-fixture", action="store_true", required=True)
    args = parser.parse_args()
    try:
        if args.command == "probe":
            metadata = probe(args.source)
            validate_input(metadata)
            print(metadata.model_dump_json(indent=2))
        elif args.command == "validate":
            metadata = validate_file(args.source, args.original_filename or args.source.name)
            print(metadata.model_dump_json(indent=2))
        elif args.command == "detect":
            from .detectors import detect_fixture

            print(json.dumps(detect_fixture(args.source, args.overlay), indent=2))
        elif args.command == "process":
            from uuid import uuid4

            from .models import ProcessingRequest
            from .pipeline import OfflineMediaProcessor

            result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
                ProcessingRequest(job_id=uuid4(), source=args.source, output_dir=args.output_dir)
            )
            print(result.model_dump_json(indent=2, exclude={"output_path"}))
            return 0 if result.status == "IN_REVIEW" else 1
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
