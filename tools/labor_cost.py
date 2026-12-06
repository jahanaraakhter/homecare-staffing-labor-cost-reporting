"""Labor cost per visit and per service hour, by territory and period.

Each completed visit is costed as actual_hours * the caregiver's
hourly_rate, plus that visit's share of any weekly overtime premium the
caregiver earned (hours above the threshold in a Monday-Sunday week, paid
at rate * multiplier). Costs are grouped by the territory recorded on the
visit and by week or month, with an ALL roll-up row per period.

  cost_per_visit        = labor_cost / completed_visits
  cost_per_service_hour = labor_cost / service_hours

Only direct caregiver wages are modelled; payroll taxes, benefits,
mileage, and administrative overhead are not included.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--caregivers) columns:
  caregiver_id, territory, hire_date, termination_date, hourly_rate,
  weekly_available_hours

Example:
  python tools/labor_cost.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --period month
"""

from collections import defaultdict

import common

COLUMNS = ["period", "territory", "completed_visits", "service_hours",
           "labor_cost", "overtime_premium", "cost_per_visit",
           "cost_per_service_hour"]


def compute(visits, caregivers, period="month", threshold=40.0, multiplier=1.5):
    cost, premium, _ = common.labor_costs(visits, caregivers, threshold, multiplier)
    totals = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for visit in visits:
        if visit["status"] != "completed":
            continue
        key = common.period_key(visit["date"], period)
        for territory in (visit["territory"], "ALL"):
            bucket = totals[(key, territory)]
            bucket[0] += 1
            bucket[1] += visit["actual_hours"]
            bucket[2] += cost[visit["visit_id"]]
            bucket[3] += premium[visit["visit_id"]]
    rows = []
    for key, territory in sorted(totals, key=lambda k: (k[0], common.territory_order(k[1]))):
        count, hours, dollars, extra = totals[(key, territory)]
        rows.append({
            "period": key,
            "territory": territory,
            "completed_visits": count,
            "service_hours": round(hours, 2),
            "labor_cost": round(dollars, 2),
            "overtime_premium": round(extra, 2),
            "cost_per_visit": common.ratio(dollars, count),
            "cost_per_service_hour": common.ratio(dollars, hours),
        })
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--caregivers", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--period", choices=("week", "month"), default="month",
                        help="reporting period (default: month)")
    common.add_overtime_args(parser)
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    common.check_overtime_args(args)
    visits = common.load_visits(args.visits, args.start, args.end)
    caregivers = common.load_caregivers(args.caregivers)
    rows = compute(visits, caregivers, args.period, args.ot_threshold, args.ot_multiplier)
    common.finish(args, rows, COLUMNS, "Labor cost by %s and territory" % args.period)


if __name__ == "__main__":
    common.run(main)
