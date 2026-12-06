"""Missed-visit report: missed-visit rate and reasons by caregiver or territory.

Groups scheduled visits by caregiver (default), territory, or missed
reason and reports how many were missed, the missed-visit rate, the hours
that went undelivered, and the breakdown of recorded reasons. With
--detail the individual missed visits are listed instead.

Input (--visits) columns:
  visit_id, visit_date (YYYY-MM-DD), territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason

A missed visit with a blank missed_reason is reported as "unspecified".

Example:
  python tools/missed_visits.py --visits sample_data/visits.csv --by territory
"""

from collections import Counter, defaultdict

import common

GROUP_COLUMNS = ["scheduled_visits", "missed_visits", "missed_rate_pct",
                 "missed_hours", "top_reason", "reason_breakdown"]
REASON_COLUMNS = ["missed_reason", "missed_visits", "share_of_missed_pct", "missed_hours"]
DETAIL_COLUMNS = ["visit_id", "visit_date", "territory", "caregiver_id",
                  "client_id", "scheduled_hours", "missed_reason"]


def by_group(visits, field):
    """Missed-visit rate per caregiver_id or territory, worst first."""
    scheduled = Counter()
    hours = defaultdict(float)
    reasons = defaultdict(Counter)
    for visit in visits:
        key = visit[field]
        scheduled[key] += 1
        if visit["status"] == "missed":
            hours[key] += visit["scheduled_hours"]
            reasons[key][visit["missed_reason"]] += 1
    rows = []
    for key in scheduled:
        ranked = sorted(reasons[key].items(), key=lambda item: (-item[1], item[0]))
        missed = sum(reasons[key].values())
        rows.append({
            field: key,
            "scheduled_visits": scheduled[key],
            "missed_visits": missed,
            "missed_rate_pct": common.pct(missed, scheduled[key]),
            "missed_hours": round(hours[key], 2),
            "top_reason": ranked[0][0] if ranked else "",
            "reason_breakdown": "; ".join("%s=%d" % item for item in ranked),
        })
    rows.sort(key=lambda r: (-r["missed_rate_pct"], -r["missed_visits"], r[field]))
    return rows


def by_reason(visits):
    """Count of missed visits per reason, most frequent first."""
    counts = Counter()
    hours = defaultdict(float)
    for visit in visits:
        if visit["status"] == "missed":
            counts[visit["missed_reason"]] += 1
            hours[visit["missed_reason"]] += visit["scheduled_hours"]
    total = sum(counts.values())
    return [{
        "missed_reason": reason,
        "missed_visits": count,
        "share_of_missed_pct": common.pct(count, total),
        "missed_hours": round(hours[reason], 2),
    } for reason, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def detail(visits):
    rows = [{
        "visit_id": v["visit_id"], "visit_date": v["date"].isoformat(),
        "territory": v["territory"], "caregiver_id": v["caregiver_id"],
        "client_id": v["client_id"], "scheduled_hours": v["scheduled_hours"],
        "missed_reason": v["missed_reason"],
    } for v in visits if v["status"] == "missed"]
    rows.sort(key=lambda r: (r["visit_date"], r["visit_id"]))
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--by", choices=("caregiver", "territory", "reason"),
                        default="caregiver", help="grouping (default: caregiver)")
    parser.add_argument("--detail", action="store_true",
                        help="list each missed visit instead of a summary")
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    visits = common.load_visits(args.visits, args.start, args.end)
    if args.detail:
        common.finish(args, detail(visits), DETAIL_COLUMNS, "Missed visits")
    elif args.by == "reason":
        common.finish(args, by_reason(visits), REASON_COLUMNS, "Missed visits by reason")
    else:
        field = "caregiver_id" if args.by == "caregiver" else "territory"
        common.finish(args, by_group(visits, field), [field] + GROUP_COLUMNS,
                      "Missed visits by %s" % args.by)


if __name__ == "__main__":
    common.run(main)
