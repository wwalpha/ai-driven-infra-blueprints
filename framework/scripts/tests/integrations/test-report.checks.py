"""Exercise the public export CLI in an offline directory with synthetic runtime logs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import subprocess
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from support.it_case_receipt import it_case
from support.test_report_fixtures import write_log

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


@it_case
def check_export_groups_current_results_and_history():
    cli = Path(__file__).resolve().parents[2] / "export-test-report.py"
    with TemporaryDirectory(prefix="test-report-cli-") as directory:
        root = Path(directory)
        source, destination = root / "input", root / "output"
        write_log(
            source,
            "any-folder/archive/vpc.20261201.log",
            executed="2026-12-01T08:00:00+09:00",
        )
        current = write_log(source, "misleading/alias/iam.log", status="difference")
        write_log(source, "west.log", region="us-west-2", status="acquisition_failed")
        write_log(source, "iam.log", service="iam")
        write_log(source, "non-cde.log", alias="non-cde", service="iam")
        write_log(source, "prod.log", environment="prod", service="kms", records=[])
        (source / "z-duplicate.log").write_bytes(current.read_bytes())
        broken = write_log(
            source,
            "incomplete.log",
            environment="prod",
            service="kms",
            executed="2026-12-03T10:00:00+09:00",
            records=[],
        )
        broken.write_bytes(broken.read_bytes().split(b"[ERROR]")[0])
        (source / "unknown.log").write_text("unidentified log\n", encoding="utf-8")
        if sys.platform != "win32":
            (source / "symlink.log").symlink_to(current)
            (source / "symlink-directory").symlink_to(
                current.parent, target_is_directory=True
            )
        before = {path: path.read_bytes() for path in source.rglob("*.log")}
        destination.mkdir()
        unrelated = destination / "unrelated.xlsx"
        unrelated.write_bytes(b"unrelated workbook placeholder")

        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(cli),
                "--input-dir",
                str(source),
                "--output-dir",
                str(destination),
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == 1, (result.stdout, result.stderr)
        assert (
            "Logs found: 9, valid: 6, invalid: 2, duplicates: 1, workbooks generated: 3"
            in result.stdout
        )
        assert "unknown.log: " in result.stderr
        assert {path.name for path in destination.iterdir()} == {
            "dev_cde.xlsx",
            "dev_non-cde.xlsx",
            "prod_cde.xlsx",
            unrelated.name,
        }
        assert unrelated.read_bytes() == b"unrelated workbook placeholder"
        assert {path: path.read_bytes() for path in source.rglob("*.log")} == before

        workbook = load_workbook(destination / "dev_cde.xlsx")
        try:
            assert workbook.sheetnames == ["Summary", "iam", "vpc"]
            summary = workbook["Summary"]
            assert list(summary.values)[5][:6] == ("Counts", 3, 1, 1, 1, 0)
            assert summary["B12"].value == "vpc"
            assert summary["B12"].hyperlink.location == "'vpc'!A1"
            assert (summary["C11"].value, summary["K11"].value) == (
                "FAIL",
                "001234567890",
            )
            assert (summary["J11"].value, summary["J12"].value) == (
                "ap-northeast-1",
                "us-west-2",
            )
            assert summary["C10"].value == "PASS"
            assert summary["C10"].fill.fgColor.rgb[-6:] == "E2EFDA"
            assert summary["L11"].value == "misleading/alias/iam.log"
            assert [summary.cell(13, column).value for column in range(4, 9)] == [
                3,
                1,
                1,
                1,
                0,
            ]
            vpc = workbook["vpc"]
            assert (vpc["B6"].value, vpc["B7"].value) == (2, 3)
            assert vpc["A1"].hyperlink.location == "'Summary'!A1"
            assert [vpc.cell(row, 7).value for row in range(10, 13)] == [
                "OK",
                "NG",
                "ERROR",
            ]
            assert all(
                vpc.cell(row, 7).fill.patternType is None for row in range(10, 13)
            )
            assert vpc["O10"].value == "any-folder/archive/vpc.20261201.log"
            assert summary.auto_filter.ref == "A9:N12"
        finally:
            workbook.close()

        workbook = load_workbook(destination / "dev_non-cde.xlsx")
        try:
            assert workbook.sheetnames == ["Summary", "iam"]
            assert workbook["Summary"]["B2"].value == "non-cde"
            assert (workbook["iam"]["B6"].value, workbook["iam"]["B7"].value) == (1, 1)
        finally:
            workbook.close()

        workbook = load_workbook(destination / "prod_cde.xlsx")
        try:
            assert workbook.sheetnames == ["Summary", "kms"]
            summary = workbook["Summary"]
            assert summary["B1"].value == "prod"
            assert summary["M10"].value == "INVALID"
            assert summary["M10"].fill.patternType is None
            assert summary["C10"].value is None
            assert "Incomplete totals" in summary["A7"].value
            assert summary["A7"].fill.patternType is None
            assert (workbook["kms"]["B6"].value, workbook["kms"]["B7"].value) == (0, 1)
            assert workbook["kms"]["H10"].value == "No selected desired attributes"
        finally:
            workbook.close()


if __name__ == "__main__":
    check_export_groups_current_results_and_history()
