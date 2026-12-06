"""Visit coverage rate: completed versus scheduled visits by period and territory.

Every row in the visits file is a scheduled visit. Coverage rate is the
share of scheduled visits whose status is "completed". Rows are produced
for each period (week or month) and territory, plus an ALL roll-up row
per period. Weeks start on Monday and are labelled by that Monday's date.

Input (--visits) columns:
  visit_id, visit_date (YYYY-MM-DD), territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason

Example:
  python tools/visit_coverage.py --visits sample_data/visits.csv --format markdown
"""

from collections import defaultdict

import common

COLUMNS = ["period", "territory", "scheduled_visits", "completed_visits",
           "missed_visits", "coverage_rate_pct", "scheduled_hours",
           "delivered_hours", "meets_target"]


def compute(visits, period="week", target=95.0):
    """Return coverage rows per (period, territory) with ALL roll-ups."""
    totals = defaultdict(lambda: [0, 0, 0.0, 0.0])
    for visit in visits:
        key = common.period_key(visit["date"], period)
        for territory in (visit["territory"], "ALL"):
            bucket = totals[(key, territory)]
            bucket[0] += 1
            bucket[1] += visit["status"] == "completed"
            bucket[2] += visit["scheduled_hours"]
            bucket[3] += visit["actual_hours"]
    rows = []
    for key, territory in sorted(totals, key=lambda k: (k[0], common.territory_order(k[1]))):
        scheduled, completed, sched_hours, delivered = totals[(key, territory)]
        rate = common.pct(completed, scheduled)
        rows.append({
            "period": key,
            "territory": territory,
            "scheduled_visits": scheduled,
            "completed_visits": completed,
            "missed_visits": scheduled - completed,
            "coverage_rate_pct": rate,
            "scheduled_hours": round(sched_hours, 2),
            "delivered_hours": round(delivered, 2),
            "meets_target": "yes" if rate >= target else "no",
        })
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--period", choices=("week", "month"), default="week",
                        help="reporting period (default: week)")
    parser.add_argument("--target", type=float, default=95.0, metavar="PCT",
                        help="coverage target used for the meets_target column (default: 95)")
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    visits = common.load_visits(args.visits, args.start, args.end)
    rows = compute(visits, args.period, args.target)
    common.finish(args, rows, COLUMNS, "Visit coverage by %s and territory" % args.period)


if __name__ == "__main__":
    common.run(main)
