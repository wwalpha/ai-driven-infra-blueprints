"""Read the text format emitted by model.audit_runtime.report."""

import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from test_report.contracts import (
    STATUSES,
    AuditResult,
    Counts,
    Detail,
    ImportFailure,
    Log,
    Metadata,
    Summary,
)

_SEPARATOR = "--------------------------------"
_EMPTY_AUDIT = "[ERROR] No selected desired attributes"
_METADATA = (
    "Executed",
    "Environment",
    "Alias",
    "Service",
    "Region",
    "Account",
    "Design SHA256",
)
_DETAIL_FIELDS = {
    "  Design: ": "design",
    "  AWS:    ": "aws",
    "  Reason: ": "reason",
    "  Diff paths: ": "diff_paths",
    "  AWS failure: ": "aws_failure",
    "  Verification: ": "verification",
}
_DETAIL_START = re.compile(r"^\[([A-Z]+)\] (.*)$")


def _metadata(lines: list[str], source_file: str) -> tuple[Metadata, list[str]]:
    values: dict[str, str] = {}
    errors = []
    for line in lines:
        if not line or line == _SEPARATOR or line.startswith("["):
            break
        label, sep, value = line.partition(": ")
        if not sep or label not in _METADATA:
            errors.append("unexpected metadata field")
        elif label in values:
            values[label] = ""
            errors.append(f"duplicate metadata: {label}")
        else:
            values[label] = value if value.strip() else ""
    missing = [label for label in _METADATA if not values.get(label, "").strip()]
    if missing:
        errors.append("missing metadata: " + ", ".join(missing))
    executed = values.get("Executed", "")
    executed_at = None
    if executed:
        try:
            executed_at = datetime.fromisoformat(
                executed.removesuffix("Z") + "+00:00"
                if executed.endswith("Z")
                else executed
            )
            if executed_at.utcoffset() is None:
                raise ValueError
        except ValueError:
            executed_at = None
            errors.append(
                "invalid Executed timestamp (expected ISO 8601 with time zone)"
            )
    return Metadata(
        source_file=source_file,
        executed=executed,
        executed_at=executed_at,
        environment=values.get("Environment", ""),
        alias=values.get("Alias", ""),
        service=values.get("Service", ""),
        region=values.get("Region", ""),
        account=values.get("Account", ""),
        design_sha256=values.get("Design SHA256", ""),
    ), errors


def _summary(lines: list[str]) -> Summary:
    values = []
    for line, label in zip(lines[:5], ("Total", *STATUSES), strict=True):
        prefix = f"{label}: "
        if not line.startswith(prefix) or not re.fullmatch(
            r"[0-9]+", line[len(prefix) :]
        ):
            raise ValueError(f"missing or invalid Summary {label}")
        values.append(int(line[len(prefix) :]))
    result = lines[5].removeprefix("Result: ")
    if lines[5] != f"Result: {result}" or result not in ("PASS", "FAIL"):
        raise ValueError("missing or invalid Summary Result")
    counts = Counts(*values[1:])
    if values[0] != counts.total:
        raise ValueError("Summary Total does not match status counts")
    return Summary(counts, AuditResult(result))


def _detail(lines: list[str], source_line: int) -> Detail:
    first = _DETAIL_START.fullmatch(lines[0])
    if first is None:
        raise ValueError(f"line {source_line}: malformed detail header")
    status, header = first.groups()
    if status not in STATUSES:
        raise ValueError(f"line {source_line}: invalid detail status")
    labels: dict[str, list[str]] = {}
    field = ""
    header_lines = [header]
    for line in lines[1:]:
        prefix = next(
            (prefix for prefix in _DETAIL_FIELDS if line.startswith(prefix)), None
        )
        if prefix is not None:
            field = _DETAIL_FIELDS[prefix]
            if field in labels and field != "verification":
                raise ValueError(f"line {source_line}: duplicate detail field {field}")
            labels.setdefault(field, []).append(line[len(prefix) :])
        elif not field:
            header_lines.append(line)
        elif field in {"reason", "verification", "diff_paths", "aws_failure"}:
            labels[field][-1] += "\n" + line
        else:
            raise ValueError(f"line {source_line}: unexpected text after {field}")

    kind, first_separator, rest = "\n".join(header_lines).partition(" | ")
    name, last_separator, attribute = rest.rpartition(" | ")
    if (
        not first_separator
        or not last_separator
        or not kind
        or not attribute
        or not name
    ):
        raise ValueError(f"line {source_line}: malformed resource or attribute")
    if "design" not in labels or (status != "INFO" and "aws" not in labels):
        raise ValueError(f"line {source_line}: missing Design or AWS value")
    verification = tuple(labels.get("verification", ()))
    if status == "INFO" and ("NOT_VERIFIABLE" not in verification or "aws" in labels):
        raise ValueError(f"line {source_line}: invalid INFO verification")
    if status != "OK" and "reason" not in labels:
        raise ValueError(f"line {source_line}: missing Reason")
    for value_field in ("design", "aws"):
        if value_field in labels:
            try:
                json.loads(labels[value_field][0])
            except (ValueError, RecursionError):
                raise ValueError(
                    f"line {source_line}: invalid {value_field} value"
                ) from None
    return Detail(
        source_line,
        status,
        kind,
        name,
        attribute,
        design=labels.get("design", [None])[0],
        aws=labels.get("aws", [None])[0],
        reason=labels.get("reason", [None])[0],
        diff_paths=labels.get("diff_paths", [None])[0],
        aws_failure=labels.get("aws_failure", [None])[0],
        verification=verification,
    )


def _details(lines: list[str], start_line: int) -> tuple[Detail, ...]:
    if lines == [_EMPTY_AUDIT, ""]:
        return (
            Detail(start_line, "ERROR", reason=_EMPTY_AUDIT.removeprefix("[ERROR] ")),
        )
    if len(lines) < 3 or lines[-2:] != ["", ""]:
        raise ValueError("missing or truncated detail records")
    details = []
    start = 0
    for index, line in enumerate(lines[:-2]):
        if (
            index
            and not lines[index - 1]
            and " | " in line
            and _DETAIL_START.match(line)
        ):
            details.append(_detail(lines[start : index - 1], start_line + start))
            start = index
    details.append(_detail(lines[start:-2], start_line + start))
    return tuple(details)


def parse(path: Path, root: Path) -> Log | ImportFailure:
    source = path.relative_to(root).as_posix()
    try:
        data = path.read_bytes()
    except OSError as error:
        return ImportFailure(Metadata(source), None, f"log read failed: {error}")
    digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        prefix = data[: error.start].decode("utf-8")
        metadata, _ = _metadata(prefix.replace("\r\n", "\n").split("\n")[:-1], source)
        return ImportFailure(
            metadata, digest, f"invalid UTF-8 at byte {error.start + 1}"
        )

    lines = text.replace("\r\n", "\n").split("\n")
    metadata, errors = _metadata(lines, source)
    if errors:
        return ImportFailure(metadata, digest, "; ".join(errors))
    try:
        separator = lines.index(_SEPARATOR)
        if lines[separator - 1] or separator != len(_METADATA) + 1:
            raise ValueError("malformed metadata or Summary boundary")
        if len(lines) < separator + 9 or lines[separator + 7]:
            raise ValueError("missing or truncated Summary")
        summary = _summary(lines[separator + 1 : separator + 7])
        details = _details(lines[separator + 8 :], separator + 9)
        observed = Counter(detail.status for detail in details)
        if (
            tuple(observed[status] for status in STATUSES)
            != summary.counts.values()[1:]
        ):
            raise ValueError("Summary status counts do not match detail records")
    except ValueError as error:
        message = "missing Summary separator" if _SEPARATOR not in lines else str(error)
        return ImportFailure(metadata, digest, message)
    return Log(metadata, digest, summary, details)
