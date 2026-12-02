"""Write analysis results to CSV files without touching the input file."""

import os
import tempfile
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
    unique temporary name in the output folder first and then moved into
    place, so an interrupted export cannot leave a half-written report
    behind, and a source file named like monthly_summary.csv.tmp is not
    overwritten.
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
            written.append(_atomic_write_csv(frame, target, source=source))
    except OSError as exc:
        raise ExportError(f"cannot write to {out_dir}: {exc.strerror or exc}")
    return written


def _atomic_write_csv(frame, target, source=None, writer=None):
    """Write frame to target via a unique temp file in the same folder.

    The temp name is created with tempfile.mkstemp, so it cannot collide
    with a predictable name such as monthly_summary.csv.tmp. If that
    unique path still happens to be the source file, the write is refused
    and the source is left untouched.
    """
    target = Path(target)
    source_resolved = Path(source).resolve() if source is not None else None
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    temp = Path(temp_name)
    closed = False
    try:
        if source_resolved is not None and temp.resolve() == source_resolved:
            raise ExportError(f"refusing to overwrite the transaction file {source_resolved}.")
        os.close(fd)
        closed = True
        if writer is None:
            _to_csv(frame, temp)
        else:
            writer(frame, temp)
        os.replace(temp, target)
        return target
    except Exception:
        if not closed:
            try:
                os.close(fd)
            except OSError:
                pass
        # Never delete the source if the temp path resolved to it.
        try:
            if temp.exists() and (source_resolved is None or temp.resolve() != source_resolved):
                temp.unlink()
        except OSError:
            pass
        raise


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
        _atomic_write_csv(
            frame,
            destination,
            writer=lambda data, path: data.to_csv(path, index=False),
        )
    except OSError as exc:
        raise ExportError(f"cannot write {destination}: {exc.strerror or exc}")
    return destination
