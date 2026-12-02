"""Turn analysis DataFrames into plain text for the terminal.

Only presentation lives here; no calculations and no file access.
"""

import pandas as pd

from budget_manager.analysis import NOT_AVAILABLE


def _table(frame):
    """Render a DataFrame as an aligned text table with 2-decimal money."""
    return frame.to_string(index=False, float_format=lambda value: f"{value:.2f}")


def format_load_summary(result):
    rejected = len(result.problems)
    lines = [
        f"File: {result.path}",
        f"Rows read: {result.total_rows} | valid: {len(result.valid)} | rejected: {rejected}",
    ]
    if result.ignored_columns:
        lines.append(f"Ignored extra column(s): {', '.join(result.ignored_columns)}")
    return "\n".join(lines)


def format_problems(result):
    """One line per rejected row; duplicate ids are listed first-class, not hidden."""
    return [str(problem) for problem in result.problems]


def format_overview(overview_df):
    return "OVERVIEW (per currency)\n" + _table(overview_df)


def format_monthly(monthly_df):
    return "MONTHLY SUMMARY (per currency and year-month)\n" + _table(monthly_df)


def format_ranking(ranking_df):
    """Print the ranking per currency and state the denominator of each share."""
    lines = [
        "EXPENSE RANKING (highest first)",
        "Share = category total / total expenses of the same currency.",
    ]
    for currency, group in ranking_df.groupby("currency", sort=True):
        denominator = group["currency_total_expenses"].iloc[0]
        lines.append("")
        lines.append(f"Currency {currency}: denominator = total expenses {denominator:.2f} {currency}")
        shown = group[["category", "total_spent", "share_of_expenses_pct"]].copy()
        shown["share_of_expenses_pct"] = shown["share_of_expenses_pct"].map(_percent)
        shown = shown.rename(columns={"share_of_expenses_pct": "share"})
        lines.append(_table(shown))
    return "\n".join(lines)


def _percent(value):
    if isinstance(value, str) and value == NOT_AVAILABLE:
        return NOT_AVAILABLE
    return f"{float(value):.2f}%"


def format_transactions(frame):
    columns = ["id", "date", "kind", "category", "amount", "currency"]
    return _table(frame[columns])
