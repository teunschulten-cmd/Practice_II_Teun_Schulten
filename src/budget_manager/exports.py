"""Write analysis results to CSV files without touching the input file."""

import os
from pathlib import Path

import pandas as pd

from budget_manager import analysis
from budget_manager.csv_loader import COLUMNS

MONTHLY_FILE = "monthly_summary.csv"
RANKING_FILE = "category_ranking.csv"


class ExportError(Exception):
    """Raised when an export would be unsafe or impossible."""


def export_reports(df, source, out_dir, overwrite=False):
    """Write monthly_summary.csv and category_ranking.csv into out_dir.

    Refuses to write over the source transaction file and, unless
    overwrite is True, over any existing file. Each file is written to a
    temporary name first and then moved into place, so an interrupted
    export cannot leave a half-written report behind.
    Returns the list of paths written.
    """
    source = Path(source).resolve()
    out_dir = Path(out_dir)
    targets = {
        out_dir / MONTHLY_FILE: analysis.monthly_summary(df),
        out_dir / RANKING_FILE: analysis.expense_ranking(df),
    }
    for target in targets:
        if target.resolve() == source:
            raise ExportError(f"refusing to overwrite the transaction file {source}.")
        if target.exists() and not overwrite:
            raise ExportError(f"{target} already exists. Use --force to replace it.")

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        written = []
        for target, frame in targets.items():
            temp = target.with_name(target.name + ".tmp")
            _to_csv(frame, temp)
            os.replace(temp, target)
            written.append(target)
    except OSError as exc:
        raise ExportError(f"cannot write to {out_dir}: {exc.strerror or exc}")
    return written


def _to_csv(frame, path):
    """Write money and percentages with exactly two decimals (N/A stays text)."""
    frame = frame.copy()
    if "share_of_expenses_pct" in frame.columns:
        frame["share_of_expenses_pct"] = frame["share_of_expenses_pct"].map(
            lambda value: value if isinstance(value, str) else f"{float(value):.2f}"
        )
    frame.to_csv(path, index=False, float_format="%.2f")


def transactions_to_frame(transactions):
    """Adapter step 1: Release 1 Transaction objects as a DataFrame."""
    return pd.DataFrame([item.to_dict() for item in transactions], columns=COLUMNS)


def write_transactions_csv(transactions, destination, overwrite=False):
    """Adapter step 2: write Release 1 (JSON store) transactions as a CSV file.

    The CSV has the same six columns, so it can be passed straight to
    `analyze`. Refuses to replace an existing file unless overwrite is True.
    """
    frame = transactions_to_frame(transactions)
    destination = Path(destination)
    if destination.exists() and not overwrite:
        raise ExportError(f"{destination} already exists. Use --force to replace it.")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".tmp")
        frame.to_csv(temp, index=False)
        os.replace(temp, destination)
    except OSError as exc:
        raise ExportError(f"cannot write {destination}: {exc.strerror or exc}")
    return destination
