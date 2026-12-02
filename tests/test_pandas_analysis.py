"""Release 2 tests: pandas analysis, CSV validation, CLI and export.

Every test states its expected result explicitly. The expected numbers for
data/sample_valid.csv were calculated separately with Python's csv module
and Decimal (not with the code under test) and checked by hand.

Run from the project root:

    python -m unittest discover -s tests -v
"""

import hashlib
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from budget_manager import analysis, exports, storage
from budget_manager.cli import main
from budget_manager.csv_loader import DataError, load_transactions
from budget_manager.exports import ExportError
from budget_manager.models import Transaction
from budget_manager.validation import ValidationError

DATA = PROJECT_ROOT / "data"
VALID = DATA / "sample_valid.csv"
INVALID = DATA / "sample_invalid.csv"
HEADER = "id,date,kind,category,amount,currency\n"


def run_cli(*argv):
    """Run the CLI and return (exit status, stdout text, stderr text)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main([str(a) for a in argv])
    return status, out.getvalue(), err.getvalue()


def write_csv(folder, name, body, header=HEADER):
    path = Path(folder) / name
    path.write_text(header + body, encoding="utf-8")
    return path


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class NormalSummaryTests(unittest.TestCase):
    """Test 1: a normal summary on the valid sample file."""

    @classmethod
    def setUpClass(cls):
        cls.result = load_transactions(VALID)
        cls.df = cls.result.valid

    def test_sample_is_fully_valid(self):
        self.assertEqual(self.result.total_rows, 30)
        self.assertEqual(len(self.df), 30)
        self.assertEqual(self.result.problems, [])

    def test_overview_per_currency(self):
        got = analysis.overview(self.df).set_index("currency")
        self.assertEqual(got.loc["EUR", "transactions"], 26)
        self.assertAlmostEqual(got.loc["EUR", "total_income"], 5220.00)
        self.assertAlmostEqual(got.loc["EUR", "total_expenses"], 2840.44)
        self.assertAlmostEqual(got.loc["EUR", "balance"], 2379.56)
        self.assertAlmostEqual(got.loc["USD", "balance"], -33.00)
        self.assertAlmostEqual(got.loc["GBP", "balance"], 120.00)

    def test_monthly_summary_per_currency_and_month(self):
        got = analysis.monthly_summary(self.df)
        self.assertEqual(
            list(zip(got["currency"], got["month"])),
            [("EUR", "2026-10"), ("EUR", "2026-11"), ("GBP", "2026-11"), ("USD", "2026-11")],
        )
        oct_row = got[(got["currency"] == "EUR") & (got["month"] == "2026-10")].iloc[0]
        self.assertAlmostEqual(oct_row["income"], 2720.00)
        self.assertAlmostEqual(oct_row["expenses"], 1457.84)
        self.assertAlmostEqual(oct_row["balance"], 1262.16)
        nov_row = got[(got["currency"] == "EUR") & (got["month"] == "2026-11")].iloc[0]
        self.assertAlmostEqual(nov_row["balance"], 1117.40)

    def test_ranking_sorted_highest_first_with_shares(self):
        got = analysis.expense_ranking(self.df)
        eur = got[got["currency"] == "EUR"]
        self.assertEqual(
            list(eur["category"]),
            ["rent", "food", "shopping", "utilities", "education", "transport", "entertainment", "health"],
        )
        self.assertAlmostEqual(eur.iloc[0]["total_spent"], 1700.00)
        self.assertAlmostEqual(eur.iloc[0]["currency_total_expenses"], 2840.44)
        self.assertAlmostEqual(eur.iloc[0]["share_of_expenses_pct"], 59.85)
        # Shares within one currency add up to 100 (allowing 2-decimal rounding).
        self.assertAlmostEqual(eur["share_of_expenses_pct"].astype(float).sum(), 100.0, delta=0.05)

    def test_currencies_are_never_added_together(self):
        # 2840.44 EUR + 58.00 USD must not appear as one total anywhere.
        got = analysis.overview(self.df)
        self.assertNotIn(2898.44, got["total_expenses"].tolist())
        self.assertEqual(sorted(got["currency"]), ["EUR", "GBP", "USD"])


class FilterTests(unittest.TestCase):
    """Test 2: filtering by year-month and/or category."""

    @classmethod
    def setUpClass(cls):
        cls.df = load_transactions(VALID).valid

    def test_month_and_category_filter(self):
        got = analysis.filter_transactions(self.df, month="2026-10", category="food")
        self.assertEqual(list(got["id"]), ["T003", "T006", "T010", "T013"])
        self.assertAlmostEqual(got["amount"].sum(), 207.45)

    def test_month_only_and_category_only(self):
        self.assertEqual(len(analysis.filter_transactions(self.df, month="2026-10")), 14)
        self.assertEqual(len(analysis.filter_transactions(self.df, category="rent")), 2)

    def test_filter_with_no_match_is_empty_not_an_error(self):
        got = analysis.filter_transactions(self.df, month="2026-12")
        self.assertTrue(got.empty)

    def test_bad_filter_values_are_errors(self):
        with self.assertRaises(ValidationError) as ctx:
            analysis.filter_transactions(self.df, month="2026-13")
        self.assertIn("YYYY-MM", str(ctx.exception))
        with self.assertRaises(ValidationError) as ctx:
            analysis.filter_transactions(self.df, category="snacks")
        self.assertIn("unknown category 'snacks'", str(ctx.exception))


class BoundaryTests(unittest.TestCase):
    """Test 3: boundary cases (zero expenses, smallest amount, month edges)."""

    def test_zero_total_expenses_shows_na_instead_of_dividing_by_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(folder, "income_only.csv", "T001,2026-10-01,income,salary,1000.00,EUR\n")
            df = load_transactions(path).valid
        ranking = analysis.expense_ranking(df)
        self.assertEqual(len(ranking), 1)
        self.assertEqual(ranking.iloc[0]["share_of_expenses_pct"], "N/A")
        self.assertEqual(ranking.iloc[0]["total_spent"], 0.0)

    def test_amount_boundary_zero_rejected_smallest_cent_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(
                folder,
                "boundary.csv",
                "T001,2026-10-01,expense,food,0,EUR\nT002,2026-10-02,expense,food,0.01,EUR\n",
            )
            result = load_transactions(path)
        self.assertEqual(list(result.valid["id"]), ["T002"])
        self.assertEqual([p.row for p in result.problems], [2])
        self.assertEqual(result.problems[0].message, "amount must be > 0.")

    def test_last_and_first_day_of_month_land_in_the_right_month(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(
                folder,
                "edges.csv",
                "T001,2026-10-31,expense,food,10.00,EUR\n"
                "T002,2026-11-01,expense,food,20.00,EUR\n"
                "T003,2028-02-29,expense,food,30.00,EUR\n",
            )
            df = load_transactions(path).valid
        monthly = analysis.monthly_summary(df)
        self.assertEqual(list(monthly["month"]), ["2026-10", "2026-11", "2028-02"])
        self.assertEqual(list(monthly["expenses"]), [10.0, 20.0, 30.0])

    def test_single_row_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(folder, "one.csv", "T001,2026-10-01,expense,food,10.00,EUR\n")
            df = load_transactions(path).valid
        overview = analysis.overview(df)
        self.assertEqual(overview.iloc[0]["balance"], -10.0)

    def test_infinite_amount_is_not_a_valid_amount(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(folder, "inf.csv", "T001,2026-10-01,expense,food,inf,EUR\nT002,2026-10-01,expense,food,nan,EUR\n")
            result = load_transactions(path)
        self.assertTrue(result.valid.empty)
        self.assertEqual(result.problems[0].message, "amount must be a finite number.")
        self.assertEqual(result.problems[1].message, "amount must be a number.")


class InvalidDataTests(unittest.TestCase):
    """Test 4: invalid rows, duplicates, missing columns, missing/empty files."""

    @classmethod
    def setUpClass(cls):
        cls.result = load_transactions(INVALID)

    def test_invalid_sample_counts(self):
        self.assertEqual(self.result.total_rows, 17)
        self.assertEqual(list(self.result.valid["id"]), ["T001", "T002", "T016", "T017"])
        self.assertEqual(len(self.result.problems), 13)

    def test_row_messages_are_specific_and_locatable(self):
        by_row = {p.row: p.message for p in self.result.problems}
        self.assertEqual(by_row[5], "date must be a real calendar date in ISO format YYYY-MM-DD.")
        self.assertEqual(by_row[6], "amount must be > 0.")
        self.assertEqual(by_row[7], "amount must be a number.")
        self.assertEqual(by_row[9], "amount must be a number (use a dot, not a comma).")
        self.assertEqual(by_row[11], "kind must be 'expense' or 'income'.")
        self.assertEqual(by_row[13], "currency must be a 3-letter ISO code (e.g. EUR).")
        self.assertEqual(by_row[14], "missing field: id.")

    def test_duplicate_id_keeps_first_row_and_excludes_the_later_one(self):
        duplicates = self.result.duplicates
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0].row, 4)
        self.assertIn("duplicate id T002: already used in row 3", duplicates[0].message)
        kept = self.result.valid[self.result.valid["id"] == "T002"]
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept.iloc[0]["amount"], 850.00)  # the first T002, not the 12.00 one

    def test_original_file_is_never_changed(self):
        before = sha256(INVALID)
        load_transactions(INVALID)
        run_cli("analyze", INVALID)
        self.assertEqual(sha256(INVALID), before)

    def test_missing_columns_are_named(self):
        with self.assertRaises(DataError) as ctx:
            load_transactions(DATA / "sample_missing_column.csv")
        self.assertIn("missing column(s): currency", str(ctx.exception))

    def test_missing_file_has_clear_message(self):
        status, out, err = run_cli("analyze", "no_such_file.csv")
        self.assertEqual(status, 1)
        self.assertIn("Error: file not found: no_such_file.csv", err)

    def test_empty_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            zero_bytes = Path(folder) / "zero.csv"
            zero_bytes.write_text("")
            with self.assertRaises(DataError) as ctx:
                load_transactions(zero_bytes)
            self.assertIn("is empty", str(ctx.exception))
        with self.assertRaises(DataError) as ctx:
            load_transactions(DATA / "sample_empty.csv")
        self.assertIn("header but no transaction rows", str(ctx.exception))

    def test_all_rows_invalid_reports_and_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(folder, "bad.csv", "T001,2026-10-01,expense,food,-1,EUR\n")
            status, out, err = run_cli("analyze", path)
        self.assertEqual(status, 1)
        self.assertIn("Row 2 (T001): amount must be > 0.", err)
        self.assertIn("No valid transactions to analyse.", err)

    def test_values_are_not_silently_corrected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(folder, "case.csv", "T001,2026-10-01,expense,Food,10.00,EUR\nT002,2026-10-01,expense,food,10.00,eur\n")
            result = load_transactions(path)
        self.assertTrue(result.valid.empty)
        self.assertEqual(len(result.problems), 2)

    def test_rows_with_wrong_number_of_fields_are_rejected_not_shifted(self):
        # A row with an extra comma must not be read with its columns shifted.
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(
                folder,
                "ragged.csv",
                "T001,2026-10-01,expense,food,10.00,EUR,oops\n"
                "T002,2026-10-02,expense,food,20.00,EUR\n"
                "T003,2026-10-03,expense,food\n",
            )
            result = load_transactions(path)
        self.assertEqual(result.total_rows, 3)
        self.assertEqual(list(result.valid["id"]), ["T002"])
        self.assertEqual([p.row for p in result.problems], [2, 4])
        self.assertIn("expected 6 fields but found 7", result.problems[0].message)

    def test_extra_columns_are_reported_and_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(
                folder, "extra.csv", "T001,2026-10-01,expense,food,10.00,EUR,note\n",
                header=HEADER.strip() + ",memo\n",
            )
            result = load_transactions(path)
        self.assertEqual(result.ignored_columns, ["memo"])
        self.assertEqual(len(result.valid), 1)

    def test_dates_outside_pandas_range_are_rejected_not_crashed(self):
        """Years such as 1500 or 3000 are real dates but can crash pandas 2.x."""
        with tempfile.TemporaryDirectory() as folder:
            path = write_csv(
                folder,
                "out_of_range.csv",
                "T001,1500-01-15,expense,food,10.00,EUR\n"
                "T002,2026-10-01,expense,food,12.00,EUR\n"
                "T003,3000-06-01,income,salary,100.00,EUR\n",
            )
            before = sha256(path)
            result = load_transactions(path)
            self.assertEqual(sha256(path), before)
        self.assertEqual(list(result.valid["id"]), ["T002"])
        self.assertEqual([p.row for p in result.problems], [2, 4])
        self.assertIn("1500-01-15", result.problems[0].message)
        self.assertIn("outside the range this program can analyse", result.problems[0].message)
        self.assertIn("1678-01-01", result.problems[0].message)
        self.assertIn("2262-04-11", result.problems[0].message)
        self.assertIn("3000-06-01", result.problems[1].message)
        self.assertIn("outside the range this program can analyse", result.problems[1].message)
        # The in-range row is still analysed; the load must not raise.
        self.assertAlmostEqual(result.valid.iloc[0]["amount"], 12.00)


class ExportReadBackTests(unittest.TestCase):
    """Test 5: exported CSV files read back with the expected content."""

    def test_export_and_read_back(self):
        df = load_transactions(VALID).valid
        with tempfile.TemporaryDirectory() as folder:
            written = exports.export_reports(df, VALID, folder)
            self.assertEqual([p.name for p in written], ["monthly_summary.csv", "category_ranking.csv"])
            monthly = pd.read_csv(Path(folder) / "monthly_summary.csv")
            # keep_default_na=False so pandas does not turn the text "N/A" into NaN.
            ranking = pd.read_csv(Path(folder) / "category_ranking.csv", keep_default_na=False)
            raw_text = (Path(folder) / "category_ranking.csv").read_text()
        self.assertEqual(list(monthly.columns), ["currency", "month", "income", "expenses", "balance"])
        self.assertEqual(len(monthly), 4)
        eur_oct = monthly[(monthly["currency"] == "EUR") & (monthly["month"] == "2026-10")].iloc[0]
        self.assertAlmostEqual(eur_oct["balance"], 1262.16)
        self.assertEqual(
            list(ranking.columns),
            ["currency", "category", "total_spent", "currency_total_expenses", "share_of_expenses_pct"],
        )
        self.assertEqual(ranking.iloc[0]["category"], "rent")
        self.assertAlmostEqual(ranking.iloc[0]["total_spent"], 1700.0)
        gbp = ranking[ranking["currency"] == "GBP"].iloc[0]
        self.assertEqual(gbp["share_of_expenses_pct"], "N/A")
        self.assertIn("GBP,(no expenses),0.00,0.00,N/A", raw_text)
        self.assertIn("EUR,rent,1700.00,2840.44,59.85", raw_text)
        self.assertIn("EUR,transport,116.50,2840.44,4.10", raw_text)

    def test_export_never_overwrites_the_transaction_file(self):
        with tempfile.TemporaryDirectory() as folder:
            source = write_csv(folder, "monthly_summary.csv", "T001,2026-10-01,expense,food,10.00,EUR\n")
            before = sha256(source)
            df = load_transactions(source).valid
            with self.assertRaises(ExportError) as ctx:
                exports.export_reports(df, source, folder, overwrite=True)
            self.assertIn("refusing to overwrite the transaction file", str(ctx.exception))
            self.assertEqual(sha256(source), before)

    def test_export_temp_file_does_not_overwrite_input(self):
        """A source named monthly_summary.csv.tmp must not be used as the temp file."""
        with tempfile.TemporaryDirectory() as folder:
            source = write_csv(
                folder, "monthly_summary.csv.tmp", "T001,2026-10-01,expense,food,10.00,EUR\n"
            )
            before = sha256(source)
            df = load_transactions(source).valid
            written = exports.export_reports(df, source, folder, overwrite=True)
            self.assertEqual(sha256(source), before)
            self.assertTrue(source.is_file())
            names = sorted(p.name for p in written)
            self.assertEqual(names, ["category_ranking.csv", "monthly_summary.csv"])
            self.assertTrue((Path(folder) / "monthly_summary.csv").is_file())
            self.assertTrue((Path(folder) / "category_ranking.csv").is_file())
            # No leftover temp files should remain next to the reports.
            leftovers = [p.name for p in Path(folder).glob("*.tmp") if p.resolve() != source.resolve()]
            self.assertEqual(leftovers, [])

    def test_export_refuses_existing_report_without_force(self):
        df = load_transactions(VALID).valid
        with tempfile.TemporaryDirectory() as folder:
            exports.export_reports(df, VALID, folder)
            with self.assertRaises(ExportError):
                exports.export_reports(df, VALID, folder)
            exports.export_reports(df, VALID, folder, overwrite=True)  # explicit --force works

    def test_cli_export_command(self):
        with tempfile.TemporaryDirectory() as folder:
            status, out, err = run_cli("export", VALID, "--out-dir", folder)
            self.assertEqual(status, 0, err)
            self.assertIn("monthly_summary.csv", out)
            self.assertTrue((Path(folder) / "category_ranking.csv").is_file())


class CliTests(unittest.TestCase):
    """The documented commands run and print what the README shows."""

    def test_analyze_output_states_denominator_and_na(self):
        status, out, err = run_cli("analyze", VALID)
        self.assertEqual(status, 0, err)
        self.assertIn("Rows read: 30 | valid: 30 | rejected: 0", out)
        self.assertIn("Currency EUR: denominator = total expenses 2840.44 EUR", out)
        self.assertIn("59.85%", out)
        self.assertIn("N/A", out)

    def test_analyze_invalid_file_still_reports_valid_rows_and_exits_1(self):
        status, out, err = run_cli("analyze", INVALID)
        self.assertEqual(status, 1)
        self.assertIn("valid: 4 | rejected: 13", out)
        self.assertIn("Row 4 (T002): duplicate id T002", err)

    def test_filter_command(self):
        status, out, err = run_cli("filter", VALID, "--month", "2026-11", "--category", "transport")
        self.assertEqual(status, 0, err)
        self.assertIn("T019", out)
        self.assertIn("T026", out)
        self.assertIn("T028", out)  # the USD transport row is listed, but never added to EUR
        # Per-currency totals of the filtered view: 32.50 + 28.00 EUR, 40.00 USD.
        self.assertIn("EUR             2          0.00           60.50   -60.50", out)
        self.assertIn("USD             1          0.00           40.00   -40.00", out)

    def test_filter_bad_month_is_a_clear_error(self):
        status, out, err = run_cli("filter", VALID, "--month", "2026-1")
        self.assertEqual(status, 1)
        self.assertIn("Error: month must look like YYYY-MM", err)

    def test_json_store_adapter_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "store.json"
            items = [
                Transaction("T001", "2026-10-01", "income", "salary", "100.00", "EUR"),
                Transaction("T002", "2026-10-02", "expense", "food", "25.50", "EUR"),
            ]
            storage.save_json(store, items)
            csv_path = Path(folder) / "store.csv"
            status, out, err = run_cli("--file", store, "to-csv", csv_path)
            self.assertEqual(status, 0, err)
            result = load_transactions(csv_path)
            self.assertEqual(result.problems, [])
            self.assertAlmostEqual(analysis.overview(result.valid).iloc[0]["balance"], 74.50)
            # Existing destination is protected unless --force is given.
            status, out, err = run_cli("--file", store, "to-csv", csv_path)
            self.assertEqual(status, 1)
            self.assertIn("already exists", err)


class InterpretationFindingTests(unittest.TestCase):
    """The numbers quoted in README.md (Interpretation) are asserted here."""

    def test_finding_one_rent_share_of_eur_expenses(self):
        ranking = analysis.expense_ranking(load_transactions(VALID).valid)
        rent = ranking[(ranking["currency"] == "EUR") & (ranking["category"] == "rent")].iloc[0]
        self.assertAlmostEqual(rent["total_spent"], 1700.00)
        self.assertAlmostEqual(rent["currency_total_expenses"], 2840.44)
        self.assertAlmostEqual(rent["share_of_expenses_pct"], 59.85)

    def test_finding_two_eur_balance_fell_between_october_and_november(self):
        monthly = analysis.monthly_summary(load_transactions(VALID).valid)
        eur = monthly[monthly["currency"] == "EUR"].set_index("month")
        change = eur.loc["2026-11", "balance"] - eur.loc["2026-10", "balance"]
        self.assertAlmostEqual(change, -144.76)
        self.assertAlmostEqual(change / eur.loc["2026-10", "balance"] * 100, -11.47, places=2)


if __name__ == "__main__":
    unittest.main()
