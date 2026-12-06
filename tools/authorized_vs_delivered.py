"""Authorized versus delivered hours per client (unmet authorized hours).

Compares the weekly hours each client is authorized to receive with the
hours actually delivered (actual_hours of completed visits). The
comparison is made week by week (Monday to Sunday) across the weeks
covered by the visits file, because unused hours in one week are not
assumed to carry over to the next:

  unmet_hours        = sum over weeks of max(0, authorized - delivered)
  unauthorized_hours = hours delivered in weeks with no active authorization

An authorization applies to a week if its date range overlaps any day of
that week. If a client has several rows covering the same week, the last
row in the file wins. Clients with visits but no authorization row are
listed with zero authorized hours.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--authorizations) columns:
  client_id, territory, authorized_hours_per_week,
  auth_start (YYYY-MM-DD), auth_end (YYYY-MM-DD)

Example:
  python tools/authorized_vs_delivered.py --visits sample_data/visits.csv --authorizations sample_data/authorizations.csv --min-unmet 5
"""

from collections import defaultdict
from datetime import timedelta

import common

AUTH_COLUMNS = ["client_id", "territory", "authorized_hours_per_week",
                "auth_start", "auth_end"]
COLUMNS = ["client_id", "territory", "weeks_authorized", "authorized_hours",
           "delivered_hours", "unmet_hours", "delivered_pct",
           "weeks_with_shortfall", "unauthorized_hours"]
WEEK_COLUMNS = ["client_id", "territory", "week_start", "authorized_hours",
                "delivered_hours", "unmet_hours"]


def load_authorizations(path):
    auths = []
    for row in common.read_csv(path, AUTH_COLUMNS):
        start = common.get_date(row, "auth_start")
        end = common.get_date(row, "auth_end")
        if end < start:
            raise common.InputError("%s: auth_end is before auth_start" % row["_where"])
        auths.append({
            "client_id": common.get_text(row, "client_id"),
            "territory": common.get_text(row, "territory"),
            "hours": common.get_number(row, "authorized_hours_per_week"),
            "start": start,
            "end": end,
        })
    return auths


def compute(visits, auths):
    """Return (per-client summary rows, per-client-week rows)."""
    weeks = common.weeks_in_window(visits)
    delivered = defaultdict(float)
    territory = {}
    for visit in visits:
        territory.setdefault(visit["client_id"], visit["territory"])
        if visit["status"] == "completed":
            delivered[(visit["client_id"], visit["week"])] += visit["actual_hours"]
    authorized = defaultdict(dict)
    for auth in auths:
        territory[auth["client_id"]] = auth["territory"]
        authorized[auth["client_id"]]  # make sure the client is listed
        for week in weeks:
            if auth["start"] <= week + timedelta(days=6) and auth["end"] >= week:
                authorized[auth["client_id"]][week] = auth["hours"]
    summary, weekly = [], []
    for client in sorted(territory):
        totals = {"auth": 0.0, "deliv": 0.0, "unmet": 0.0, "extra": 0.0}
        short_weeks = 0
        client_weeks = authorized.get(client, {})
        for week in weeks:
            done = delivered.get((client, week), 0.0)
            if week not in client_weeks:
                totals["extra"] += done
                continue
            allowed = client_weeks[week]
            unmet = max(0.0, allowed - done)
            totals["auth"] += allowed
            totals["deliv"] += done
            totals["unmet"] += unmet
            short_weeks += unmet > 0
            weekly.append({
                "client_id": client, "territory": territory[client],
                "week_start": week.isoformat(), "authorized_hours": round(allowed, 2),
                "delivered_hours": round(done, 2), "unmet_hours": round(unmet, 2),
            })
        summary.append({
            "client_id": client,
            "territory": territory[client],
            "weeks_authorized": len(client_weeks),
            "authorized_hours": round(totals["auth"], 2),
            "delivered_hours": round(totals["deliv"], 2),
            "unmet_hours": round(totals["unmet"], 2),
            "delivered_pct": common.pct(totals["deliv"], totals["auth"]),
            "weeks_with_shortfall": short_weeks,
            "unauthorized_hours": round(totals["extra"], 2),
        })
    summary.sort(key=lambda r: (-r["unmet_hours"], r["client_id"]))
    return summary, weekly


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--authorizations", required=True, metavar="CSV",
                        help="client authorizations file")
    parser.add_argument("--min-unmet", type=float, default=0.0, metavar="HOURS",
                        help="only list clients with at least this many unmet hours")
    parser.add_argument("--by-week", action="store_true",
                        help="output one row per client per week instead of a summary")
    common.add_range_args(parser)
    common.add_output_args(parser)
    args = parser.parse_args()
    visits = common.load_visits(args.visits, args.start, args.end)
    summary, weekly = compute(visits, load_authorizations(args.authorizations))
    if args.by_week:
        keep = {r["client_id"] for r in summary if r["unmet_hours"] >= args.min_unmet}
        rows = [r for r in weekly if r["client_id"] in keep]
        common.finish(args, rows, WEEK_COLUMNS, "Authorized vs. delivered hours by week")
    else:
        rows = [r for r in summary if r["unmet_hours"] >= args.min_unmet]
        common.finish(args, rows, COLUMNS, "Authorized vs. delivered hours per client")


if __name__ == "__main__":
    common.run(main)
