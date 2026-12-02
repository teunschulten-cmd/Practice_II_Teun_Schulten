"""pandas analysis of valid transactions. No file I/O and no printing.

Every function takes the DataFrame of valid rows produced by
csv_loader.load_transactions and returns a new DataFrame. Currencies are
never added together: each total and each percentage is calculated per
currency (one group per currency code).
"""

import re

import pandas as pd

from budget_manager.validation import ALLOWED_CATEGORIES, ValidationError

NOT_AVAILABLE = "N/A"

# YYYY-MM with a real month number (01-12).
MONTH_PATTERN = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")

OVERVIEW_COLUMNS = ["currency", "transactions", "total_income", "total_expenses", "balance"]
MONTHLY_COLUMNS = ["currency", "month", "income", "expenses", "balance"]
RANKING_COLUMNS = [
    "currency",
    "category",
    "total_spent",
    "currency_total_expenses",
    "share_of_expenses_pct",
]


def _round_money(frame, columns):
    frame[columns] = frame[columns].round(2)
    return frame


def overview(df):
    """Number of transactions, total income, total expenses, balance per currency."""
    if df.empty:
        return pd.DataFrame(columns=OVERVIEW_COLUMNS)
    work = df.assign(
        income=df["amount"].where(df["kind"] == "income", 0.0),
        expense=df["amount"].where(df["kind"] == "expense", 0.0),
    )
    out = work.groupby("currency").agg(
        transactions=("id", "count"),
        total_income=("income", "sum"),
        total_expenses=("expense", "sum"),
    )
    out["balance"] = out["total_income"] - out["total_expenses"]
    out = _round_money(out, ["total_income", "total_expenses", "balance"])
    return out.reset_index()[OVERVIEW_COLUMNS]


def monthly_summary(df):
    """Income, expenses and balance for each year-month, per currency."""
    if df.empty:
        return pd.DataFrame(columns=MONTHLY_COLUMNS)
    sums = df.groupby(["currency", "month", "kind"])["amount"].sum()
    wide = sums.unstack("kind", fill_value=0.0)
    wide = wide.reindex(columns=["income", "expense"], fill_value=0.0)
    wide = wide.rename(columns={"expense": "expenses"})
    wide["balance"] = wide["income"] - wide["expenses"]
    wide = _round_money(wide, ["income", "expenses", "balance"])
    return wide.sort_index().reset_index()[MONTHLY_COLUMNS]


def expense_ranking(df):
    """Total spending per category, highest first, with each category's share.

    The denominator of every percentage is the total expenses of the same
    currency (column currency_total_expenses). A currency without any
    expense gets one row with share N/A instead of a division by zero.
    """
    if df.empty:
        return pd.DataFrame(columns=RANKING_COLUMNS)
    spent = (
        df[df["kind"] == "expense"]
        .groupby(["currency", "category"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "total_spent"})
    )
    spent["currency_total_expenses"] = spent.groupby("currency")["total_spent"].transform("sum")
    denominator = spent["currency_total_expenses"]
    spent["share_of_expenses_pct"] = (spent["total_spent"] / denominator * 100).round(2)
    spent["share_of_expenses_pct"] = spent["share_of_expenses_pct"].astype(object)
    spent = _round_money(spent, ["total_spent", "currency_total_expenses"])

    # Currencies with income only: show N/A rather than dividing by zero.
    without_expenses = sorted(set(df["currency"]) - set(spent["currency"]))
    if without_expenses:
        placeholder = pd.DataFrame(
            {
                "currency": without_expenses,
                "category": "(no expenses)",
                "total_spent": 0.0,
                "currency_total_expenses": 0.0,
                "share_of_expenses_pct": NOT_AVAILABLE,
            }
        )
        spent = pd.concat([spent, placeholder], ignore_index=True)

    spent = spent.sort_values(
        ["currency", "total_spent", "category"], ascending=[True, False, True]
    )
    return spent.reset_index(drop=True)[RANKING_COLUMNS]


def filter_transactions(df, month=None, category=None):
    """Select rows by year-month (YYYY-MM) and/or category.

    Both filters are checked first: an unknown month format or category is
    an error, not an empty result, so a typo is never mistaken for
    "no spending".
    """
    if month is not None and not MONTH_PATTERN.fullmatch(month):
        raise ValidationError("month must look like YYYY-MM, for example 2026-10.")
    if category is not None and category not in ALLOWED_CATEGORIES:
        allowed = ", ".join(ALLOWED_CATEGORIES)
        raise ValidationError(f"unknown category '{category}'. Use one of: {allowed}.")

    mask = pd.Series(True, index=df.index)
    if month is not None:
        mask &= df["month"] == month
    if category is not None:
        mask &= df["category"] == category
    return df[mask].sort_values(["date", "id"]).reset_index(drop=True)
