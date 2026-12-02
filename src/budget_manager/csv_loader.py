"""Load a transaction CSV into a pandas DataFrame and check its quality.

This module is the import boundary for Release 2. It never changes the
file on disk. Every row is checked with the same rules as Release 1
(validation.validate_transaction_fields), so a row is valid in the CSV
analysis exactly when it would be accepted by `add` or `import`.

Rows are numbered like a spreadsheet: row 1 is the header, row 2 is the
first transaction.
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from budget_manager.validation import (
    REQUIRED_FIELDS,
    ValidationError,
    validate_transaction_fields,
)

COLUMNS = list(REQUIRED_FIELDS)


class DataError(Exception):
    """The file as a whole cannot be analysed (missing, empty, wrong columns)."""


@dataclass
class RowProblem:
    """One rejected row, with a message the user can act on."""

    row: int
    tx_id: str
    message: str
    is_duplicate: bool = False

    def __str__(self):
        label = f" ({self.tx_id})" if self.tx_id else ""
        return f"Row {self.row}{label}: {self.message}"


@dataclass
class LoadResult:
    """Outcome of loading one CSV file."""

    path: Path
    total_rows: int
    valid: pd.DataFrame
    problems: list = field(default_factory=list)
    ignored_columns: list = field(default_factory=list)

    @property
    def duplicates(self):
        return [p for p in self.problems if p.is_duplicate]


def find_ragged_rows(path):
    """Find rows whose number of fields differs from the header.

    pandas would silently shift such rows (a row with one field too many
    is read with its first field as the index), so they are located with
    the csv module first. Returns ({row number: (fields found, header
    fields)}, [file line numbers to skip]). Blank lines are not ragged:
    they are reported later as missing fields.
    """
    ragged = {}
    skip_lines = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if header is None:
                return ragged, skip_lines
            row_number = 1
            for record in reader:
                row_number += 1
                if record and len(record) != len(header):
                    ragged[row_number] = (len(record), len(header))
                    skip_lines.append(reader.line_num - 1)  # 0-based, as pandas expects
    except (UnicodeDecodeError, OSError):
        pass  # read_raw_csv reports these with a clearer message
    return ragged, skip_lines


def read_raw_csv(path, skip_lines=()):
    """Read the CSV as text only, so pandas cannot reinterpret any value.

    dtype=str and keep_default_na=False mean "NA", "None" or "007" arrive
    exactly as written; validation then decides whether they are allowed.
    """
    path = Path(path)
    if not path.exists():
        raise DataError(f"file not found: {path}. Check the path and try again.")
    if not path.is_file():
        raise DataError(f"{path} is not a file.")
    try:
        raw = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            skip_blank_lines=False,
            skiprows=list(skip_lines),
            encoding="utf-8-sig",
        )
    except pd.errors.EmptyDataError:
        raise DataError(f"{path} is empty: it has no header row and no transactions.")
    except pd.errors.ParserError as exc:
        raise DataError(f"{path} is not a well-formed CSV file: {exc}")
    except UnicodeDecodeError:
        raise DataError(f"{path} is not valid UTF-8 text; save it as UTF-8 CSV.")
    except OSError as exc:
        raise DataError(f"cannot read {path}: {exc.strerror or exc}")
    # Short rows are padded with NaN by pandas; make them explicit empty text.
    return raw.fillna("")


def check_columns(raw):
    """Return the extra columns, or raise DataError naming the missing ones."""
    missing = [name for name in COLUMNS if name not in raw.columns]
    if missing:
        found = ", ".join(str(c) for c in raw.columns)
        raise DataError(
            f"missing column(s): {', '.join(missing)}. "
            f"Required columns: {', '.join(COLUMNS)}. Found: {found}."
        )
    return [c for c in raw.columns if c not in COLUMNS]


def load_transactions(path):
    """Load, check and split a CSV file into valid rows and problems.

    Raises DataError for file-level problems (missing file, empty data,
    missing columns). Row-level problems are returned in LoadResult.problems
    and never stop the other rows from being analysed.
    """
    path = Path(path)
    ragged, skip_lines = find_ragged_rows(path)
    raw = read_raw_csv(path, skip_lines)
    ignored = check_columns(raw)
    if raw.empty and not ragged:
        raise DataError(f"{path} has a header but no transaction rows.")

    problems = [
        RowProblem(
            row,
            "",
            f"expected {expected} fields but found {found}. The row is excluded; "
            "check for a missing or extra comma (quote values that contain commas).",
        )
        for row, (found, expected) in sorted(ragged.items())
    ]
    accepted = []
    first_row_of_id = {}

    # Row numbers of the rows pandas actually read (ragged rows were skipped).
    total_rows = len(raw) + len(ragged)
    read_rows = [n for n in range(2, total_rows + 2) if n not in ragged]

    for row_number, record in zip(read_rows, raw[COLUMNS].to_dict("records")):
        tx_id = str(record["id"]).strip()
        messages = []
        cleaned = None

        try:
            cleaned = validate_transaction_fields(record)
        except ValidationError as exc:
            messages.append(str(exc))

        is_duplicate = bool(tx_id) and tx_id in first_row_of_id
        if is_duplicate:
            messages.insert(
                0,
                f"duplicate id {tx_id}: already used in row {first_row_of_id[tx_id]}. "
                "This row is excluded and the first one is kept; the file is not changed.",
            )
        elif tx_id:
            first_row_of_id[tx_id] = row_number

        if messages:
            problems.append(RowProblem(row_number, tx_id, " ".join(messages), is_duplicate))
        else:
            accepted.append(cleaned)

    problems.sort(key=lambda problem: problem.row)
    valid = pd.DataFrame(accepted, columns=COLUMNS)
    valid["amount"] = valid["amount"].astype(float)
    # Derived column used for the monthly summary and the month filter.
    valid["month"] = pd.to_datetime(valid["date"], format="%Y-%m-%d").dt.strftime("%Y-%m")
    return LoadResult(
        path=path,
        total_rows=total_rows,
        valid=valid,
        problems=problems,
        ignored_columns=ignored,
    )
