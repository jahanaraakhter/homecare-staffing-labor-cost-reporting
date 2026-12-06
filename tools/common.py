"""Shared helpers for the home care staffing and labor-cost reporting tools.

This module holds the code every tool needs: CSV loading with validation,
date and period handling, the labor-cost model (regular pay plus overtime
premium), and output rendering as CSV, JSON, or Markdown.

Input files understood here:

visits CSV
    visit_id, visit_date (YYYY-MM-DD), territory, client_id, caregiver_id,
    scheduled_hours, actual_hours, status (completed|missed), missed_reason

caregiver roster CSV
    caregiver_id, territory, hire_date, termination_date (blank if active),
    hourly_rate, weekly_available_hours
"""

import argparse
import csv
import io
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

VISIT_COLUMNS = [
    "visit_id", "visit_date", "territory", "client_id", "caregiver_id",
    "scheduled_hours", "actual_hours", "status", "missed_reason",
]
ROSTER_COLUMNS = ["caregiver_id", "territory", "hire_date", "termination_date"]
PAY_COLUMNS = ["hourly_rate", "weekly_available_hours"]
VISIT_STATUSES = ("completed", "missed")


class InputError(Exception):
    """Raised when an input file or argument cannot be used."""


# ---------------------------------------------------------------- arguments

def date_arg(text):
    """argparse type for YYYY-MM-DD dates."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(
            "invalid date '%s' (expected YYYY-MM-DD)" % text)


def make_parser(doc):
    """Build a parser whose description is the tool's module docstring."""
    return argparse.ArgumentParser(
        description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)


def add_range_args(parser):
    parser.add_argument("--start", type=date_arg, metavar="YYYY-MM-DD",
                        help="ignore visits before this date")
    parser.add_argument("--end", type=date_arg, metavar="YYYY-MM-DD",
                        help="ignore visits after this date")


def add_output_args(parser, default="csv", choices=("csv", "json", "markdown")):
    parser.add_argument("--format", choices=choices, default=default,
                        help="output format (default: %(default)s)")
    parser.add_argument("--output", metavar="FILE",
                        help="write the report to FILE instead of stdout")


def add_overtime_args(parser):
    parser.add_argument("--ot-threshold", type=float, default=40.0, metavar="HOURS",
                        help="weekly hours after which overtime applies (default: 40)")
    parser.add_argument("--ot-multiplier", type=float, default=1.5, metavar="X",
                        help="overtime pay multiplier (default: 1.5)")


def check_overtime_args(args):
    if args.ot_threshold < 0:
        raise InputError("--ot-threshold must not be negative")
    if args.ot_multiplier < 1:
        raise InputError("--ot-multiplier must be 1.0 or greater")


def run(main):
    """Run a tool's main(), turning InputError into a clean non-zero exit."""
    try:
        main()
    except InputError as exc:
        print("error: %s" % exc, file=sys.stderr)
        sys.exit(2)


# ------------------------------------------------------------------ reading

def read_csv(path, required):
    """Read a CSV into a list of dicts, checking the required columns exist."""
    rows = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise InputError("%s: file is empty" % path)
            fields = [(name or "").strip() for name in reader.fieldnames]
            missing = [col for col in required if col not in fields]
            if missing:
                raise InputError("%s: missing required column(s): %s"
                                 % (path, ", ".join(missing)))
            for number, raw in enumerate(reader, start=2):
                row = {}
                for key, value in raw.items():
                    if key is not None:
                        row[key.strip()] = (value or "").strip() if isinstance(value, str) else ""
                if not any(row.values()):
                    continue
                row["_where"] = "%s line %d" % (path, number)
                rows.append(row)
    except FileNotFoundError:
        raise InputError("file not found: %s" % path)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InputError("cannot read %s: %s" % (path, exc))
    if not rows:
        raise InputError("%s: no data rows" % path)
    return rows


def get_text(row, column):
    value = row.get(column, "")
    if not value:
        raise InputError("%s: column '%s' is empty" % (row["_where"], column))
    return value


def get_date(row, column, required=True):
    value = row.get(column, "")
    if not value:
        if required:
            raise InputError("%s: column '%s' is empty" % (row["_where"], column))
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise InputError("%s: column '%s' has invalid date '%s' (expected YYYY-MM-DD)"
                         % (row["_where"], column, value))


def get_number(row, column, required=True):
    value = row.get(column, "")
    if not value:
        if required:
            raise InputError("%s: column '%s' is empty" % (row["_where"], column))
        return 0.0
    try:
        number = float(value)
    except ValueError:
        raise InputError("%s: column '%s' has non-numeric value '%s'"
                         % (row["_where"], column, value))
    if number < 0 or number != number or number in (float("inf"),):
        raise InputError("%s: column '%s' must be a non-negative number, got '%s'"
                         % (row["_where"], column, value))
    return number


def load_visits(path, start=None, end=None):
    """Load and validate the visits file, optionally limited to a date range."""
    if start and end and start > end:
        raise InputError("--start must not be after --end")
    visits = []
    seen = set()
    for row in read_csv(path, VISIT_COLUMNS):
        visit_id = get_text(row, "visit_id")
        if visit_id in seen:
            raise InputError("%s: duplicate visit_id '%s'" % (row["_where"], visit_id))
        seen.add(visit_id)
        status = get_text(row, "status").lower()
        if status not in VISIT_STATUSES:
            raise InputError("%s: status must be one of %s, got '%s'"
                             % (row["_where"], "/".join(VISIT_STATUSES), row["status"]))
        day = get_date(row, "visit_date")
        if (start and day < start) or (end and day > end):
            continue
        completed = status == "completed"
        visits.append({
            "visit_id": visit_id,
            "date": day,
            "week": week_start(day),
            "territory": get_text(row, "territory"),
            "client_id": get_text(row, "client_id"),
            "caregiver_id": get_text(row, "caregiver_id"),
            "scheduled_hours": get_number(row, "scheduled_hours"),
            "actual_hours": get_number(row, "actual_hours") if completed else 0.0,
            "status": status,
            "missed_reason": "" if completed else (row.get("missed_reason") or "unspecified"),
        })
    if not visits:
        raise InputError("%s: no visits in the selected date range" % path)
    return visits


def load_caregivers(path, need_pay=True):
    """Load the roster as {caregiver_id: record}. Pay columns are optional
    for tools that only need hire and termination dates."""
    required = ROSTER_COLUMNS + (PAY_COLUMNS if need_pay else [])
    roster = {}
    for row in read_csv(path, required):
        caregiver_id = get_text(row, "caregiver_id")
        if caregiver_id in roster:
            raise InputError("%s: duplicate caregiver_id '%s'" % (row["_where"], caregiver_id))
        hired = get_date(row, "hire_date")
        terminated = get_date(row, "termination_date", required=False)
        if terminated and terminated < hired:
            raise InputError("%s: termination_date is before hire_date" % row["_where"])
        record = {
            "caregiver_id": caregiver_id,
            "territory": get_text(row, "territory"),
            "hire_date": hired,
            "termination_date": terminated,
        }
        if need_pay:
            record["hourly_rate"] = get_number(row, "hourly_rate")
            record["weekly_available_hours"] = get_number(row, "weekly_available_hours")
        roster[caregiver_id] = record
    return roster


# ------------------------------------------------------------ dates, maths

def week_start(day):
    """Monday of the week containing day."""
    return day - timedelta(days=day.weekday())


def period_key(day, period):
    if period == "week":
        return week_start(day).isoformat()
    if period == "month":
        return "%04d-%02d" % (day.year, day.month)
    if period == "quarter":
        return "%04d-Q%d" % (day.year, (day.month - 1) // 3 + 1)
    return "%04d" % day.year


def weeks_in_window(visits):
    """All week-start Mondays from the first to the last visit week."""
    first = min(v["week"] for v in visits)
    last = max(v["week"] for v in visits)
    weeks = []
    while first <= last:
        weeks.append(first)
        first += timedelta(days=7)
    return weeks


def employed_during(caregiver, start, end):
    """True if the caregiver was employed on any day from start to end."""
    if caregiver["hire_date"] > end:
        return False
    terminated = caregiver["termination_date"]
    return terminated is None or terminated >= start


def pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def ratio(amount, units):
    return round(amount / units, 2) if units else 0.0


def territory_order(name):
    """Sort key that keeps the ALL roll-up row after named territories."""
    return (name == "ALL", name)


def labor_costs(visits, caregivers, threshold=40.0, multiplier=1.5):
    """Cost every completed visit.

    Hours are totalled per caregiver per Monday-Sunday week. Hours above
    `threshold` are overtime, paid at rate * multiplier. The overtime
    premium (the extra pay above the base rate) is spread across that
    caregiver's visits in the week in proportion to hours, so each visit
    carries base pay plus its share of the premium.

    Returns (visit_cost, visit_premium, week_rows) where the first two map
    visit_id to dollars and week_rows has one dict per caregiver-week.
    """
    groups = defaultdict(list)
    for visit in visits:
        if visit["status"] == "completed":
            groups[(visit["week"], visit["caregiver_id"])].append(visit)
    visit_cost, visit_premium, week_rows = {}, {}, []
    for (week, caregiver_id), items in sorted(groups.items()):
        if caregiver_id not in caregivers:
            raise InputError("caregiver '%s' has visits but is not in the roster file"
                             % caregiver_id)
        rate = caregivers[caregiver_id]["hourly_rate"]
        hours = sum(v["actual_hours"] for v in items)
        overtime = max(0.0, hours - threshold)
        premium = overtime * rate * (multiplier - 1.0)
        for visit in items:
            share = premium * visit["actual_hours"] / hours if hours else 0.0
            visit_premium[visit["visit_id"]] = share
            visit_cost[visit["visit_id"]] = visit["actual_hours"] * rate + share
        week_rows.append({
            "week": week,
            "caregiver_id": caregiver_id,
            "territory": caregivers[caregiver_id]["territory"],
            "hours": hours,
            "regular_hours": hours - overtime,
            "overtime_hours": overtime,
            "hourly_rate": rate,
            "overtime_cost": overtime * rate * multiplier,
            "overtime_premium": premium,
            "total_cost": hours * rate + premium,
        })
    return visit_cost, visit_premium, week_rows


# ------------------------------------------------------------------- output

def _cell(value):
    if isinstance(value, float):
        return "%.2f" % value
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def markdown_table(rows, columns):
    lines = ["| " + " | ".join(columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(c, "")) for c in columns) + " |")
    return "\n".join(lines) + "\n"


def render(rows, columns, fmt, title=None):
    """Render a list of row dicts as CSV, JSON, or a Markdown table."""
    if fmt == "json":
        return json.dumps([{c: row.get(c, "") for c in columns} for row in rows],
                          indent=2, default=_cell) + "\n"
    if fmt == "markdown":
        heading = "# %s\n\n" % title if title else ""
        return heading + markdown_table(rows, columns)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row.get(c, "")) if isinstance(row.get(c, ""), date)
                         else row.get(c, "") for c in columns])
    return buffer.getvalue()


def write_output(text, output=None):
    if not output:
        sys.stdout.write(text)
        return
    try:
        with open(output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as exc:
        raise InputError("cannot write %s: %s" % (output, exc))


def finish(args, rows, columns, title):
    write_output(render(rows, columns, args.format, title), args.output)
