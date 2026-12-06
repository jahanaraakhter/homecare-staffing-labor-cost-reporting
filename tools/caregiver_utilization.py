"""Caregiver utilization: worked hours versus available hours.

For every week (Monday-Sunday) covered by the visits file, a caregiver is
counted as available if they were employed on at least one day of that
week according to the roster. Available hours are weekly_available_hours
for each such week; worked hours are actual_hours of completed visits.

  utilization_pct = worked_hours / available_hours * 100

Caregivers are flagged "under" below --low (default 60), "over" above
--high (default 100), otherwise "within". Employed caregivers with no
completed visits appear with 0 percent utilization. Partial weeks at hire
or termination are counted as full weeks of availability.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--caregivers) columns:
  caregiver_id, territory, hire_date, termination_date, hourly_rate,
  weekly_available_hours

Example:
  python tools/caregiver_utilization.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --format markdown
"""

from collections import defaultdict
from datetime import timedelta

import common

COLUMNS = ["caregiver_id", "territory", "weeks_available", "available_hours",
           "worked_hours", "utilization_pct", "status"]
WEEK_COLUMNS = ["caregiver_id", "territory", "week_start", "available_hours",
                "worked_hours", "utilization_pct", "status"]


def classify(rate, low, high):
    if rate < low:
        return "under"
    return "over" if rate > high else "within"


def compute(visits, caregivers, low=60.0, high=100.0):
    """Return (per-caregiver rows, per-caregiver-week rows)."""
    weeks = common.weeks_in_window(visits)
    worked = defaultdict(float)
    for visit in visits:
        if visit["status"] == "completed":
            if visit["caregiver_id"] not in caregivers:
                raise common.InputError(
                    "caregiver '%s' has visits but is not in the roster file"
                    % visit["caregiver_id"])
            worked[(visit["caregiver_id"], visit["week"])] += visit["actual_hours"]
    summary, weekly = [], []
    for caregiver_id in sorted(caregivers):
        person = caregivers[caregiver_id]
        available = person["weekly_available_hours"]
        active = [w for w in weeks
                  if common.employed_during(person, w, w + timedelta(days=6))
                  or worked.get((caregiver_id, w))]
        if not active:
            continue
        total = 0.0
        for week in active:
            hours = worked.get((caregiver_id, week), 0.0)
            total += hours
            rate = common.pct(hours, available)
            weekly.append({
                "caregiver_id": caregiver_id, "territory": person["territory"],
                "week_start": week.isoformat(), "available_hours": round(available, 2),
                "worked_hours": round(hours, 2), "utilization_pct": rate,
                "status": classify(rate, low, high),
            })
        rate = common.pct(total, available * len(active))
        summary.append({
            "caregiver_id": caregiver_id,
            "territory": person["territory"],
            "weeks_available": len(active),
            "available_hours": round(available * len(active), 2),
            "worked_hours": round(total, 2),
            "utilization_pct": rate,
            "status": classify(rate, low, high),
        })
    return summary, weekly


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--caregivers", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--low", type=float, default=60.0, metavar="PCT",
                        help="below this utilization a caregiver is 'under' (default: 60)")
    parser.add_argument("--high", type=float, default=100.0, metavar="PCT",
                        help="above this utilization a caregiver is 'over' (default: 100)")
    parser.add_argument("--by-week", action="store_true",
                        help="output one row per caregiver per week")
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    if args.low > args.high:
        raise common.InputError("--low must not be greater than --high")
    visits = common.load_visits(args.visits, args.start, args.end)
    caregivers = common.load_caregivers(args.caregivers)
    summary, weekly = compute(visits, caregivers, args.low, args.high)
    if args.by_week:
        common.finish(args, weekly, WEEK_COLUMNS, "Caregiver utilization by week")
    else:
        common.finish(args, summary, COLUMNS, "Caregiver utilization")


if __name__ == "__main__":
    common.run(main)
