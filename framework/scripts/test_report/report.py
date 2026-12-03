"""Select current audit results and preserve per-service execution history."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from test_report.contracts import (
    AuditTarget,
    Collection,
    Counts,
    ImportFailure,
    Log,
    Metadata,
    Report,
    ServiceReport,
    SummaryEntry,
    Target,
)


def _conflicts(logs: list[Log | ImportFailure]) -> dict[str, str]:
    runs: defaultdict[tuple[AuditTarget, datetime], list[str]] = defaultdict(list)
    for log in logs:
        meta = log.metadata
        if meta.audit_target is not None and meta.executed_at is not None:
            runs[meta.audit_target, meta.executed_at].append(meta.source_file)
    return {
        source: "conflicting logs for the same audit target and Executed: "
        + ", ".join(other for other in sources if other != source)
        for sources in runs.values()
        if len(sources) > 1
        for source in sources
    }


def _blocks(failure: Metadata, candidate: Metadata) -> bool:
    # A missing identity field or time can leave the latest execution indeterminate.
    known_fields_match = (
        (not failure.service or failure.service == candidate.service)
        and (not failure.region or failure.region == candidate.region)
        and (not failure.account or failure.account == candidate.account)
    )
    return known_fields_match and (
        failure.executed_at is None
        or candidate.executed_at is None
        or failure.executed_at >= candidate.executed_at
    )


def _audit_total(entries: Iterable[SummaryEntry]) -> Counts:
    counts = [entry.summary.counts for entry in entries if entry.summary is not None]
    return Counts(
        sum(count.ok for count in counts),
        sum(count.ng for count in counts),
        sum(count.error for count in counts),
        sum(count.info for count in counts),
    )


def _target_report(target: Target, logs: list[Log | ImportFailure]) -> Report:
    conflicts = _conflicts(logs)
    latest: dict[AuditTarget, Log] = {}
    histories: defaultdict[str, list[Log]] = defaultdict(list)
    failures = []
    for log in logs:
        meta = log.metadata
        audit_target = meta.audit_target
        conflict = conflicts.get(meta.source_file, "")
        if isinstance(log, ImportFailure):
            error = f"{log.error}; {conflict}" if conflict else log.error
            failures.append(SummaryEntry(meta, error=error))
            continue
        histories[meta.service].append(log)
        if conflict:
            failures.append(SummaryEntry(meta, error=conflict))
        elif audit_target is not None:
            previous = latest.get(audit_target)
            if previous is None or _blocks(meta, previous.metadata):
                latest[audit_target] = log

    current = [
        SummaryEntry(log.metadata, log.summary)
        for log in latest.values()
        if not any(_blocks(failure.metadata, log.metadata) for failure in failures)
    ]
    names = histories.keys() | {
        entry.metadata.service for entry in failures if entry.metadata.service
    }
    services = tuple(
        ServiceReport(
            service,
            _audit_total(
                entry for entry in current if entry.metadata.service == service
            ),
            tuple(histories[service]),
            any(failure.metadata.service in ("", service) for failure in failures),
        )
        for service in sorted(names, key=lambda name: (name.casefold(), name))
    )
    entries = sorted(
        current + failures,
        key=lambda entry: (
            entry.metadata.service.casefold(),
            entry.metadata.service,
            entry.metadata.region,
            entry.metadata.account,
            entry.metadata.source_file,
        ),
    )
    return Report(
        target, _audit_total(current), tuple(entries), services, bool(failures)
    )


def collect(logs: Iterable[Log | ImportFailure]) -> Collection:
    groups: defaultdict[Target, list[Log | ImportFailure]] = defaultdict(list)
    seen: set[str] = set()
    unassigned = []
    duplicates = 0
    unique_count = 0
    for log in logs:
        if log.digest is not None:
            if log.digest in seen:
                duplicates += 1
                continue
            seen.add(log.digest)
        unique_count += 1
        target = log.metadata.target
        if target is not None:
            groups[target].append(log)
        elif isinstance(log, ImportFailure):
            unassigned.append(log)
    reports = tuple(_target_report(target, groups[target]) for target in sorted(groups))
    invalid = len(unassigned) + sum(
        bool(entry.error) for report in reports for entry in report.entries
    )
    return Collection(
        reports, tuple(unassigned), duplicates, unique_count - invalid, invalid
    )
