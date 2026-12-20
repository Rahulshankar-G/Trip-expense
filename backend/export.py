from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Mapping, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.worksheet import Worksheet

from backend.schemas import TripSummary

AMOUNT_FORMAT = "#,##0.00"
DATE_FORMAT = "DD-MMM-YYYY HH:MM"
HEADER_FILL = PatternFill(fill_type="solid", fgColor="25262E")
HEADER_FONT = Font(bold=True, color="E2E1C8")
THIN_BORDER = Border(
    left=Side(style="thin", color="B7B7B7"),
    right=Side(style="thin", color="B7B7B7"),
    top=Side(style="thin", color="B7B7B7"),
    bottom=Side(style="thin", color="B7B7B7"),
)
STATUS_LABELS = {"gets_back": "Gets back", "owes": "Owes", "settled": "Settled"}


def _naive_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=None) if value.tzinfo else value


def _add_header(sheet: Worksheet, values: Sequence[str]) -> None:
    sheet.append(list(values))
    for cell in sheet[sheet.max_row]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT


def _add_amount(sheet: Worksheet, row: int, column: int, value: Decimal) -> None:
    cell = sheet.cell(row=row, column=column, value=value)
    cell.number_format = AMOUNT_FORMAT
    cell.alignment = Alignment(horizontal="right", vertical="center")


def _finish_sheet(
    sheet: Worksheet,
    *,
    header_rows: Sequence[int] = (1,),
    total_rows: Sequence[int] = (),
) -> None:
    sheet.sheet_view.showGridLines = False
    for row in sheet.iter_rows():
        for cell in row:
            cell.border = THIN_BORDER
            if cell.alignment.horizontal is None:
                horizontal = "right" if isinstance(cell.value, (int, float, Decimal)) else "left"
                cell.alignment = Alignment(horizontal=horizontal, vertical="center")
            if cell.row in header_rows:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
            elif cell.row in total_rows:
                cell.font = Font(bold=True)
    for column_cells in sheet.columns:
        width = max(
            (len(str(cell.value)) for cell in column_cells if cell.value is not None),
            default=0,
        )
        letter = column_cells[0].column_letter
        sheet.column_dimensions[letter].width = min(max(width + 2, 12), 50)


def build_trip_workbook(
    trip_name: str,
    export_date: datetime,
    summary: TripSummary,
    repayment_adjustments: Mapping[int, Decimal],
) -> BytesIO:
    workbook = Workbook()
    workbook.properties.creator = "Trip Expense Splitter"

    overview = workbook.active
    overview.title = "Summary"
    _add_header(overview, ["Field", "Value"])
    overview.append(["Trip name", trip_name])
    overview.append(["Export date", _naive_datetime(export_date)])
    overview.cell(row=3, column=2).number_format = DATE_FORMAT
    overview.append(["Number of friends", len(summary.nets)])
    overview.append(["Total trip spend (Rs)", None])
    _add_amount(overview, 5, 2, summary.total_spend)
    overview.append([])
    _add_header(overview, ["Suggested settlement", "Amount (Rs)"])
    if summary.suggested_transfers:
        for transfer in summary.suggested_transfers:
            overview.append(
                [
                    f"{transfer.from_name} pays {transfer.to_name}",
                    transfer.amount,
                ]
            )
            _add_amount(overview, overview.max_row, 2, transfer.amount)
    else:
        overview.append(["All settled.", None])
    overview.freeze_panes = "A2"
    _finish_sheet(overview, header_rows=(1, 7), total_rows=(5,))

    activity = workbook.create_sheet("Activity")
    _add_header(
        activity,
        ["Date", "Description", "Type", "Paid by", "Amount (Rs)"],
    )
    for entry in summary.activity:
        activity.append(
            [
                _naive_datetime(entry.date),
                entry.description,
                entry.type,
                entry.paid_by,
                entry.amount,
            ]
        )
        activity.cell(row=activity.max_row, column=1).number_format = DATE_FORMAT
        _add_amount(activity, activity.max_row, 5, entry.amount)
    activity.freeze_panes = "A2"
    if activity.max_row > 1:
        activity.auto_filter.ref = f"A1:E{activity.max_row}"
    _finish_sheet(activity)

    payers = workbook.create_sheet("Payers")
    _add_header(payers, ["Friend", "Total paid Amount (Rs)"])
    for payer in summary.payers:
        payers.append([payer.name, payer.total_paid])
        _add_amount(payers, payers.max_row, 2, payer.total_paid)
    payers.append(["Total", None])
    _add_amount(payers, payers.max_row, 2, summary.total_spend)
    payers.freeze_panes = "A2"
    if payers.max_row > 1:
        payers.auto_filter.ref = f"A1:B{payers.max_row}"
    _finish_sheet(payers, total_rows=(payers.max_row,))

    buyers = workbook.create_sheet("Buyers")
    _add_header(buyers, ["Friend", "Total share Amount (Rs)"])
    for buyer in summary.buyers:
        buyers.append([buyer.name, buyer.total_share])
        _add_amount(buyers, buyers.max_row, 2, buyer.total_share)
    buyers.append(["Total", None])
    _add_amount(buyers, buyers.max_row, 2, summary.total_spend)
    buyers.freeze_panes = "A2"
    if buyers.max_row > 1:
        buyers.auto_filter.ref = f"A1:B{buyers.max_row}"
    _finish_sheet(buyers, total_rows=(buyers.max_row,))

    net_sheet = workbook.create_sheet("Net")
    _add_header(
        net_sheet,
        [
            "Friend",
            "Paid Amount (Rs)",
            "Share Amount (Rs)",
            "Repayments adjustment Amount (Rs)",
            "Adjustment effect",
            "Net Amount (Rs)",
            "Status",
        ],
    )
    for net in summary.nets:
        adjustment = repayment_adjustments.get(net.member_id, Decimal("0.00"))
        effect = (
            "Added to net"
            if adjustment > 0
            else "Reduced from net" if adjustment < 0 else "No repayments"
        )
        net_sheet.append(
            [
                net.name,
                net.paid,
                net.share,
                abs(adjustment),
                effect,
                abs(net.net),
                STATUS_LABELS[net.status],
            ]
        )
        row = net_sheet.max_row
        for column, amount in (
            (2, net.paid),
            (3, net.share),
            (4, abs(adjustment)),
            (6, abs(net.net)),
        ):
            _add_amount(net_sheet, row, column, amount)
    net_sheet.freeze_panes = "A2"
    if net_sheet.max_row > 1:
        net_sheet.auto_filter.ref = f"A1:G{net_sheet.max_row}"
    _finish_sheet(net_sheet)

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
