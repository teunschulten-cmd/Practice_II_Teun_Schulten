# Design rationale (Release 2)

## One cleaning decision: rows are rejected and reported, never repaired

When a CSV row is wrong, the program does not guess what was meant. Each
row is checked with the same rule set as Release 1
(`validation.validate_transaction_fields`). A row such as `eur` (currency),
`Food` (category), `18,50` (amount), `inf` or a negative amount is
excluded from the analysis and listed with its row number and a specific
reason. The original file is opened read-only and is never edited or
rewritten, so the user can fix the source and run the command again.

Duplicate ids follow the same idea. The first row with an id is kept; every
later row with the same id is excluded and reported as
`duplicate id T002: already used in row 3`. Keeping the first row is a
documented choice, not a claim that it is the correct one. Because it
is reported, the user can decide. Excluding the later row means a
duplicated transaction can never be counted twice in a total.

The CSV is read as text only (`dtype=str`, `keep_default_na=False`).
That stops pandas from quietly turning values like `NA` into missing numbers
or `007` into `7` before validation can look at them. A row with too many or
too few fields is also rejected, because pandas would otherwise shift its
columns without a warning.

## One architectural choice: pandas only for analysis, one shared validator

Release 2 adds three layers on top of the Release 1 package and does not
change its direction of dependency:

- `csv_loader.py` reads a CSV into a DataFrame and returns the valid rows
  plus a list of problems. It reuses Release 1's validator, so a row is
  valid in the CSV analysis exactly when `add` or `import` would accept it.
- `analysis.py` contains only pure functions: a DataFrame goes in, a new
  DataFrame comes out, with no printing and no file access. The overview,
  monthly summary, ranking and filter can therefore be tested with a few
  rows and no files, and the same functions feed both the terminal output and
  the CSV export.
- `formatting.py`, `exports.py` and `cli.py` handle presentation, file
  writing and arguments, and contain no calculations.

Every total and percentage is grouped by `currency` first, so currencies
cannot be added together by mistake. The share of a category uses the total
expenses of its own currency as the denominator and shows `N/A` when that total is
zero. Release 1's JSON store stays in place. The `to-csv` command is a small
adapter that exports it as a CSV that `analyze` can read, so the two releases
use the same schema.
