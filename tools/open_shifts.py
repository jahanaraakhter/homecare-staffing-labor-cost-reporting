"""Open-shift tracker: unfilled shifts, how long they have been open, and fill rate.

Lists every shift whose status is "open", with the number of days it has
been posted and the number of days left until the shift, measured from
the --as-of date. Urgency is:

  past_due  the shift date is before the as-of date and it was never filled
  urgent    the shift is within --urgent-days of the as-of date (default 2)
  upcoming  anything later

With --summary the output is one row per territory (plus ALL) showing the
fill rate, open hours, and the average number of days taken to fill.

If --as-of is not given, the latest posted_date or filled_date in the
file is used, i.e. the last day on which the file records any activity.

Input (--shifts) columns:
  shift_id, shift_date (YYYY-MM-DD), territory, client_id, hours,
  posted_date (YYYY-MM-DD), status (open|filled),
  filled_date (blank if open), caregiver_id (blank if open)

Example:
  python tools/open_shifts.py --shifts sample_data/shifts.csv --summary
"""

from collections import defaultdict

import common

SHIFT_COLUMNS = ["shift_id", "shift_date", "territory", "client_id", "hours",
                 "posted_date", "status", "filled_date", "caregiver_id"]
COLUMNS = ["shift_id", "shift_date", "territory", "client_id", "hours",
           "posted_date", "days_open", "days_until_shift", "urgency"]
SUMMARY_COLUMNS = ["territory", "total_shifts", "filled_shifts", "open_shifts",
                   "past_due_open_shifts", "fill_rate_pct", "open_hours",
                   "avg_days_to_fill"]
URGENCY_ORDER = {"past_due": 0, "urgent": 1, "upcoming": 2}


def load_shifts(path):
    shifts = []
    for row in common.read_csv(path, SHIFT_COLUMNS):
        status = common.get_text(row, "status").lower()
        if status not in ("open", "filled"):
            raise common.InputError("%s: status must be open or filled, got '%s'"
                                    % (row["_where"], row["status"]))
        posted = common.get_date(row, "posted_date")
        filled = common.get_date(row, "filled_date", required=(status == "filled"))
        if status == "filled" and filled < posted:
            raise common.InputError("%s: filled_date is before posted_date" % row["_where"])
        shifts.append({
            "shift_id": common.get_text(row, "shift_id"),
            "shift_date": common.get_date(row, "shift_date"),
            "territory": common.get_text(row, "territory"),
            "client_id": row.get("client_id", ""),
            "hours": common.get_number(row, "hours"),
            "posted_date": posted,
            "status": status,
            "filled_date": filled if status == "filled" else None,
        })
    return shifts


def default_as_of(shifts):
    return max(max(s["posted_date"], s["filled_date"] or s["posted_date"]) for s in shifts)


def open_list(shifts, as_of, urgent_days=2):
    """One row per open shift, most urgent first."""
    rows = []
    for shift in shifts:
        if shift["status"] != "open":
            continue
        until = (shift["shift_date"] - as_of).days
        urgency = "past_due" if until < 0 else ("urgent" if until <= urgent_days else "upcoming")
        rows.append({
            "shift_id": shift["shift_id"],
            "shift_date": shift["shift_date"].isoformat(),
            "territory": shift["territory"],
            "client_id": shift["client_id"],
            "hours": shift["hours"],
            "posted_date": shift["posted_date"].isoformat(),
            "days_open": max(0, (as_of - shift["posted_date"]).days),
            "days_until_shift": until,
            "urgency": urgency,
        })
    rows.sort(key=lambda r: (URGENCY_ORDER[r["urgency"]], r["shift_date"], r["shift_id"]))
    return rows


def summarize(shifts, as_of):
    """Fill rate and open hours per territory, with an ALL row."""
    groups = defaultdict(list)
    for shift in shifts:
        groups[shift["territory"]].append(shift)
        groups["ALL"].append(shift)
    rows = []
    for territory in sorted(groups, key=common.territory_order):
        items = groups[territory]
        open_items = [s for s in items if s["status"] == "open"]
        fill_days = [(s["filled_date"] - s["posted_date"]).days
                     for s in items if s["status"] == "filled"]
        rows.append({
            "territory": territory,
            "total_shifts": len(items),
            "filled_shifts": len(fill_days),
            "open_shifts": len(open_items),
            "past_due_open_shifts": sum(s["shift_date"] < as_of for s in open_items),
            "fill_rate_pct": common.pct(len(fill_days), len(items)),
            "open_hours": round(sum(s["hours"] for s in open_items), 2),
            "avg_days_to_fill": common.ratio(sum(fill_days), len(fill_days)),
        })
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--shifts", required=True, metavar="CSV", help="shifts file")
    parser.add_argument("--as-of", type=common.date_arg, metavar="YYYY-MM-DD",
                        help="reference date (default: latest posted or filled date in the file)")
    parser.add_argument("--urgent-days", type=int, default=2, metavar="N",
                        help="open shifts within N days of the as-of date are 'urgent' (default: 2)")
    parser.add_argument("--territory", help="only include this territory")
    parser.add_argument("--summary", action="store_true",
                        help="output fill-rate summary by territory instead of the open-shift list")
    common.add_output_args(parser)
    args = parser.parse_args()
    shifts = load_shifts(args.shifts)
    as_of = args.as_of or default_as_of(shifts)
    if args.territory:
        shifts = [s for s in shifts if s["territory"] == args.territory]
        if not shifts:
            raise common.InputError("no shifts found for territory '%s'" % args.territory)
    if args.summary:
        common.finish(args, summarize(shifts, as_of), SUMMARY_COLUMNS,
                      "Shift fill summary as of %s" % as_of)
    else:
        common.finish(args, open_list(shifts, as_of, args.urgent_days), COLUMNS,
                      "Open shifts as of %s" % as_of)


if __name__ == "__main__":
    common.run(main)
