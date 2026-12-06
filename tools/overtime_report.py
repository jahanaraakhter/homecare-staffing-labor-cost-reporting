"""Overtime report: hours over the weekly threshold and overtime cost per caregiver.

Totals each caregiver's worked hours (actual_hours of completed visits)
per Monday-Sunday week. Hours above the threshold (default 40) are
overtime.

  overtime_cost    = overtime_hours * hourly_rate * multiplier
  overtime_premium = overtime_hours * hourly_rate * (multiplier - 1)

The premium is the extra amount paid compared with covering the same
hours at the base rate. By default only caregiver-weeks with overtime are
listed; use --all-weeks to list every caregiver-week.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--caregivers) columns:
  caregiver_id, territory, hire_date, termination_date, hourly_rate,
  weekly_available_hours

Example:
  python tools/overtime_report.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv
"""

import common

COLUMNS = ["week_start", "caregiver_id", "territory", "hours_worked",
           "regular_hours", "overtime_hours", "hourly_rate", "overtime_cost",
           "overtime_premium"]


def compute(visits, caregivers, threshold=40.0, multiplier=1.5, all_weeks=False):
    _, _, weeks = common.labor_costs(visits, caregivers, threshold, multiplier)
    rows = []
    for week in weeks:
        if week["overtime_hours"] <= 0 and not all_weeks:
            continue
        rows.append({
            "week_start": week["week"].isoformat(),
            "caregiver_id": week["caregiver_id"],
            "territory": week["territory"],
            "hours_worked": round(week["hours"], 2),
            "regular_hours": round(week["regular_hours"], 2),
            "overtime_hours": round(week["overtime_hours"], 2),
            "hourly_rate": round(week["hourly_rate"], 2),
            "overtime_cost": round(week["overtime_cost"], 2),
            "overtime_premium": round(week["overtime_premium"], 2),
        })
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--caregivers", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--all-weeks", action="store_true",
                        help="include caregiver-weeks without overtime")
    common.add_overtime_args(parser)
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    common.check_overtime_args(args)
    visits = common.load_visits(args.visits, args.start, args.end)
    caregivers = common.load_caregivers(args.caregivers)
    rows = compute(visits, caregivers, args.ot_threshold, args.ot_multiplier, args.all_weeks)
    common.finish(args, rows, COLUMNS, "Overtime by caregiver and week")


if __name__ == "__main__":
    common.run(main)
