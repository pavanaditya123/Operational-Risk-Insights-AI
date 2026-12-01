"""Streaming record readers.

Records are yielded one at a time, so memory stays flat no matter how big
the input is. .xlsx files are opened in openpyxl's read-only (streaming)
mode instead of being loaded into a DataFrame; .csv files use the csv module.
"""
import csv
from pathlib import Path

from openpyxl import load_workbook


def _format_record_id(record_id):
    if isinstance(record_id, float) and record_id.is_integer():
        return str(int(record_id))
    return str(record_id).strip()


def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _rows(path):
    suffix = Path(path).suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            yield from workbook.active.iter_rows(values_only=True)
        finally:
            workbook.close()
    elif suffix in (".csv", ".tsv"):
        delimiter = "\t" if suffix == ".tsv" else ","
        with open(path, newline="", encoding="utf-8") as file:
            yield from csv.reader(file, delimiter=delimiter)
    else:
        raise ValueError(f"Unsupported input type '{suffix}'. Use .xlsx, .csv or .tsv")


def stream_records(path, text_column=0, id_column=1):
    """Yield {"record_id", "text"} dicts, skipping rows with a missing field."""
    needed = max(text_column, id_column) + 1
    for row in _rows(path):
        if row is None or len(row) < needed:
            continue
        text, record_id = row[text_column], row[id_column]
        if _is_blank(text) or _is_blank(record_id):
            continue
        yield {"record_id": _format_record_id(record_id), "text": str(text).strip()}


class ExcelReader:
    """Backwards-compatible wrapper around stream_records()."""

    def __init__(self, file_path, text_column=0, id_column=1):
        self.file_path = file_path
        self.text_column = text_column
        self.id_column = id_column

    def read_records(self):
        return stream_records(self.file_path, self.text_column, self.id_column)
