"""Verify the audit text and Excel file contracts offline."""

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from openpyxl import Workbook, load_workbook
from support.pytest_cli import run
from support.test_report_fixtures import write_log
from test_report import excel
from test_report.contracts import AuditResult, ImportFailure, Log, Target
from test_report.discovery import discover
from test_report.parser import parse
from test_report.report import collect
from utils import file_operations

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


_GENERATED = datetime(2026, 12, 3, tzinfo=timezone.utc)


def test_parser_preserves_runtime_inventory(tmp_path):
    records = [
        {
            "resource": "vpc",
            "propertiesKey": "EC2.VPC.Name",
            "status": "match",
            "designValue": {"値": [0, True]},
            "awsValue": {"値": [0, True]},
        },
        {
            "resource": "secret",
            "propertiesKey": "SecretsManager.Secret.SecretString",
            "status": "difference",
            "designValue": "hidden",
            "awsValue": "different",
        },
        {
            "resource": "vpc",
            "propertiesKey": "EC2.VPC.Id",
            "status": "pending_identifier",
        },
        {"resource": "vpc", "resourceType": "EC2.VPC", "status": "resource_missing"},
        {
            "resource": "lake",
            "resourceType": "LakeFormation.Resource",
            "status": "resource_missing",
        },
        {
            "resource": "vpc",
            "propertiesKey": "EC2.VPC.CidrBlock",
            "status": "acquisition_failed",
            "reason": "Check credentials\nthen retry\n\n[ERROR] AccessDenied",
            "failureCategory": "AUTHORIZATION",
            "classificationSource": "sdk",
        },
        {
            "resource": "job",
            "propertiesKey": "Glue.Job.ComputeEnvironment",
            "status": "excluded",
            "compatibility": True,
        },
    ]
    path = write_log(
        tmp_path,
        "arbitrary/log/archive.log",
        name="VPC | east",
        account="unverified",
        records=records,
    )
    log = parse(path, tmp_path)
    assert isinstance(log, Log)
    assert log.metadata.target == Target("dev", "cde")
    assert (log.metadata.executed, log.metadata.service, log.metadata.region) == (
        "2026-12-03T09:00:00+09:00",
        "vpc",
        "ap-northeast-1",
    )
    assert log.metadata.account == "unverified"
    assert log.metadata.design_sha256 == "a" * 64
    assert log.metadata.source_file == "arbitrary/log/archive.log"
    assert log.summary.result is AuditResult.FAIL
    assert log.summary.counts.values() == (7, 1, 3, 2, 1)
    ok, secret, pending, missing, lake, denied, info = log.details
    assert (ok.resource_type, ok.resource_name, ok.attribute, ok.status) == (
        "EC2.VPC",
        "VPC | east",
        "Name",
        "OK",
    )
    assert ok.design == ok.aws == '{"値": [0, true]}'
    assert secret.resource_name == "（名前未設定）"
    assert secret.design == secret.aws == '"[REDACTED]"'
    assert secret.diff_paths == "$ (redacted values differ)"
    assert (pending.design, pending.aws) == ('"PENDING_DEPLOY"', "null")
    assert (missing.attribute, missing.status, lake.status) == (
        "(resource) (resource missing)",
        "NG",
        "ERROR",
    )
    assert denied.reason == "Check credentials\nthen retry\n\n[ERROR] AccessDenied"
    assert denied.aws_failure == "AUTHORIZATION (sdk)"
    assert info.design == "null" and info.aws is None
    assert info.verification == (
        "NOT_VERIFIABLE",
        "compatibility based on CompatibleComputeEnvironments; creation request not verified",
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert all(
        lines[item.source_line - 1].startswith(f"[{item.status}]")
        for item in log.details
    )

    empty = parse(write_log(tmp_path, "empty-audit.log", records=[]), tmp_path)
    assert isinstance(empty, Log)
    assert empty.summary.counts.values() == (1, 0, 0, 1, 0)
    (detail,) = empty.details
    assert (detail.status, detail.reason) == ("ERROR", "No selected desired attributes")
    assert detail.design is detail.aws is None


@pytest.mark.parametrize(
    ("before", "after", "error"),
    [
        (b"Region: ap-northeast-1\n", b"", "missing metadata: Region"),
        (b"2026-12-03T09:00:00+09:00", b"invalid", "invalid Executed"),
        (
            b"--------------------------------",
            b"--------",
            "unexpected metadata|Summary",
        ),
        (b"Total: 1", b"Total: 2", "Total does not match"),
        (b"OK: 1\nNG: 0", b"OK: 0\nNG: 1", "status counts do not match"),
        (b"[OK]", b"[OTHER]", "invalid detail status"),
        (b"Result: PASS", b"Result: UNKNOWN", "invalid Summary Result"),
        (b'  AWS:    "expected"\n\n', b"  AWS:", "truncated detail"),
        (b'  AWS:    "expected"\n\n', b"\n", "missing Design or AWS"),
        (b"expected", b"\xff", "invalid UTF-8"),
    ],
)
def test_parser_rejects_invalid_and_recovers_target(tmp_path, before, after, error):
    path = write_log(tmp_path, "input.log")
    old = path.read_bytes()
    path.write_bytes(old.replace(before, after, 1))
    failure = parse(path, tmp_path)
    assert isinstance(failure, ImportFailure)
    assert failure.metadata.target == Target("dev", "cde")
    assert re.search(error, failure.error)


def test_summary_result_is_retained_as_logged(tmp_path):
    path = write_log(tmp_path, "input.log")
    path.write_bytes(path.read_bytes().replace(b"Result: PASS", b"Result: FAIL"))
    log = parse(path, tmp_path)
    assert isinstance(log, Log)
    assert (log.summary.result, log.summary.counts.ok) == (AuditResult.FAIL, 1)


def test_latest_and_conflict_are_scoped_by_audit_target(tmp_path):
    write_log(tmp_path, "archive/old.log", executed="2026-12-01T08:00:00+09:00")
    current = write_log(tmp_path, "current.log", status="difference")
    (tmp_path / "copy.log").write_bytes(current.read_bytes().replace(b"\n", b"\r\n"))
    write_log(tmp_path, "conflict.log", executed="2026-12-03T00:00:00+00:00")
    write_log(tmp_path, "other-region.log", region="us-west-2")
    write_log(tmp_path, "other-account.log", account="unverified")
    write_log(tmp_path, "non-cde.log", alias="non-cde")
    write_log(tmp_path, "prod.log", environment="prod")
    broken = write_log(
        tmp_path,
        "new-invalid.log",
        region="us-west-2",
        executed="2026-12-04T00:00:00+00:00",
    )
    broken.write_bytes(broken.read_bytes().split(b"[OK]")[0])
    (tmp_path / "unknown.log").write_text("not an audit", encoding="utf-8")
    result = collect(parse(path, tmp_path) for path in discover(tmp_path))

    assert (result.valid_logs, result.invalid_logs, result.duplicates) == (5, 4, 1)
    assert [failure.metadata.source_file for failure in result.failures] == [
        "unknown.log"
    ]
    cde, non_cde, prod = result.reports
    assert [report.target for report in result.reports] == [
        Target("dev", "cde"),
        Target("dev", "non-cde"),
        Target("prod", "cde"),
    ]
    assert cde.incomplete and cde.counts.values() == (1, 1, 0, 0, 0)
    assert non_cde.counts.total == prod.counts.total == 1
    assert [row.metadata.account for row in cde.entries if row.summary] == [
        "unverified"
    ]
    assert sum("conflicting logs" in entry.error for entry in cde.entries) == 2
    (service,) = cde.services
    assert service.counts == cde.counts and len(service.logs) == 5
    assert {log.metadata.source_file for log in service.logs} >= {
        "archive/old.log",
        "copy.log",
    }


def test_partial_invalid_keeps_known_targets_incomplete(tmp_path):
    write_log(tmp_path, "known.log")
    write_log(tmp_path, "other.log", region="us-west-2")
    partial = write_log(tmp_path, "partial.log")
    partial.write_bytes(
        partial.read_bytes()
        .replace(b"Account: 001234567890\n", b"")
        .replace(b"Executed: 2026-12-03T09:00:00+09:00", b"Executed: unknown")
    )
    (report,) = collect(parse(path, tmp_path) for path in discover(tmp_path)).reports
    assert report.incomplete and report.counts.total == 1
    assert [entry.metadata.region for entry in report.entries if entry.summary] == [
        "us-west-2"
    ]


def test_excel_constraints_and_bidirectional_links(tmp_path):
    long_service = "long-service-" * 4
    for index, name in enumerate(
        ("Summary", "sUMMARY", "slash/name", "slash:name", long_service, "a'b")
    ):
        write_log(tmp_path, f"{index}.log", service=name)
    write_log(
        tmp_path,
        "text.log",
        service="=1+1",
        account="000123",
        name="=SUM(1,2)",
        records=[
            {
                "resource": "vpc",
                "propertiesKey": "EC2.VPC.Id",
                "status": "acquisition_failed",
                "reason": "=a\x01" + "𠮷" * 20_000,
                "designValue": "#REF!",
                "awsValue": "+command",
            }
        ],
    )
    (report,) = collect(parse(path, tmp_path) for path in discover(tmp_path)).reports
    output = excel.destination(tmp_path, report.target)
    excel.save(report, output, _GENERATED)
    workbook = load_workbook(output)
    try:
        summary = workbook["Summary"]
        assert workbook.sheetnames[0] == "Summary"
        assert len({name.casefold() for name in workbook.sheetnames}) == 8
        assert all(len(name.encode("utf-16-le")) <= 62 for name in workbook.sheetnames)
        assert workbook.sheetnames[-1].casefold() != "summary"
        assert {"slash_name", "slash_name~2"} <= set(workbook.sheetnames)
        assert summary["B10"].value == "=1+1" and summary["B10"].data_type == "s"
        assert summary["C10"].value == "FAIL" and summary["M10"].value == "VALID"
        assert summary["C10"].fill.fgColor.rgb[-6:] == "FCE4D6"
        assert [cell.value for cell in summary[9]][11:] == [
            "Source File",
            "Import Status",
            "Import Error",
        ]
        assert all(
            cell.fill.patternType == "solid" and cell.fill.fgColor.rgb[-6:] == "EAF2F8"
            for cell in summary["A"][0:6]
        )
        assert summary["B4"].fill.patternType is None
        for address in ("A1", "B4", "A5", "F6"):
            cell = summary[address]
            assert cell.font.color.type == "theme" and cell.font.color.theme == 1
            assert cell.border.bottom.style == "thin"
        assert (
            summary["A1"].font.bold
            and summary["A1"].font.size > summary["A4"].font.size
        )
        assert all(cell.fill.patternType is None for cell in summary[summary.max_row])
        assert summary["K10"].value == "000123"
        assert summary["B11"].hyperlink.location == "'a''b'!A1"
        sheet = workbook["=1+1"]
        for report_sheet in (summary, sheet):
            assert all(
                cell.fill.patternType == "solid" and cell.fill.fgColor.rgb[-6:] == "EAF2F8"
                for cell in report_sheet["B5:F5"][0]
            )
            assert all(
                cell.fill.patternType is None for cell in report_sheet["B6:F6"][0]
            )
            assert all(
                cell.fill.patternType == "solid"
                and cell.fill.fgColor.rgb[-6:] == "243746"
                and cell.font.color.rgb[-6:] == "FFFFFF"
                for cell in report_sheet[9]
            )
        assert sheet["C10"].value == "=SUM(1,2)" and sheet["C10"].data_type == "s"
        assert (sheet["E10"].value, sheet["F10"].value) == ('"#REF!"', '"+command"')
        assert sheet["G10"].value == "ERROR" and sheet["G10"].fill.patternType is None
        assert [cell.value for cell in sheet[9]][14:] == ["Source File", "Source Line"]
        reason = sheet["H10"]
        assert reason.data_type == "s" and reason.alignment.wrap_text
        assert reason.value.startswith("=a\\u0001")
        assert reason.value.endswith("[truncated]")
        assert len(reason.value.encode("utf-16-le")) <= 65_534
        assert (sheet["O10"].value, sheet["P10"].value) == ("text.log", 17)
        assert sheet["A1"].hyperlink.location == "'Summary'!A1"
        assert sheet.freeze_panes == "A10" and sheet.auto_filter.ref == "A9:P10"
    finally:
        workbook.close()


def test_save_preserves_existing_on_publish_and_limit_failures(tmp_path, monkeypatch):
    path = write_log(tmp_path, "input.log")
    (report,) = collect([parse(path, tmp_path)]).reports
    output = excel.destination(tmp_path, report.target)
    excel.save(report, output, _GENERATED)
    before = output.read_bytes()

    with monkeypatch.context() as patch:
        patch.setattr(excel, "_MAX_ROWS", 10)
        with pytest.raises(ValueError, match="row limit"):
            excel.save(report, output, _GENERATED)
        assert output.read_bytes() == before
    with monkeypatch.context() as patch:
        patch.setattr(excel, "_MAX_ROWS", 11)
        two = write_log(
            tmp_path,
            "older.log",
            executed="2026-11-01T00:00:00+00:00",
            records=[
                {"resource": "vpc", "resourceType": "EC2.VPC", "status": "match"},
                {"resource": "vpc", "propertiesKey": "EC2.VPC.Id", "status": "match"},
            ],
        )
        (with_history,) = collect([parse(path, tmp_path), parse(two, tmp_path)]).reports
        with pytest.raises(ValueError, match="service.*row limit"):
            excel.save(with_history, output, _GENERATED)
        assert output.read_bytes() == before

    replace = Mock(side_effect=PermissionError("simulated save failure"))
    monkeypatch.setattr(file_operations.os, "replace", replace)
    with pytest.raises(PermissionError, match="simulated"):
        excel.save(report, output, _GENERATED)
    assert output.read_bytes() == before
    assert not list(tmp_path.glob(".test-report-*"))


def test_filename_mapping_and_foreign_file_protection(tmp_path):
    targets = [
        Target("a_b", "c"),
        Target("a", "b_c"),
        Target("A", "b-c"),
        Target("a", "b-c"),
    ]
    assert (
        len({excel.destination(tmp_path, target).name.casefold() for target in targets})
        == 4
    )
    source = write_log(tmp_path, "input.log")
    (report,) = collect([parse(source, tmp_path)]).reports
    output = excel.destination(tmp_path, report.target)
    unrelated = Workbook()
    unrelated.save(output)
    unrelated.close()
    original = output.read_bytes()
    with pytest.raises(ValueError, match="existing file belongs"):
        excel.save(report, output, _GENERATED)
    assert output.read_bytes() == original


if __name__ == "__main__":
    raise SystemExit(run(__file__))
