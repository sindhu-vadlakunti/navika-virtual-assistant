"""
Builds media/templates/NAVIKA_Historical_Defects_Import_Template.xlsx -- the
sample workbook an Administrator downloads from Logbook > All Logbook before
bulk-adding historical defect records.

The column headers ARE the contract: logbook.import_historical_defects reads
each row by the exact ENTRY_FIELDS / STRUCTURED_TEXT_FIELDS names, so this
script derives the header row from those lists rather than hard-coding it.
That way adding a field to logbook.py and re-running this script keeps the
template and the importer in step instead of silently drifting apart.

Run from the repo root after changing either list:

    python scripts/build_logbook_import_template.py
"""

import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

import logbook  # noqa: E402  (needs the sys.path line above)

TEMPLATE_PATH = PROJECT_ROOT / "media" / "templates" / "NAVIKA_Historical_Defects_Import_Template.xlsx"

# import_historical_defects always stamps source="historical_import" itself and
# ai_question only ever comes from a live chat, so neither belongs in a sheet a
# human fills in -- offering them would just invite values that get overwritten.
SERVER_OWNED_FIELDS = {"source", "ai_question"}

# date_occurred and defect are the only two the importer requires, so they lead.
# record_type follows because it decides which logbook view a row lands in.
LEADING_COLUMNS = ["date_occurred", "defect", "record_type"]

HEADER_FILL = PatternFill("solid", fgColor="FF063A75")
HEADER_FONT = Font(name="Arial", size=10, bold=True, color="FFFFFFFF")
SAMPLE_FILL = PatternFill("solid", fgColor="FFFFF7E6")
SAMPLE_FONT = Font(name="Arial", size=10, italic=True, color="FF7A5B12")
BODY_FONT = Font(name="Arial", size=10, color="FF243E60")

# Widths for the columns that hold sentences; everything else gets the default.
COLUMN_WIDTHS = {
    "date_occurred": 15, "defect": 38, "record_type": 14, "cause": 34,
    "action_taken": 34, "undertaken_by": 20, "dart_no": 18, "spares_used": 24,
    "taken_on_hand": 16, "completed_on": 16, "remarks": 34, "video": 24,
    "asset_name": 26, "asset_id": 16, "asset_serial": 18, "asset_location": 20,
    "reported_by": 20, "work_status": 20, "diagnosis": 34, "actual_work": 34,
    "verification_test": 28, "verification_result": 18, "verified_by": 20,
    "follow_up_date": 16, "work_started_at": 20, "work_ended_at": 20,
    "guidance_source": 26,
}

SAMPLE_ROW = {
    "date_occurred": "2026-01-15",
    "defect": "UPS output voltage was below the approved range",
    "record_type": "defect",
    "cause": "Loose output terminal connection",
    "action_taken": "Inspect terminals and restore the approved connection",
    "undertaken_by": "A. Kumar",
    "dart_no": "DART-2026-001",
    "spares_used": "Terminal lug, 1",
    "taken_on_hand": "2026-01-15",
    "completed_on": "2026-01-15",
    "remarks": "System returned to normal operation",
    "asset_name": "Uninterrupted Power Supply",
    "asset_id": "UPS-01",
    "asset_serial": "UPS-SN-001",
    "asset_location": "Equipment room",
    "reported_by": "Duty operator",
    "work_status": "Completed",
    "diagnosis": "Inspection confirmed a loose output terminal",
    "actual_work": "Tightened the output terminal and verified the connection",
    "verification_test": "Output voltage and functional test",
    "verification_result": "Passed",
    "verified_by": "Shift supervisor",
    "work_started_at": "2026-01-15 10:00",
    "work_ended_at": "2026-01-15 11:15",
    "guidance_source": "Approved maintenance record",
}

INSTRUCTIONS = [
    ("Required columns", "date_occurred and defect. A row missing either one is reported and skipped; the rest of the file still imports."),
    ("Date format", "Use YYYY-MM-DD, for example 2026-01-15. Type dates as text so Excel does not reformat them."),
    ("Time format", "work_started_at and work_ended_at use YYYY-MM-DD HH:MM, for example 2026-01-15 10:00."),
    ("record_type", "Either defect or maintenance. Left blank, the row is imported as a defect."),
    ("One record per row", "Add each historical record on its own row, directly under the shaded example."),
    ("Example row", "Row 2 is a filled-in example. Delete or overwrite it before importing -- it imports as a real record otherwise."),
    ("Column names", "Do not rename, reorder or delete the headers in row 1. Columns you do not need can simply be left blank."),
    ("Extra columns", "Any column not listed in row 1 is ignored, so you can keep your own reference columns in the sheet."),
    ("Where it lands", "Every imported row is tagged Historical, so it stays separate from live-logged work."),
]


def build_columns():
    """Header row: the two required fields and record_type first, then every
    remaining logbook field the importer will actually read off a sheet."""
    rest = [
        f for f in (logbook.ENTRY_FIELDS + logbook.STRUCTURED_TEXT_FIELDS)
        if f not in LEADING_COLUMNS and f not in SERVER_OWNED_FIELDS
    ]
    return LEADING_COLUMNS + rest


def build_records_sheet(ws, columns):
    ws.append(columns)
    for index, name in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=index)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(index)].width = COLUMN_WIDTHS.get(name, 18)
    ws.row_dimensions[1].height = 26

    ws.append([SAMPLE_ROW.get(name, "") for name in columns])
    for index in range(1, len(columns) + 1):
        cell = ws.cell(row=2, column=index)
        cell.fill = SAMPLE_FILL
        cell.font = SAMPLE_FONT
        cell.alignment = Alignment(vertical="top", wrap_text=True)

    # A few blank styled rows so the sheet reads as "start typing here".
    for row in range(3, 12):
        for index in range(1, len(columns) + 1):
            ws.cell(row=row, column=index).font = BODY_FONT

    ws.freeze_panes = "A2"


def build_instructions_sheet(ws):
    ws["A2"] = "NAVIKA historical defect import"
    ws["A2"].font = Font(name="Arial", size=16, bold=True, color="FF063A75")
    ws["A3"] = "Fill in the 'Historical Defects' sheet, save this workbook, then upload it from Logbook > All Logbook."
    ws["A3"].font = Font(name="Arial", size=10, color="FF4E6788")

    ws["A5"], ws["B5"] = "Requirement", "Guidance"
    for ref in ("A5", "B5"):
        ws[ref].font = Font(name="Arial", size=10, bold=True, color="FF0B4F9C")
        ws[ref].fill = PatternFill("solid", fgColor="FFEEF5FF")
        ws[ref].alignment = Alignment(vertical="center")

    for offset, (requirement, guidance) in enumerate(INSTRUCTIONS):
        row = 6 + offset
        ws.cell(row=row, column=1, value=requirement).font = Font(name="Arial", size=10, bold=True, color="FF243E60")
        ws.cell(row=row, column=1).alignment = Alignment(vertical="top")
        cell = ws.cell(row=row, column=2, value=guidance)
        cell.font = Font(name="Arial", size=10, color="FF4E6788")
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws.row_dimensions[row].height = 30

    ws.column_dimensions["A"].width = 23
    ws.column_dimensions["B"].width = 88
    ws.sheet_view.showGridLines = False


def main():
    columns = build_columns()
    wb = Workbook()
    # pandas.read_excel reads the first sheet, so the data sheet must lead.
    records = wb.active
    records.title = "Historical Defects"
    build_records_sheet(records, columns)
    build_instructions_sheet(wb.create_sheet("Instructions"))

    TEMPLATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    wb.save(TEMPLATE_PATH)
    print(f"Wrote {TEMPLATE_PATH.relative_to(PROJECT_ROOT)} ({len(columns)} columns)")


if __name__ == "__main__":
    main()
