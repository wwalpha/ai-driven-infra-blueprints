#!/usr/bin/env python3
"""Properties Model command entrypoint; no persistent PYTHONPATH configuration."""

import argparse
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path[0] = str(Path(__file__).resolve().parents[1])

from utils.input_cache import input_scope
from utils.script_loader import module


@input_scope
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["aws-compare"]:
        return module("model/adapters/aws.py", "model.adapters.aws").main(argv[1:])
    if argv[:1] == ["import"]:
        return module("model/importing/cli.py", "model.importing.cli").main(argv[1:])
    if argv[:1] == ["import-coverage"]:
        return module("model/importing/coverage.py", "model.importing.coverage").main(
            argv[1:]
        )
    if argv[:1] == ["audit"]:
        return module("model/audit.py", "model.audit").main(argv[1:])
    if argv[:1] == ["observed"]:
        return module("model/adapters/observed.py", "model.adapters.observed").main(
            argv[1:]
        )
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "aws-compare",
        help="compare saved Model with AWS (requires explicit AWS authorization)",
    )
    commands.add_parser(
        "import", help="acquire/review/publish/recover one explicitly selected service"
    )
    commands.add_parser(
        "import-coverage", help="inspect all Mapping Import capabilities offline"
    )
    commands.add_parser(
        "observed",
        help="inspect offline CloudFormation identifier mappings before observation retrieval",
    )
    commands.add_parser(
        "audit", help="generate a standalone AWS audit without executing AWS"
    )
    read = commands.add_parser("read")
    read.add_argument("model", type=Path)
    trace = commands.add_parser("trace")
    trace.add_argument("model", type=Path)
    trace.add_argument("key")
    edit = commands.add_parser(
        "edit", help="validate and publish selected properties candidates under one Task"
    )
    edit.add_argument("model", type=Path, nargs="+")
    edit.add_argument(
        "--candidate", type=Path, required=True,
        help="external directory containing the repository-relative model hierarchy; not a single properties file",
    )
    edit.add_argument("--task-file", required=True)
    observed_pull = commands.add_parser(
        "pull-observed", help="capture inputs or save confirmed AWS pull identifiers offline"
    )
    observed_pull.add_argument("model", type=Path)
    observed_pull.add_argument("--snapshot", type=Path)
    observed_pull.add_argument("--observations", type=Path)
    observed_pull.add_argument("--task-file")
    review = commands.add_parser(
        "pull-review",
        help="build an offline AWS pull Review; never save Model",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            'Example evidence JSON:\n'
            '{\n'
            '  "desired.row.001-001.value": "iam.get_role | '
            'arn:aws:iam::123456789012:role/example | 2026-11-13T00:00:00Z | '
            'Role.Description=Example role description"\n'
            '}'
        ),
    )
    review.add_argument("model", type=Path)
    review.add_argument("--candidate", type=Path, required=True)
    review.add_argument("--task-file", required=True)
    review.add_argument(
        "--evidence", type=Path, required=True,
        help="JSON object with one nonblank citation string per changed Model key "
        "(API, resource identity, acquisition time, and non-secret result)",
    )
    allocate = commands.add_parser(
        "allocate", help="allocate Resource IDs in a complete external candidate"
    )
    allocate.add_argument("model", type=Path)
    allocate.add_argument("--candidate", type=Path, required=True)
    allocate.add_argument(
        "--resource", action="append", required=True,
        help="new Resource entry number (repeat in allocation order)",
    )
    allocate.add_argument(
        "--write-candidate", action="store_true",
        help="update external candidate files instead of only previewing",
    )
    render = commands.add_parser("render")
    render.add_argument("model", type=Path)
    for name in ("resource", "find"):
        command = commands.add_parser(name)
        command.add_argument("model", type=Path)
        command.add_argument("selector", nargs="+" if name == "resource" else None)
        if name == "resource":
            command.description = "Select by entry number, typed logicalId, cfn:<exact-Resources-key> or type:<unique-resource-type>."
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--compare", metavar="ENV", help="read Model and CloudFormation evidence in both environments")
            mode.add_argument("--resolve-references", action="store_true", help="include target identities for selected fields")
            projection = command.add_mutually_exclusive_group()
            projection.add_argument(
                "--identity-only", action="store_true",
                help="only resource identity and placement, excluding related resources",
            )
            projection.add_argument(
                "--property", action="append", dest="fields", metavar="NAME",
                help="formal path, unique short name or .Field for a direct property, repeatable",
            )
        else:
            command.add_argument(
                "--property", action="store_true", dest="property_search",
                help="match a formal or short property name, show identity and value (default 5 rows)",
            )
            command.add_argument("--limit", type=int, help="return a page of locations with total count")
            command.add_argument("--offset", type=int, default=0, help="skip matches with --limit")
    consumers = commands.add_parser(
        "template-users", help="list declared stack consumers of an in-repository template (relative or absolute)"
    )
    consumers.add_argument("template", type=Path)
    consumers.add_argument("--repository-root", type=Path, default=Path.cwd())
    incoming = commands.add_parser("incoming")
    incoming.add_argument("model", type=Path)
    incoming.add_argument("resource", nargs="+", metavar="FIXED_ID")
    incoming.add_argument(
        "--producer", action="append", nargs=2, default=[], metavar=("MODEL", "FIXED_ID"),
        help="include a fixed Resource ID from another service in the same target",
    )
    listing = commands.add_parser("list")
    listing.add_argument("--repository-root", type=Path, default=Path.cwd())
    indexing = commands.add_parser(
        "index",
        help="rebuild derived ownership/reference metadata offline; never deploy",
    )
    indexing.add_argument("--repository-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    return module("model/cli_runtime.py", "model.cli_runtime").execute(args)


if __name__ == "__main__" and not __package__:
    raise SystemExit(main())
