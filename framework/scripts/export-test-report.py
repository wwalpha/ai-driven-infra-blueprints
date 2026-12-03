"""Export existing Model Test audit logs to Excel."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from test_report.discovery import discover
from test_report.excel import destination, save
from test_report.parser import parse
from test_report.report import collect


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir", required=True, type=Path, help="audit log folder"
    )
    parser.add_argument(
        "--output-dir", required=True, type=Path, help="workbook output folder"
    )
    args = parser.parse_args(argv)
    try:
        logs = discover(args.input_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if not logs:
        parser.error(f"no .log files found in {args.input_dir}")
    if args.output_dir.exists() and not args.output_dir.is_dir():
        parser.error(f"output path is not a directory: {args.output_dir}")

    collection = collect(parse(path, args.input_dir) for path in logs)
    for failure in collection.failures:
        print(f"{failure.metadata.source_file}: {failure.error}", file=sys.stderr)

    generated = datetime.now().astimezone()
    saved = 0
    for report in collection.reports:
        path = destination(args.output_dir, report.target)
        try:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            save(report, path, generated)
        except (OSError, ValueError) as error:
            print(f"{path}: {error}", file=sys.stderr)
        else:
            print(path)
            saved += 1

    print(
        f"Logs found: {len(logs)}, valid: {collection.valid_logs}, "
        f"invalid: {collection.invalid_logs}, duplicates: {collection.duplicates}, "
        f"workbooks generated: {saved}"
    )
    return int(bool(collection.invalid_logs or saved != len(collection.reports)))


if __name__ == "__main__":
    raise SystemExit(main())
