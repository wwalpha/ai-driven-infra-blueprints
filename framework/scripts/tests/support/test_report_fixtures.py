"""Synthetic log files rendered by the production formatter without running an audit."""

from datetime import datetime
from pathlib import Path

from model.audit_runtime import report


def write_log(
    root: Path,
    source: str,
    *,
    environment: str = "dev",
    alias: str = "cde",
    service: str = "vpc",
    region: str = "ap-northeast-1",
    account: str = "001234567890",
    executed: str = "2026-12-03T09:00:00+09:00",
    status: str = "match",
    records: list[dict[str, object]] | None = None,
    name: str = "example-vpc",
) -> Path:
    snapshot = {
        "target": {"environment": environment, "directory": alias, "awsRegion": region},
        "service": service,
        "modelHash": "a" * 64,
        "names": {"vpc": name},
    }
    if records is None:
        records = [
            {
                "resource": "vpc",
                "propertiesKey": "EC2.VPC.Name",
                "status": status,
                "designValue": "expected",
                "awsValue": "different" if status == "difference" else "expected",
            }
        ]
    content, _ = report(
        snapshot, None, account, records, datetime.fromisoformat(executed)
    )
    path = root / source
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path
