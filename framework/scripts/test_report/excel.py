"""Render and atomically publish one workbook per Environment and Alias."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter, quote_sheetname
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.worksheet import Worksheet
from utils.file_operations import publish_staged

from test_report.contracts import Counts, Report, ServiceReport, Target

_MAX_ROWS = 1_048_576
_MAX_TEXT = 32_767
_HEADER_ROW = 9
_TRUNCATED = " … [truncated]"
_UNSAFE_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_SHEET_FORBIDDEN = re.compile(r"[\\/*?:\[\]\x00-\x1f]")
_SIMPLE_TARGET_PART = re.compile(r"[a-z0-9-]+")
_IDENTIFIER = "{http://purl.org/dc/elements/1.1/}identifier"
_SUMMARY_COLUMNS = (
    "No.",
    "Service",
    "Result",
    "Total",
    "OK",
    "NG",
    "ERROR",
    "INFO",
    "Executed",
    "Region",
    "Account",
    "Design SHA256",
    "Source File",
    "Import Status",
    "Import Error",
)
_DETAIL_COLUMNS = (
    "No.",
    "Resource Type",
    "Resource Name",
    "Attribute",
    "Design",
    "AWS",
    "Status",
    "Reason",
    "Diff Paths",
    "AWS Failure",
    "Verification",
    "Executed",
    "Region",
    "Account",
    "Design SHA256",
    "Source File",
    "Source Line",
)
_PALETTE = {
    "PASS": ("E2EFDA", "375623"),
    "OK": ("E2EFDA", "375623"),
    "FAIL": ("FCE4D6", "9C0006"),
    "NG": ("FCE4D6", "9C0006"),
    "ERROR": ("FFF2CC", "9C6500"),
    "INFO": ("DDEBF7", "305496"),
    "INVALID": ("E7E6E6", "595959"),
}
_STATUS_STYLES = {
    status: (
        PatternFill("solid", fgColor=background),
        Font(color=foreground, bold=True),
    )
    for status, (background, foreground) in _PALETTE.items()
}
_HEADER_FILL = PatternFill("solid", fgColor="243746")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_WRAP = Alignment(wrap_text=True, vertical="top")


def _owner(target: Target) -> str:
    return "model-test-report:" + json.dumps(
        [target.environment, target.alias], ensure_ascii=True, separators=(",", ":")
    )


def destination(directory: Path, target: Target) -> Path:
    if (
        len(target.environment) + len(target.alias) <= 230
        and _SIMPLE_TARGET_PART.fullmatch(target.environment)
        and _SIMPLE_TARGET_PART.fullmatch(target.alias)
    ):
        return directory / f"{target.environment}_{target.alias}.xlsx"
    digest = hashlib.sha256(_owner(target).encode("ascii")).hexdigest()
    return directory / f"target~{digest}.xlsx"


def _utf16_prefix(value: str, size: int) -> str:
    return value.encode("utf-16-le")[: 2 * size].decode("utf-16-le", errors="ignore")


def _xml_text(value: str) -> str:
    return _UNSAFE_XML.sub(lambda match: f"\\u{ord(match[0]):04x}", value)


def _sheet_name(service: str, used: set[str]) -> str:
    base = _SHEET_FORBIDDEN.sub("_", _xml_text(service)).strip("'") or "Service"
    name = _utf16_prefix(base, 31).rstrip("'")
    index = 2
    while name.casefold() in used:
        suffix = f"~{index}"
        name = _utf16_prefix(base, 31 - len(suffix)) + suffix
        index += 1
    used.add(name.casefold())
    return name


def _cell(sheet: Worksheet, row: int, column: int, value: str | int | None) -> Cell:
    cell = sheet.cell(row, column)
    if isinstance(value, str):
        value = _xml_text(value)
        if len(value.encode("utf-16-le")) > 2 * _MAX_TEXT:
            value = _utf16_prefix(value, _MAX_TEXT - len(_TRUNCATED)) + _TRUNCATED
        cell.value = value
        cell.data_type = "s"
    else:
        cell.value = value
    return cell


def _row(
    sheet: Worksheet,
    row: int,
    values: tuple[str | int | None, ...],
    *,
    wrap: tuple[int, ...] = (),
) -> None:
    for column, value in enumerate(values, 1):
        cell = _cell(sheet, row, column, value)
        if column in wrap:
            cell.alignment = _WRAP


def _status(cell: Cell) -> None:
    if cell.value in _STATUS_STYLES:
        cell.fill, cell.font = _STATUS_STYLES[cell.value]


def _link(cell: Cell, sheet_name: str) -> None:
    cell.hyperlink = Hyperlink(
        ref=cell.coordinate,
        location=f"{quote_sheetname(sheet_name)}!A1",
        display=cell.value,
    )
    cell.style = "Hyperlink"


def _table(
    sheet: Worksheet, labels: tuple[str, ...], widths: tuple[int, ...], end: int
) -> None:
    _row(sheet, _HEADER_ROW, labels)
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
        cell = sheet.cell(_HEADER_ROW, index)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
    sheet.freeze_panes = f"A{_HEADER_ROW + 1}"
    sheet.auto_filter.ref = f"A{_HEADER_ROW}:{get_column_letter(len(labels))}{end}"


def _latest_counts(sheet: Worksheet, counts: Counts) -> None:
    _row(sheet, 5, ("Latest", "Total", "OK", "NG", "ERROR", "INFO"))
    _row(sheet, 6, ("Counts", *counts.values()))


def _incomplete(sheet: Worksheet, row: int) -> None:
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
    cell = _cell(
        sheet, row, 1, "Incomplete totals: invalid or conflicting logs. See Summary."
    )
    cell.fill, cell.font = _STATUS_STYLES["INVALID"]


def _summary_sheet(
    sheet: Worksheet, report: Report, names: dict[str, str], generated: datetime
) -> None:
    _row(sheet, 1, ("Environment", report.target.environment))
    _row(sheet, 2, ("Alias", report.target.alias))
    _row(sheet, 3, ("Services", len(report.services)))
    _row(sheet, 4, ("Generated", generated.isoformat(timespec="seconds")))
    _latest_counts(sheet, report.counts)
    if report.incomplete:
        _incomplete(sheet, 7)
    end = _HEADER_ROW + len(report.entries)
    _table(
        sheet,
        _SUMMARY_COLUMNS,
        (15, 26, 12, 11, 10, 10, 10, 10, 35, 19, 17, 35, 42, 17, 55),
        end,
    )
    for index, entry in enumerate(report.entries, 1):
        row = _HEADER_ROW + index
        meta, summary = entry.metadata, entry.summary
        _row(
            sheet,
            row,
            (
                index,
                meta.service,
                summary.result.value if summary else None,
                *(summary.counts.values() if summary else (None,) * 5),
                meta.executed,
                meta.region,
                meta.account,
                meta.design_sha256,
                meta.source_file,
                entry.import_status.value,
                entry.error,
            ),
            wrap=(12, 13, 15),
        )
        if meta.service in names:
            _link(sheet.cell(row, 2), names[meta.service])
        _status(sheet.cell(row, 3))
        _status(sheet.cell(row, 14))
    _row(sheet, end + 1, (None, "Total", None, *report.counts.values()))
    for cell in sheet[end + 1][: len(_SUMMARY_COLUMNS)]:
        cell.fill, cell.font = _HEADER_FILL, _HEADER_FONT


def _detail_sheet(sheet: Worksheet, target: Target, report: ServiceReport) -> None:
    _link(_cell(sheet, 1, 1, "Summary"), "Summary")
    _row(sheet, 2, ("Environment", target.environment))
    _row(sheet, 3, ("Alias", target.alias))
    _row(sheet, 4, ("Service", report.service))
    _latest_counts(sheet, report.counts)
    history_count = sum(len(log.details) for log in report.logs)
    _row(sheet, 7, ("All detail rows", history_count))
    if report.incomplete:
        _incomplete(sheet, 8)
    _table(
        sheet,
        _DETAIL_COLUMNS,
        (16, 24, 28, 33, 45, 45, 10, 42, 32, 35, 40, 35, 19, 17, 35, 42, 14),
        _HEADER_ROW + history_count,
    )
    row = _HEADER_ROW
    for log in report.logs:
        meta = log.metadata
        for detail in log.details:
            row += 1
            _row(
                sheet,
                row,
                (
                    row - _HEADER_ROW,
                    detail.resource_type,
                    detail.resource_name,
                    detail.attribute,
                    detail.design,
                    detail.aws,
                    detail.status,
                    detail.reason,
                    detail.diff_paths,
                    detail.aws_failure,
                    "\n".join(detail.verification),
                    meta.executed,
                    meta.region,
                    meta.account,
                    meta.design_sha256,
                    meta.source_file,
                    detail.source_line,
                ),
                wrap=(3, 4, 5, 6, 8, 9, 10, 11, 15, 16),
            )
            _status(sheet.cell(row, 7))


def _workbook(report: Report, generated: datetime) -> Workbook:
    if _HEADER_ROW + len(report.entries) + 1 > _MAX_ROWS:
        raise ValueError("Summary exceeds Excel's row limit")
    for service in report.services:
        if _HEADER_ROW + sum(len(log.details) for log in service.logs) > _MAX_ROWS:
            raise ValueError(f"service {service.service!r} exceeds Excel's row limit")
    workbook = Workbook()
    workbook.properties.identifier = _owner(report.target)
    summary = workbook.active
    summary.title = "Summary"
    used = {"summary", "history"}
    names = {
        service.service: _sheet_name(service.service, used)
        for service in report.services
    }
    _summary_sheet(summary, report, names, generated)
    for service in report.services:
        _detail_sheet(
            workbook.create_sheet(names[service.service]), report.target, service
        )
    return workbook


def _verify_existing(path: Path, target: Target) -> None:
    if path.is_symlink():
        raise ValueError("existing destination is a symbolic link")
    try:
        with ZipFile(path) as archive, archive.open("docProps/core.xml") as stream:
            identifier = ElementTree.fromstring(stream.read(65_537)).findtext(
                _IDENTIFIER
            )
    except FileNotFoundError:
        return
    except (BadZipFile, KeyError, ElementTree.ParseError, RuntimeError) as error:
        raise ValueError(
            "existing file has no readable report ownership metadata"
        ) from error
    if identifier != _owner(target):
        raise ValueError(
            "existing file belongs to another target or is not a Model Test report"
        )


def save(report: Report, path: Path, generated: datetime) -> None:
    _verify_existing(path, report.target)
    workbook = _workbook(report, generated)
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, prefix=".test-report-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            workbook.save(stream)
        _verify_existing(path, report.target)
        publish_staged(temporary, path)
    finally:
        workbook.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
