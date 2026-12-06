"""Administrator dashboard: the key staffing and labor-cost indicators in one report.

Combines the calculations of the other tools into a single Markdown or
JSON summary for the period covered by the visits file (or --start/--end):

  - visit coverage and missed visits (with the most common reason)
  - labor cost, cost per visit, cost per service hour
  - overtime hours and overtime premium
  - caregiver utilization
  - unmet authorized hours            (needs --authorizations)
  - open shifts and fill rate         (needs --shifts)
  - caregiver turnover and retention for the reporting window
  - budget versus actual labor cost   (needs --budget)
  - a per-territory comparison and a list of items needing attention

--visits and --caregivers are required. The other files are optional;
their sections are left out when the file is not given.

Input (--visits) columns:
  visit_id, visit_date, territory, client_id, caregiver_id,
  scheduled_hours, actual_hours, status (completed|missed), missed_reason
Input (--caregivers) columns:
  caregiver_id, territory, hire_date, termination_date, hourly_rate,
  weekly_available_hours
Input (--authorizations) columns:
  client_id, territory, authorized_hours_per_week, auth_start, auth_end
Input (--shifts) columns:
  shift_id, shift_date, territory, client_id, hours, posted_date,
  status (open|filled), filled_date, caregiver_id
Input (--budget) columns:
  period (YYYY-MM), territory, budgeted_labor_cost

Example:
  python tools/admin_dashboard.py --visits sample_data/visits.csv --caregivers sample_data/caregivers.csv --authorizations sample_data/authorizations.csv --shifts sample_data/shifts.csv --budget sample_data/budget.csv
"""

import json

import authorized_vs_delivered
import budget_variance
import caregiver_utilization
import common
import missed_visits
import open_shifts
import turnover_retention
import visit_coverage

SECTIONS = [
    ("coverage", "Visit coverage"),
    ("labor_cost", "Labor cost"),
    ("overtime", "Overtime"),
    ("utilization", "Caregiver utilization"),
    ("authorized_hours", "Authorized vs. delivered hours"),
    ("open_shifts", "Open shifts"),
    ("turnover", "Caregiver turnover and retention"),
    ("budget", "Budget vs. actual labor cost"),
]
TERRITORY_COLUMNS = ["territory", "scheduled_visits", "coverage_rate_pct",
                     "missed_visits", "service_hours", "labor_cost",
                     "cost_per_visit", "cost_per_service_hour"]


def build(visits, caregivers, auths=None, shifts=None, budget=None, as_of=None,
          target=95.0, low=60.0, high=100.0, threshold=40.0, multiplier=1.5,
          tolerance=2.0):
    """Return the dashboard as a plain dict (JSON-serialisable)."""
    start = min(v["date"] for v in visits)
    end = max(v["date"] for v in visits)
    report = {"report": {"period_start": start.isoformat(),
                         "period_end": end.isoformat(),
                         "weeks_covered": len(common.weeks_in_window(visits)),
                         "coverage_target_pct": target}}
    attention = []

    # Coverage and missed visits. Grouping by "year" gives one row per
    # territory when the window sits inside one calendar year; totals are
    # re-added below so a window spanning two years still works.
    by_territory = {}
    for row in visit_coverage.compute(visits, "year", target):
        entry = by_territory.setdefault(row["territory"], {"scheduled": 0, "completed": 0})
        entry["scheduled"] += row["scheduled_visits"]
        entry["completed"] += row["completed_visits"]
    overall = by_territory.pop("ALL")
    reasons = missed_visits.by_reason(visits)
    coverage_rate = common.pct(overall["completed"], overall["scheduled"])
    report["coverage"] = {
        "scheduled_visits": overall["scheduled"],
        "completed_visits": overall["completed"],
        "missed_visits": overall["scheduled"] - overall["completed"],
        "coverage_rate_pct": coverage_rate,
        "top_missed_reason": reasons[0]["missed_reason"] if reasons else "none",
    }
    if coverage_rate < target:
        attention.append("Overall visit coverage is %.1f%%, below the %.1f%% target."
                         % (coverage_rate, target))

    # Labor cost and overtime.
    cost, premium, weeks = common.labor_costs(visits, caregivers, threshold, multiplier)
    completed = [v for v in visits if v["status"] == "completed"]
    hours = sum(v["actual_hours"] for v in completed)
    total_cost = sum(cost.values())
    report["labor_cost"] = {
        "service_hours": round(hours, 2),
        "labor_cost": round(total_cost, 2),
        "cost_per_visit": common.ratio(total_cost, len(completed)),
        "cost_per_service_hour": common.ratio(total_cost, hours),
    }
    ot_hours = sum(w["overtime_hours"] for w in weeks)
    ot_premium = sum(premium.values())
    report["overtime"] = {
        "overtime_hours": round(ot_hours, 2),
        "overtime_share_of_hours_pct": common.pct(ot_hours, hours),
        "overtime_premium": round(ot_premium, 2),
        "overtime_premium_share_of_cost_pct": common.pct(ot_premium, total_cost),
        "caregivers_with_overtime": len({w["caregiver_id"] for w in weeks
                                         if w["overtime_hours"] > 0}),
        "caregiver_weeks_with_overtime": sum(w["overtime_hours"] > 0 for w in weeks),
    }
    if ot_hours > 0:
        attention.append("%d caregiver(s) worked overtime: %.2f hours, %.2f in overtime premium."
                         % (report["overtime"]["caregivers_with_overtime"], ot_hours, ot_premium))

    # Utilization.
    usage, _ = caregiver_utilization.compute(visits, caregivers, low, high)
    available = sum(r["available_hours"] for r in usage)
    report["utilization"] = {
        "caregivers_in_period": len(usage),
        "available_hours": round(available, 2),
        "worked_hours": round(sum(r["worked_hours"] for r in usage), 2),
        "utilization_pct": common.pct(sum(r["worked_hours"] for r in usage), available),
        "caregivers_under_%g_pct" % low: sum(r["status"] == "under" for r in usage),
        "caregivers_over_%g_pct" % high: sum(r["status"] == "over" for r in usage),
    }
    under = [r["caregiver_id"] for r in usage if r["status"] == "under"]
    if under:
        attention.append("%d caregiver(s) are utilized below %g%%: %s."
                         % (len(under), low, ", ".join(under)))

    # Authorized versus delivered hours.
    if auths is not None:
        clients, _ = authorized_vs_delivered.compute(visits, auths)
        authorized = sum(r["authorized_hours"] for r in clients)
        unmet = sum(r["unmet_hours"] for r in clients)
        report["authorized_hours"] = {
            "clients": len(clients),
            "authorized_hours": round(authorized, 2),
            "delivered_hours": round(sum(r["delivered_hours"] for r in clients), 2),
            "unmet_hours": round(unmet, 2),
            "unmet_share_of_authorized_pct": common.pct(unmet, authorized),
            "clients_with_unmet_hours": sum(r["unmet_hours"] > 0 for r in clients),
            "hours_delivered_without_authorization":
                round(sum(r["unauthorized_hours"] for r in clients), 2),
        }
        if clients and clients[0]["unmet_hours"] > 0:
            attention.append("Largest unmet authorization: client %s with %.2f unmet hours."
                             % (clients[0]["client_id"], clients[0]["unmet_hours"]))
        if report["authorized_hours"]["hours_delivered_without_authorization"] > 0:
            attention.append("%.2f hours were delivered in weeks with no active authorization."
                             % report["authorized_hours"]["hours_delivered_without_authorization"])

    # Open shifts.
    if shifts is not None:
        as_of = as_of or open_shifts.default_as_of(shifts)
        total = open_shifts.summarize(shifts, as_of)[-1]
        urgent = sum(r["urgency"] == "urgent" for r in open_shifts.open_list(shifts, as_of))
        report["open_shifts"] = {
            "as_of": as_of.isoformat(),
            "total_shifts": total["total_shifts"],
            "open_shifts": total["open_shifts"],
            "past_due_open_shifts": total["past_due_open_shifts"],
            "urgent_open_shifts": urgent,
            "open_hours": total["open_hours"],
            "fill_rate_pct": total["fill_rate_pct"],
            "avg_days_to_fill": total["avg_days_to_fill"],
        }
        if total["open_shifts"]:
            attention.append("%d shift(s) are open as of %s (%d past due, %d urgent)."
                             % (total["open_shifts"], as_of, total["past_due_open_shifts"], urgent))

    # Turnover for the reporting window.
    stats = turnover_retention.window_stats(list(caregivers.values()), start, end)
    report["turnover"] = {key: stats[key] for key in (
        "headcount_start", "hires", "terminations", "headcount_end",
        "turnover_rate_pct", "retention_rate_pct")}

    # Budget variance.
    if budget is not None:
        rows = budget_variance.compute(visits, caregivers, budget, threshold,
                                       multiplier, tolerance)
        budgeted = [r for r in rows if r["territory"] != "ALL" and r["status"] != "no_budget"]
        planned = sum(r["budgeted_labor_cost"] for r in budgeted)
        spent = sum(cost[v["visit_id"]] for v in completed
                    if (common.period_key(v["date"], "month"), v["territory"]) in budget)
        over = ["%s %s (%+.1f%%)" % (r["period"], r["territory"], r["variance_pct"])
                for r in budgeted if r["status"] == "over"]
        report["budget"] = {
            "budgeted_labor_cost": round(planned, 2),
            "actual_labor_cost": round(spent, 2),
            "variance": round(spent - planned, 2),
            "variance_pct": common.pct(spent - planned, planned),
            "lines_over_budget": len(over),
            "lines_without_budget": sum(r["status"] == "no_budget" and r["territory"] != "ALL"
                                        for r in rows),
        }
        if over:
            attention.append("Over budget: %s." % "; ".join(over))

    # Territory comparison.
    costs = {}
    for visit in completed:
        entry = costs.setdefault(visit["territory"], [0, 0.0, 0.0])
        entry[0] += 1
        entry[1] += visit["actual_hours"]
        entry[2] += cost[visit["visit_id"]]
    territories = []
    for name in sorted(by_territory):
        entry = by_territory[name]
        count, service_hours, dollars = costs.get(name, [0, 0.0, 0.0])
        rate = common.pct(entry["completed"], entry["scheduled"])
        territories.append({
            "territory": name,
            "scheduled_visits": entry["scheduled"],
            "coverage_rate_pct": rate,
            "missed_visits": entry["scheduled"] - entry["completed"],
            "service_hours": round(service_hours, 2),
            "labor_cost": round(dollars, 2),
            "cost_per_visit": common.ratio(dollars, count),
            "cost_per_service_hour": common.ratio(dollars, service_hours),
        })
        if rate < target:
            attention.append("Territory %s coverage is %.1f%%, below target." % (name, rate))
    report["territories"] = territories
    report["attention"] = attention
    return report


def to_markdown(report):
    info = report["report"]
    lines = ["# Home care staffing and labor-cost dashboard", "",
             "Reporting period: %s to %s (%d weeks)"
             % (info["period_start"], info["period_end"], info["weeks_covered"]), ""]
    for key, title in SECTIONS:
        if key not in report:
            continue
        lines += ["## %s" % title, "", "| Indicator | Value |", "| --- | --- |"]
        for name, value in report[key].items():
            shown = "%.2f" % value if isinstance(value, float) else str(value)
            lines.append("| %s | %s |" % (name.replace("_", " "), shown))
        lines.append("")
    lines += ["## By territory", "",
              common.markdown_table(report["territories"], TERRITORY_COLUMNS)]
    lines += ["## Items needing attention", ""]
    lines += ["- %s" % item for item in report["attention"]] or ["- None."]
    return "\n".join(lines) + "\n"


def main():
    parser = common.make_parser(__doc__)
    parser.add_argument("--visits", required=True, metavar="CSV", help="visits file")
    parser.add_argument("--caregivers", required=True, metavar="CSV",
                        help="caregiver roster file")
    parser.add_argument("--authorizations", metavar="CSV",
                        help="client authorizations file (optional)")
    parser.add_argument("--shifts", metavar="CSV", help="shifts file (optional)")
    parser.add_argument("--budget", metavar="CSV", help="budget file (optional)")
    parser.add_argument("--as-of", type=common.date_arg, metavar="YYYY-MM-DD",
                        help="reference date for open shifts (default: latest activity in the shifts file)")
    parser.add_argument("--target", type=float, default=95.0, metavar="PCT",
                        help="visit coverage target (default: 95)")
    parser.add_argument("--low", type=float, default=60.0, metavar="PCT",
                        help="utilization below this is flagged (default: 60)")
    parser.add_argument("--high", type=float, default=100.0, metavar="PCT",
                        help="utilization above this is flagged (default: 100)")
    parser.add_argument("--tolerance", type=float, default=2.0, metavar="PCT",
                        help="budget variance within +/- PCT counts as on budget (default: 2)")
    common.add_overtime_args(parser)
    common.add_range_args(parser)
    common.add_output_args(parser, default="markdown", choices=("markdown", "json"))
    args = parser.parse_args()
    common.check_overtime_args(args)
    visits = common.load_visits(args.visits, args.start, args.end)
    caregivers = common.load_caregivers(args.caregivers)
    report = build(
        visits, caregivers,
        auths=(authorized_vs_delivered.load_authorizations(args.authorizations)
               if args.authorizations else None),
        shifts=open_shifts.load_shifts(args.shifts) if args.shifts else None,
        budget=budget_variance.load_budget(args.budget) if args.budget else None,
        as_of=args.as_of, target=args.target, low=args.low, high=args.high,
        threshold=args.ot_threshold, multiplier=args.ot_multiplier,
        tolerance=args.tolerance)
    text = json.dumps(report, indent=2) + "\n" if args.format == "json" else to_markdown(report)
    common.write_output(text, args.output)


if __name__ == "__main__":
    common.run(main)
