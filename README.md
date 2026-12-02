# Personal Budget Manager: Release 2 (pandas analysis)

Teun Schulten  
Master in Financial Technology, Programming with Python  
Practice II: Personal Budget Manager with pandas

Release 2 extends my Practice I budget manager (the JSON store with `add`,
`list`, `report`, `import`, `undo` and `interactive` still works unchanged).
It adds a pandas-based analysis of a transaction CSV file: schema and row
validation, an overview, a monthly summary, an expense ranking with category
percentages, a filter, and CSV export of the reports. All totals are
calculated per currency; currencies are never added together.

## Version assessed (commit identifier)

<!-- COMMIT-ID -->
Code commit to assess: `77c5e88c1d253dd592e58457c49ab557a672cf81`
(short form `77c5e88`, branch `main`):
https://github.com/teunschulten-cmd/Practice_II_Teun_Schulten/commit/77c5e88c1d253dd592e58457c49ab557a672cf81

A README cannot contain the hash of the commit that contains it, so this line
is added in a final commit that changes **only this README section**. To
check that, run `git diff 77c5e88 HEAD --stat`: it lists only `README.md`.
All code, data, tests and exports are identical in both commits.
<!-- /COMMIT-ID -->

## Setup

You need Python 3.10 or newer (developed with Python 3.13) and pandas 2.0 or newer
(tested with pandas 3.0.6 and 2.2.3).

```bash
git clone https://github.com/teunschulten-cmd/Practice_II_Teun_Schulten.git
cd Practice_II_Teun_Schulten
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export PYTHONPATH=src            # Windows (cmd): set PYTHONPATH=src
python -m budget_manager --help
```

If `python` is not found, use `python3`. The commands below assume you are
in the project folder with `PYTHONPATH=src` set.

## Input format

A CSV file with a header row and exactly these six columns (extra columns
are reported and ignored):

| column | rule |
| --- | --- |
| `id` | `T` followed by at least three digits, e.g. `T001`; must be unique in the file |
| `date` | a real calendar date as `YYYY-MM-DD`, from 1678-01-01 to 2262-04-11 (the range pandas can represent) |
| `kind` | `expense` or `income` |
| `category` | one of: education, entertainment, food, freelance, gift, health, rent, salary, shopping, transport, utilities |
| `amount` | a finite number greater than 0, with a dot as decimal separator (`18.50`, not `18,50`) |
| `currency` | a 3-letter uppercase code such as `EUR` (`eur` is rejected, not corrected) |

Surrounding whitespace is trimmed; nothing else is rewritten. Rows are
numbered like a spreadsheet: row 1 is the header, row 2 the first transaction.

## Commands

### Analyse a file

```bash
python -m budget_manager analyze data/sample_valid.csv
```

```
File: data/sample_valid.csv
Rows read: 30 | valid: 30 | rejected: 0

OVERVIEW (per currency)
currency  transactions  total_income  total_expenses  balance
     EUR            26       5220.00         2840.44  2379.56
     GBP             1        120.00            0.00   120.00
     USD             3         25.00           58.00   -33.00

MONTHLY SUMMARY (per currency and year-month)
currency   month  income  expenses  balance
     EUR 2026-10 2720.00   1457.84  1262.16
     EUR 2026-11 2500.00   1382.60  1117.40
     GBP 2026-11  120.00      0.00   120.00
     USD 2026-11   25.00     58.00   -33.00

EXPENSE RANKING (highest first)
Share = category total / total expenses of the same currency.

Currency EUR: denominator = total expenses 2840.44 EUR
     category  total_spent  share
         rent      1700.00 59.85%
         food       379.45 13.36%
     shopping       218.99  7.71%
    utilities       156.00  5.49%
    education       120.00  4.22%
    transport       116.50  4.10%
entertainment        87.00  3.06%
       health        62.50  2.20%

Currency GBP: denominator = total expenses 0.00 GBP
     category  total_spent share
(no expenses)         0.00   N/A

Currency USD: denominator = total expenses 58.00 USD
 category  total_spent  share
transport        40.00 68.97%
     food        18.00 31.03%
```

The share of each category is its total divided by the **total expenses of
the same currency**; that denominator is printed above every table. A
currency with no expenses (GBP here) shows `N/A` instead of dividing by zero.
The exit status is 0 when every row is valid and 1 when any row was rejected
(the valid rows are still analysed).

### Check a file for invalid rows

```bash
python -m budget_manager validate data/sample_invalid.csv
```

```
File: data/sample_invalid.csv
Rows read: 17 | valid: 4 | rejected: 13

Rejected rows (the file itself is never changed):
Row 4 (T002): duplicate id T002: already used in row 3. This row is excluded and the first one is kept; the file is not changed.
Row 5 (T004): date must be a real calendar date in ISO format YYYY-MM-DD.
Row 6 (T005): amount must be > 0.
Row 7 (T006): amount must be a number.
Row 8 (T007): amount must be > 0.
Row 9 (T008): amount must be a number (use a dot, not a comma).
Row 10 (T009): amount must be a finite number.
Row 11 (T010): kind must be 'expense' or 'income'.
Row 12 (T011): category must be one of: education, entertainment, food, freelance, gift, health, rent, salary, shopping, transport, utilities.
Row 13 (T012): currency must be a 3-letter ISO code (e.g. EUR).
Row 14: missing field: id.
Row 15 (T014): missing field: amount.
Row 16 (X15): id must match T followed by at least three digits (e.g. T001).
```

Rejected rows are listed with their row number, id and the reason. The first row
with an id is kept; a later row with the same id is excluded and reported as a
duplicate. The file itself is never changed.

### Filter transactions

Select a year-month and/or a category (use either or both):

```bash
python -m budget_manager filter data/sample_valid.csv --month 2026-10 --category food
```

```
File: data/sample_valid.csv
Rows read: 30 | valid: 30 | rejected: 0
Filter: month=2026-10, category=food

  id       date    kind category  amount currency
T003 2026-10-03 expense     food   62.40      EUR
T006 2026-10-09 expense     food   41.15      EUR
T010 2026-10-19 expense     food   55.30      EUR
T013 2026-10-28 expense     food   48.60      EUR

OVERVIEW (per currency)
currency  transactions  total_income  total_expenses  balance
     EUR             4          0.00          207.45  -207.45
```

An unknown category or a month that is not `YYYY-MM` is an error, not an
empty result.

### Export the reports

```bash
python -m budget_manager export data/sample_valid.csv --out-dir exports --force
```

```
File: data/sample_valid.csv
Rows read: 30 | valid: 30 | rejected: 0
Wrote exports/monthly_summary.csv
Wrote exports/category_ranking.csv
```

This writes `monthly_summary.csv` (columns `currency, month, income,
expenses, balance`) and `category_ranking.csv` (columns `currency, category,
total_spent, currency_total_expenses, share_of_expenses_pct`). The export
refuses to overwrite the transaction file (including a source named like
`monthly_summary.csv.tmp`) and refuses to replace existing reports unless
you add `--force`. The sample reports are already committed in
[`exports/`](exports/), so the command above uses `--force` to replace them
on a fresh clone; without `--force` the command would refuse and leave
those files unchanged.

### Use data from the Release 1 JSON store

Release 1 keeps its data in JSON. I chose to add an adapter (a CSV export)
instead of changing the storage format, so Release 1 keeps working
unchanged:

```bash
python -m budget_manager --file transactions.json to-csv my_transactions.csv
python -m budget_manager analyze my_transactions.csv
```

### Messages for missing or empty data

```
$ python -m budget_manager analyze no_such_file.csv
Error: file not found: no_such_file.csv. Check the path and try again.

$ python -m budget_manager analyze data/sample_missing_column.csv
Error: missing column(s): currency. Required columns: id, date, kind, category, amount, currency. Found: id, date, kind, category, amount.

$ python -m budget_manager analyze data/sample_empty.csv
Error: data/sample_empty.csv has a header but no transaction rows.
```

A completely empty (0 byte) file reports `is empty: it has no header row and no
transactions`. If every row is invalid, the program lists them and says
`No valid transactions to analyse.`

## Sample data

| file | purpose |
| --- | --- |
| `data/sample_valid.csv` | 30 valid transactions in 2026-10 and 2026-11: income and expenses, 11 categories in use, EUR plus a few USD rows and one GBP income-only row to show currency separation and `N/A` |
| `data/sample_invalid.csv` | 17 rows, 4 valid and 13 rejected: a duplicate id, an impossible date (`2026-13-01`), invalid amounts (negative, zero, text, comma, `inf`, empty), an unknown kind and category, a lowercase currency, a missing id and a malformed id |
| `data/sample_missing_column.csv` | no `currency` column |
| `data/sample_empty.csv` | header only |
| `data/sample_transactions.csv` | the Practice I sample, still used by the Release 1 tests |

## Project layout

```
README.md  DESIGN.md  AI_DISCLOSURE.md  requirements.txt
data/       sample CSV files
exports/    example output of the export command
src/budget_manager/
    validation.py   one rule set for every entry point (Release 1, extended: rejects inf)
    models.py       Transaction (Release 1)
    services.py     Release 1 budget logic
    storage.py      Release 1 JSON persistence
    csv_loader.py   read CSV into a DataFrame, check columns, rows, duplicates
    analysis.py     pandas: overview, monthly summary, ranking, filter
    exports.py      CSV export and the JSON-to-CSV adapter
    formatting.py   text tables for the terminal
    cli.py          commands and arguments
tests/
    test_budget_manager.py   Release 1 tests
    test_pandas_analysis.py  Release 2 tests
```

## How the analysis works

- **Monthly grouping.** Valid rows get a derived column `month`
  (`pd.to_datetime(date).dt.strftime("%Y-%m")`). Then
  `df.groupby(["currency", "month", "kind"])["amount"].sum().unstack("kind", fill_value=0.0)`
  gives one income and one expense column per currency and month; a month
  without income shows `0.00` income. Balance = income - expenses.
- **Category percentage.** Expenses are grouped by `["currency", "category"]`.
  A `transform("sum")` per currency gives the denominator, and the share is
  `total_spent / denominator * 100`, rounded to 2 decimals. Because of the
  rounding the shares of one currency can add up to 99.99 or 100.01.
- **Invalid rows.** Each row goes through the shared validator; a failing row
  is stored as a `RowProblem` (row number, id, message) and left out of the
  DataFrame that the analysis sees.

## Tests

```bash
python -m unittest discover -s tests -v
```

52 tests (38 new Release 2 tests plus the 14 Release 1 tests) run in under a second, with no network or extra
packages besides pandas. The Release 2 tests in `tests/test_pandas_analysis.py` include:

- **Normal summary:** overview, monthly summary and ranking of
  `sample_valid.csv`, e.g. EUR income 5220.00, expenses 2840.44, balance 2379.56;
  October EUR balance 1262.16.
- **Filter:** October + food returns exactly `T003, T006, T010, T013`
  totalling 207.45; a typo in the month or category is an error.
- **Boundary:** income only gives `N/A`, amount `0` is rejected and `0.01` is accepted,
  31 Oct / 1 Nov / 29 Feb 2028 land in the right months, `inf` and `nan` are rejected.
- **Invalid data:** the 13 rejected rows of `sample_invalid.csv` and their
  exact messages, the duplicate keeps the first row (850.00, not 12.00), ragged
  rows are rejected instead of shifted, missing columns, missing file and empty
  files, dates such as 1500-01-15 or 3000-06-01 are rejected as invalid rows
  instead of crashing, and the original file's SHA-256 hash is unchanged after running.
- **Export read-back:** the exported CSVs are read back and compared with the
  expected values, the export refuses to overwrite the source file or existing
  reports (including a source named `monthly_summary.csv.tmp`), and the
  JSON-to-CSV adapter round trip works.

The expected numbers for the sample were calculated separately with Python's
`csv` and `decimal` modules and checked by hand, not copied from the program's output.

## Interpretation

Based on `data/sample_valid.csv` (all figures in EUR, October and November 2026):

1. **Rent is the dominant expense:** 1700.00 of 2840.44 EUR total expenses, i.e. 59.85%
   (food is second with 379.45, 13.36%).
2. **The EUR balance fell from October to November:** from 1262.16 to 1117.40,
   a drop of 144.76 (-11.47%). Expenses were 75.24 lower in November (1457.84 to
   1382.60), but income fell by 220.00 (2720.00 to 2500.00) because October contained
   a 320.00 freelance payment.

**Limitation:** the data covers only two months and 30 transactions, mostly in EUR. The
USD (3) and GBP (1) rows are too few and cannot be compared with EUR because the
program does not convert currencies, so the trend in finding 2 and the shares in
finding 1 describe this sample, not a person's long-term spending. Both findings are asserted in
`InterpretationFindingTests`.

## Known limitations

- Currency codes are checked for their shape (3 uppercase letters), not against the official ISO 4217 list.
- No currency conversion: every currency is reported separately.
- Amounts are `float` values rounded to 2 decimals for output, which is fine for
  this size but not exact money arithmetic.
- The category list is fixed (from Release 1); an unknown category is rejected, not mapped to "other".
- A duplicate id keeps the first row; the program cannot know which row is the correct one, so the user must check the report.
- The CSV must be UTF-8 and comma-separated with a dot as the decimal separator.
- A month without any transactions does not appear in the monthly summary.
- The interactive menu of Release 1 works on the JSON store only, not on CSV analysis.
