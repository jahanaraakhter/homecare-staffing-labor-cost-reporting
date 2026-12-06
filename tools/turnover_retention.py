"""Caregiver turnover and retention rate by period, from a roster file.

For each month, quarter, or year between --start and --end:

  headcount_start   caregivers hired before the period began and not
                    terminated before it began
  hires             hire_date falls inside the period
  terminations      termination_date falls inside the period
  headcount_end     headcount_start + hires - terminations
  turnover_rate_pct terminations / average of start and end headcount
  retention_rate_pct share of the headcount_start group still employed at
                    the end of the period (blank when headcount_start is 0)

termination_date is treated as the last day of employment. The default
range runs from the earliest hire date to the latest date in the file;
the first and last periods are clipped to that range, so they may be
partial.

Input (--roster) columns:
  caregiver_id, territory, hire_date (YYYY-MM-DD),
  termination_date (YYYY-MM-DD, blank if still employed)
Extra columns such as hourly_rate are ignored.

Example:
  python tools/turnover_retention.py --roster sample_data/caregivers.csv --period quarter
"""

from datetime import date, timedelta

import common

COLUMNS = ["period", "period_start", "period_end", "headcount_start", "hires",
           "terminations", "headcount_end", "average_headcount",
           "turnover_rate_pct", "retention_rate_pct"]


def period_bounds(day, period):
    """First and last day of the month, quarter, or year containing day."""
    if period == "year":
        return date(day.year, 1, 1), date(day.year, 12, 31)
    span = 1 if period == "month" else 3
    first_month = (day.month - 1) // span * span + 1
    start = date(day.year, first_month, 1)
    next_month = first_month + span
    following = date(day.year + 1, 1, 1) if next_month > 12 else date(day.year, next_month, 1)
    return start, following - timedelta(days=1)


def window_stats(people, start, end):
    """Turnover figures for one window of dates (inclusive)."""
    at_start = [p for p in people if p["hire_date"] < start
                and (p["termination_date"] is None or p["termination_date"] >= start)]
    hires = sum(start <= p["hire_date"] <= end for p in people)
    terminations = sum(p["termination_date"] is not None
                       and start <= p["termination_date"] <= end for p in people)
    retained = sum(p["termination_date"] is None or p["termination_date"] > end
                   for p in at_start)
    head_end = len(at_start) + hires - terminations
    average = (len(at_start) + head_end) / 2.0
    return {
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "headcount_start": len(at_start),
        "hires": hires,
        "terminations": terminations,
        "headcount_end": head_end,
        "average_headcount": round(average, 1),
        "turnover_rate_pct": common.pct(terminations, average),
        "retention_rate_pct": common.pct(retained, len(at_start)) if at_start else "",
    }


def compute(people, period="quarter", start=None, end=None):
    people = list(people)
    dates = [p["hire_date"] for p in people]
    dates += [p["termination_date"] for p in people if p["termination_date"]]
    start = start or min(dates)
    end = end or max(dates)
    if start > end:
        raise common.InputError("--start must not be after --end")
    rows = []
    cursor = start
    while cursor <= end:
        first, last = period_bounds(cursor, period)
        row = {"period": common.period_key(cursor, period)}
        row.update(window_stats(people, max(first, start), min(last, end)))
        rows.append(row)
        cursor = last + timedelta(days=1)
    return rows


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--roster", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--period", choices=("month", "quarter", "year"),
                        default="quarter", help="reporting period (default: quarter)")
    parser.add_argument("--start", type=common.date_arg, metavar="YYYY-MM-DD",
                        help="first day to report (default: earliest hire date)")
    parser.add_argument("--end", type=common.date_arg, metavar="YYYY-MM-DD",
                        help="last day to report (default: latest date in the file)")
    parser.add_argument("--territory", help="only include caregivers in this territory")
    common.add_output_args(parser)
    args = parser.parse_args()
    people = list(common.load_caregivers(args.roster, need_pay=False).values())
    if args.territory:
        people = [p for p in people if p["territory"] == args.territory]
        if not people:
            raise common.InputError("no caregivers found for territory '%s'" % args.territory)
    rows = compute(people, args.period, args.start, args.end)
    common.finish(args, rows, COLUMNS, "Caregiver turnover and retention by %s" % args.period)


if __name__ == "__main__":
    common.run(main)
