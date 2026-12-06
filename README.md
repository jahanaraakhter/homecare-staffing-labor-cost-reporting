# Home Care Staffing and Labor-Cost Reporting

A small set of command-line reporting tools that help home care
administrators monitor scheduling, visit coverage, overtime, and labor
costs from plain CSV exports.

Each tool reads one or more CSV files (visits, caregiver roster, client
authorizations, shifts, budget) and writes a report as CSV, JSON, or a
Markdown table. The tools use only the Python standard library, so there
is nothing to install beyond Python 3.9 or later.

Author: Jahanara Akther

## The tools

| Tool | What it does |
| --- | --- |
| `tools/visit_coverage.py` | Visit coverage rate (completed vs. scheduled visits) by week or month and territory, with a target check. |
| `tools/missed_visits.py` | Missed-visit count, rate, and reason breakdown by caregiver, territory, or reason; optional list of each missed visit. |
| `tools/authorized_vs_delivered.py` | Authorized vs. delivered hours per client, week by week, with unmet authorized hours and hours delivered without an active authorization. |
| `tools/overtime_report.py` | Hours over the weekly threshold (default 40) per caregiver per week, with overtime cost and overtime premium. |
| `tools/labor_cost.py` | Labor cost per visit and per service hour by territory and week or month, including overtime premium. |
| `tools/caregiver_utilization.py` | Worked hours vs. available hours per caregiver, flagged as under, within, or over the chosen range. |
| `tools/open_shifts.py` | Open (unfilled) shifts with days open and urgency, or a fill-rate summary by territory. |
| `tools/turnover_retention.py` | Caregiver turnover and retention rate by month, quarter, or year from hire and termination dates. |
| `tools/budget_variance.py` | Budget vs. actual labor cost variance by month and territory. |
| `tools/admin_dashboard.py` | Administrator dashboard: the key indicators from all of the above in one Markdown or JSON report. |

`tools/common.py` is a shared helper module (CSV validation, date
handling, the labor-cost calculation, and output formatting). It is not a
tool itself.

## Quick start

Run the commands from the repository root. Each command is a single line
and works in PowerShell, cmd, and Unix shells.

```
python generate_sample_data.py
python tools/visit_coverage.py --visits sample_data/visits.csv --period month --format markdown
python tools/missed_visits.py --visits sample_data/visits.csv --by territory
python tools/authorized_vs_delivered.py --visits sample_data/visits.csv --authorizations sample_data/authorizations.csv --min-unmet 10
python tools/overtime_report.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --format markdown
python tools/labor_cost.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --period month
python tools/caregiver_utilization.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv
python tools/open_shifts.py --shifts sample_data/shifts.csv --summary
python tools/turnover_retention.py --roster sample_data/caregivers.csv --period quarter
python tools/budget_variance.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --budget sample_data/budget.csv
python tools/admin_dashboard.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --authorizations sample_data/authorizations.csv --shifts sample_data/shifts.csv --budget sample_data/budget.csv --output dashboard.md
```

Options shared by the tools:

- `--format csv|json|markdown` selects the output format (the dashboard
  supports `markdown` and `json`).
- `--output FILE` writes the report to a file instead of the screen.
- `--start YYYY-MM-DD` and `--end YYYY-MM-DD` limit visit-based reports to
  a date range.
- `--help` on any tool describes its calculation, inputs, and options.

A tool exits with a non-zero status and an `error:` message when a file
is missing, a required column is absent, or a value cannot be read (the
message names the file and line).

Run the tests with:

```
python -m unittest discover -s tests
```

## Input file formats

All files are comma-separated with a header row. Dates are `YYYY-MM-DD`.
Extra columns are ignored. Weeks run Monday to Sunday and are labelled by
the Monday's date.

**Visits** (`--visits`), one row per scheduled visit

| Column | Meaning |
| --- | --- |
| `visit_id` | Unique identifier of the visit |
| `visit_date` | Date of the visit |
| `territory` | Territory or branch where the visit takes place |
| `client_id` | Client identifier |
| `caregiver_id` | Caregiver assigned to the visit |
| `scheduled_hours` | Planned length of the visit in hours |
| `actual_hours` | Hours worked (ignored for missed visits) |
| `status` | `completed` or `missed` |
| `missed_reason` | Reason code for a missed visit (blank is reported as `unspecified`) |

**Caregiver roster** (`--caregivers`, `--roster`), one row per caregiver

| Column | Meaning |
| --- | --- |
| `caregiver_id` | Unique caregiver identifier |
| `territory` | Home territory |
| `hire_date` | First day of employment |
| `termination_date` | Last day of employment, blank if still employed |
| `hourly_rate` | Base hourly pay rate |
| `weekly_available_hours` | Hours per week the caregiver is available to work |

`turnover_retention.py` needs only the first four columns.

**Authorizations** (`--authorizations`), one row per client authorization

| Column | Meaning |
| --- | --- |
| `client_id` | Client identifier |
| `territory` | Client's territory |
| `authorized_hours_per_week` | Hours of service authorized per week |
| `auth_start`, `auth_end` | First and last day the authorization is in force |

**Shifts** (`--shifts`), one row per posted shift

| Column | Meaning |
| --- | --- |
| `shift_id` | Unique shift identifier |
| `shift_date` | Date the shift is to be worked |
| `territory` | Territory of the shift |
| `client_id` | Client identifier |
| `hours` | Length of the shift in hours |
| `posted_date` | Date the shift was posted as needing coverage |
| `status` | `open` or `filled` |
| `filled_date` | Date the shift was filled, blank if open |
| `caregiver_id` | Caregiver who took the shift, blank if open |

**Budget** (`--budget`), one row per month and territory

| Column | Meaning |
| --- | --- |
| `period` | Month as `YYYY-MM` |
| `territory` | Territory |
| `budgeted_labor_cost` | Budgeted direct labor cost for that month |

## How labor cost is calculated

Worked hours are totalled per caregiver per week. Hours up to the
overtime threshold (default 40, `--ot-threshold`) are paid at the
caregiver's `hourly_rate`; hours above it are paid at the rate times the
overtime multiplier (default 1.5, `--ot-multiplier`). The overtime
premium for the week is spread across that caregiver's visits in
proportion to hours, so every completed visit carries its base pay plus a
share of the premium. The labor cost, budget variance, and dashboard
tools all use this one calculation, so their totals agree.

## Example output

Output of
`python tools/visit_coverage.py --visits sample_data/visits.csv --period month --format markdown`
on the bundled sample data:

```
# Visit coverage by month and territory

| period | territory | scheduled_visits | completed_visits | missed_visits | coverage_rate_pct | scheduled_hours | delivered_hours | meets_target |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-01 | East | 76 | 71 | 5 | 93.40 | 488.00 | 456.00 | no |
| 2026-01 | North | 76 | 75 | 1 | 98.70 | 490.00 | 488.75 | yes |
| 2026-01 | South | 76 | 67 | 9 | 88.20 | 453.00 | 400.50 | no |
| 2026-01 | ALL | 228 | 213 | 15 | 93.40 | 1431.00 | 1345.25 | no |
| 2026-02 | East | 38 | 32 | 6 | 84.20 | 244.00 | 207.00 | no |
| 2026-02 | North | 38 | 36 | 2 | 94.70 | 245.00 | 229.00 | no |
| 2026-02 | South | 34 | 31 | 3 | 91.20 | 201.00 | 186.75 | no |
| 2026-02 | ALL | 110 | 99 | 11 | 90.00 | 690.00 | 622.75 | no |
```

Output of
`python tools/budget_variance.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --budget sample_data/budget.csv --format markdown`:

```
# Budget vs. actual labor cost

| period | territory | budgeted_labor_cost | actual_labor_cost | variance | variance_pct | status |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-01 | East | 9200.00 | 8930.06 | -269.94 | -2.90 | under |
| 2026-01 | North | 9700.00 | 9368.38 | -331.62 | -3.40 | under |
| 2026-01 | South | 7900.00 | 7515.12 | -384.88 | -4.90 | under |
| 2026-01 | ALL | 26800.00 | 25813.56 | -986.44 | -3.70 | under |
| 2026-02 | East | 3900.00 | 4001.00 | 101.00 | 2.60 | over |
| 2026-02 | North | 4000.00 | 4336.25 | 336.25 | 8.40 | over |
| 2026-02 | South | 3300.00 | 3457.88 | 157.88 | 4.80 | over |
| 2026-02 | ALL | 11200.00 | 11795.13 | 595.13 | 5.30 | over |
```

These figures describe the synthetic sample data only.

## Limitations

- Labor cost covers direct caregiver wages only. Payroll taxes, benefits,
  travel time, mileage, shift differentials, and administrative overhead
  are not modelled.
- Overtime is calculated on a fixed Monday-to-Sunday week with a single
  weekly threshold and multiplier. Daily overtime rules, other workweek
  definitions, and jurisdiction-specific rules are not handled. The
  reports are a management aid and are not a payroll or wage-and-hour
  compliance calculation.
- Visits have two statuses, `completed` and `missed`. Partially completed
  visits, client-initiated cancellations treated differently from agency
  misses, and visit verification data are not distinguished beyond the
  `missed_reason` code.
- Authorizations are compared on a weekly basis. Monthly or
  per-certification-period authorizations need to be converted to weekly
  hours first.
- Utilization counts a caregiver as available for a full week if they
  were employed on any day of it, and does not account for approved leave.
- Budgets are monthly. A visit's cost is assigned to the month of the
  visit date, while overtime is determined by the week, so a week that
  spans two months splits its overtime premium between them.
- The tools read CSV files only and hold everything in memory; they are
  intended for agency-sized exports, not very large data sets.
- The tools have been exercised on the bundled synthetic data and the
  included unit tests only.

## Data and privacy

All data in `sample_data/` is synthetic. It is produced by
`generate_sample_data.py` from a fixed random seed and contains no
patient, client, or employee information; every identifier, date, rate,
and amount is invented. If you run the tools on real exports, those files
may contain protected or confidential information: keep them out of
version control and handle them according to your organization's
policies.

## Related research

Akther, J. "Health information systems governance in home health
agencies: A managerial framework and post-adoption oversight of
scheduling and cost-control systems," American Journal of Health and
Medical Sciences, 2024.

## License

MIT License. See [LICENSE](LICENSE).
