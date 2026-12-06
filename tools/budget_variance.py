"""Budget versus actual labor cost variance by month and territory.

Actual labor cost is calculated from the visits and roster files in the
same way as labor_cost.py (base pay for completed visits plus weekly
overtime premium) and compared with the budget file.

  variance     = actual_labor_cost - budgeted_labor_cost
  variance_pct = variance / budgeted_labor_cost * 100

Status is "over" or "under" when the variance is outside +/- --tolerance
percent (default 2), "on_budget" inside it, and "no_budget" when actual
cost exists for a month and territory with no budget row. An ALL row per
month totals the territories. Only months present in the visits data
(after --start/--end) or the budget file are reported; a budget month with
no visits shows zero actual cost.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--caregivers) columns:
  caregiver_id, territory, hire_date, termination_date, hourly_rate,
  weekly_available_hours
Input (--budget) columns:
  period (YYYY-MM), territory, budgeted_labor_cost

Example:
  python tools/budget_variance.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --budget sample_data/budget.csv
"""

import re
from collections import defaultdict

import common

BUDGET_COLUMNS = ["period", "territory", "budgeted_labor_cost"]
COLUMNS = ["period", "territory", "budgeted_labor_cost", "actual_labor_cost",
           "variance", "variance_pct", "status"]


def load_budget(path):
    budget = {}
    for row in common.read_csv(path, BUDGET_COLUMNS):
        period = common.get_text(row, "period")
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
            raise common.InputError("%s: period must be YYYY-MM, got '%s'"
                                    % (row["_where"], period))
        key = (period, common.get_text(row, "territory"))
        if key in budget:
            raise common.InputError("%s: duplicate budget row for %s %s"
                                    % (row["_where"], key[0], key[1]))
        budget[key] = common.get_number(row, "budgeted_labor_cost")
    return budget


def compute(visits, caregivers, budget, threshold=40.0, multiplier=1.5, tolerance=2.0):
    cost, _, _ = common.labor_costs(visits, caregivers, threshold, multiplier)
    actual = defaultdict(float)
    for visit in visits:
        if visit["status"] == "completed":
            month = common.period_key(visit["date"], "month")
            actual[(month, visit["territory"])] += cost[visit["visit_id"]]
            actual[(month, "ALL")] += cost[visit["visit_id"]]
    planned_total = {}
    for (period, _), amount in budget.items():
        planned_total[period] = planned_total.get(period, 0.0) + amount
    keys = set(actual) | set(budget) | {(period, "ALL") for period in planned_total}
    entries = [(period, territory,
                planned_total.get(period) if territory == "ALL"
                else budget.get((period, territory)),
                actual.get((period, territory), 0.0)) for period, territory in keys]
    rows = []
    for period, territory, planned, spent in sorted(
            entries, key=lambda e: (e[0], common.territory_order(e[1]))):
        row = {"period": period, "territory": territory,
               "budgeted_labor_cost": "", "actual_labor_cost": round(spent, 2),
               "variance": "", "variance_pct": "", "status": "no_budget"}
        if planned is not None:
            variance = spent - planned
            share = common.pct(variance, planned)
            row.update({
                "budgeted_labor_cost": round(planned, 2),
                "variance": round(variance, 2),
                "variance_pct": share,
                "status": ("on_budget" if abs(share) <= tolerance and planned
                           else "over" if variance > 0 else "under" if variance < 0
                           else "on_budget"),
            })
        rows.append(row)
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--caregivers", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--budget", required=True, metavar="CSV", help="budget file")
    parser.add_argument("--tolerance", type=float, default=2.0, metavar="PCT",
                        help="variance within +/- PCT counts as on budget (default: 2)")
    common.add_overtime_args(parser)
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    common.check_overtime_args(args)
    if args.tolerance < 0:
        raise common.InputError("--tolerance must not be negative")
    visits = common.load_visits(args.visits, args.start, args.end)
    caregivers = common.load_caregivers(args.caregivers)
    rows = compute(visits, caregivers, load_budget(args.budget),
                   args.ot_threshold, args.ot_multiplier, args.tolerance)
    common.finish(args, rows, COLUMNS, "Budget vs. actual labor cost")


if __name__ == "__main__":
    common.run(main)
