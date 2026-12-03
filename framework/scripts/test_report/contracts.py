"""Data exchanged by the audit log reader and Excel exporter."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

STATUSES = ("OK", "NG", "ERROR", "INFO")


class AuditResult(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"


class ImportStatus(str, Enum):
    VALID = "VALID"
    INVALID = "INVALID"


@dataclass(frozen=True, order=True)
class Target:
    environment: str
    alias: str


@dataclass(frozen=True, order=True)
class AuditTarget:
    service: str
    region: str
    account: str


@dataclass(frozen=True)
class Metadata:
    source_file: str
    executed: str = ""
    executed_at: datetime | None = None
    environment: str = ""
    alias: str = ""
    service: str = ""
    region: str = ""
    account: str = ""
    design_sha256: str = ""

    @property
    def target(self) -> Target | None:
        if self.environment and self.alias:
            return Target(self.environment, self.alias)
        return None

    @property
    def audit_target(self) -> AuditTarget | None:
        if self.service and self.region and self.account:
            return AuditTarget(self.service, self.region, self.account)
        return None


@dataclass(frozen=True)
class Counts:
    ok: int = 0
    ng: int = 0
    error: int = 0
    info: int = 0

    @property
    def total(self) -> int:
        return self.ok + self.ng + self.error + self.info

    def values(self) -> tuple[int, int, int, int, int]:
        return self.total, self.ok, self.ng, self.error, self.info


@dataclass(frozen=True)
class Summary:
    counts: Counts
    result: AuditResult


@dataclass(frozen=True)
class Detail:
    source_line: int
    status: str
    resource_type: str = ""
    resource_name: str = ""
    attribute: str = ""
    design: str | None = None
    aws: str | None = None
    reason: str | None = None
    diff_paths: str | None = None
    aws_failure: str | None = None
    verification: tuple[str, ...] = ()


@dataclass(frozen=True)
class Log:
    metadata: Metadata
    digest: str
    summary: Summary
    details: tuple[Detail, ...]


@dataclass(frozen=True)
class ImportFailure:
    metadata: Metadata
    digest: str | None
    error: str


@dataclass(frozen=True)
class SummaryEntry:
    metadata: Metadata
    summary: Summary | None = None
    error: str = ""

    @property
    def import_status(self) -> ImportStatus:
        return ImportStatus.INVALID if self.error else ImportStatus.VALID


@dataclass(frozen=True)
class ServiceReport:
    service: str
    counts: Counts
    logs: tuple[Log, ...]
    incomplete: bool


@dataclass(frozen=True)
class Report:
    target: Target
    counts: Counts
    entries: tuple[SummaryEntry, ...]
    services: tuple[ServiceReport, ...]
    incomplete: bool


@dataclass(frozen=True)
class Collection:
    reports: tuple[Report, ...]
    failures: tuple[ImportFailure, ...]
    duplicates: int
    valid_logs: int
    invalid_logs: int
