"""Run every tool on the bundled sample data and check the output.

Run from the repository root:
    python -m unittest discover -s tests
"""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "sample_data")
VISITS = os.path.join(DATA, "visits.csv")
CAREGIVERS = os.path.join(DATA, "caregivers.csv")
AUTHS = os.path.join(DATA, "authorizations.csv")
SHIFTS = os.path.join(DATA, "shifts.csv")
BUDGET = os.path.join(DATA, "budget.csv")

TOOL_NAMES = [
    "visit_coverage", "missed_visits", "authorized_vs_delivered",
    "overtime_report", "labor_cost", "caregiver_utilization", "open_shifts",
    "turnover_retention", "budget_variance", "admin_dashboard",
]


def run_tool(name, *args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, os.path.join(TOOLS, name + ".py")] + list(args),
        cwd=ROOT, env=env, capture_output=True, text=True)


def read_sample(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class ToolTests(unittest.TestCase):

    def rows(self, name, *args):
        """Run a tool with CSV output and return its rows as dicts."""
        result = run_tool(name, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertTrue(rows, "%s produced no rows" % name)
        return rows

    def test_every_tool_has_help(self):
        self.assertEqual(
            sorted(f[:-3] for f in os.listdir(TOOLS)
                   if f.endswith(".py") and f != "common.py"),
            sorted(TOOL_NAMES))
        for name in TOOL_NAMES:
            result = run_tool(name, "--help")
            self.assertEqual(result.returncode, 0, name)
            self.assertIn("usage:", result.stdout)
            self.assertIn("Input", result.stdout)

    def test_visit_coverage(self):
        rows = self.rows("visit_coverage", "--visits", VISITS)
        sample = read_sample(VISITS)
        total = [r for r in rows if r["territory"] == "ALL"]
        self.assertEqual(len(total), 6)
        self.assertEqual(sum(int(r["scheduled_visits"]) for r in total), len(sample))
        self.assertEqual(sum(int(r["completed_visits"]) for r in total),
                         sum(v["status"] == "completed" for v in sample))
        for row in rows:
            rate = float(row["coverage_rate_pct"])
            self.assertTrue(0 <= rate <= 100)
            self.assertEqual(int(row["scheduled_visits"]),
                             int(row["completed_visits"]) + int(row["missed_visits"]))
            self.assertEqual(row["meets_target"], "yes" if rate >= 95 else "no")
        self.assertIn("no", {r["meets_target"] for r in rows})

    def test_missed_visits(self):
        sample = read_sample(VISITS)
        missed = sum(v["status"] == "missed" for v in sample)
        self.assertGreater(missed, 0)
        for grouping in ("caregiver", "territory"):
            rows = self.rows("missed_visits", "--visits", VISITS, "--by", grouping)
            self.assertEqual(sum(int(r["missed_visits"]) for r in rows), missed)
            rates = [float(r["missed_rate_pct"]) for r in rows]
            self.assertEqual(rates, sorted(rates, reverse=True))
        reasons = self.rows("missed_visits", "--visits", VISITS, "--by", "reason")
        self.assertEqual(sum(int(r["missed_visits"]) for r in reasons), missed)
        self.assertAlmostEqual(sum(float(r["share_of_missed_pct"]) for r in reasons),
                               100, delta=0.5)
        detail = self.rows("missed_visits", "--visits", VISITS, "--detail")
        self.assertEqual(len(detail), missed)
        self.assertTrue(all(r["missed_reason"] for r in detail))

    def test_authorized_vs_delivered(self):
        rows = self.rows("authorized_vs_delivered", "--visits", VISITS,
                         "--authorizations", AUTHS)
        self.assertEqual(len(rows), len(read_sample(AUTHS)))
        for row in rows:
            shortfall = float(row["authorized_hours"]) - float(row["delivered_hours"])
            self.assertGreaterEqual(float(row["unmet_hours"]) + 0.01, max(0.0, shortfall))
        self.assertGreater(float(rows[0]["unmet_hours"]), 0)
        self.assertTrue(any(float(r["unauthorized_hours"]) > 0 for r in rows))
        filtered = self.rows("authorized_vs_delivered", "--visits", VISITS,
                             "--authorizations", AUTHS, "--min-unmet", "10")
        self.assertLess(len(filtered), len(rows))
        weekly = self.rows("authorized_vs_delivered", "--visits", VISITS,
                           "--authorizations", AUTHS, "--by-week")
        self.assertAlmostEqual(sum(float(r["unmet_hours"]) for r in weekly),
                               sum(float(r["unmet_hours"]) for r in rows), places=1)

    def test_overtime_report(self):
        rows = self.rows("overtime_report", "--visits", VISITS, "--caregivers", CAREGIVERS)
        for row in rows:
            hours, extra = float(row["hours_worked"]), float(row["overtime_hours"])
            rate = float(row["hourly_rate"])
            self.assertGreater(hours, 40)
            self.assertAlmostEqual(extra, hours - 40, places=2)
            self.assertAlmostEqual(float(row["overtime_cost"]), extra * rate * 1.5, delta=0.01)
            self.assertAlmostEqual(float(row["overtime_premium"]), extra * rate * 0.5, delta=0.01)
        everything = self.rows("overtime_report", "--visits", VISITS,
                               "--caregivers", CAREGIVERS, "--all-weeks")
        self.assertGreater(len(everything), len(rows))
        none = run_tool("overtime_report", "--visits", VISITS, "--caregivers", CAREGIVERS,
                        "--ot-threshold", "100")
        self.assertEqual(none.returncode, 0)
        self.assertEqual(len(none.stdout.strip().splitlines()), 1)

    def test_labor_cost(self):
        rows = self.rows("labor_cost", "--visits", VISITS, "--caregivers", CAREGIVERS)
        self.assertEqual({r["period"] for r in rows}, {"2026-01", "2026-02"})
        self.assertEqual({r["territory"] for r in rows}, {"East", "North", "South", "ALL"})
        for row in rows:
            cost = float(row["labor_cost"])
            self.assertGreater(cost, 0)
            self.assertAlmostEqual(float(row["cost_per_visit"]),
                                   cost / int(row["completed_visits"]), delta=0.01)
            self.assertAlmostEqual(float(row["cost_per_service_hour"]),
                                   cost / float(row["service_hours"]), delta=0.01)
        for period in ("2026-01", "2026-02"):
            parts = [float(r["labor_cost"]) for r in rows
                     if r["period"] == period and r["territory"] != "ALL"]
            whole = [float(r["labor_cost"]) for r in rows
                     if r["period"] == period and r["territory"] == "ALL"][0]
            self.assertAlmostEqual(sum(parts), whole, delta=0.05)
        weekly = self.rows("labor_cost", "--visits", VISITS, "--caregivers", CAREGIVERS,
                           "--period", "week")
        self.assertAlmostEqual(
            sum(float(r["labor_cost"]) for r in weekly if r["territory"] == "ALL"),
            sum(float(r["labor_cost"]) for r in rows if r["territory"] == "ALL"), delta=0.1)

    def test_caregiver_utilization(self):
        rows = self.rows("caregiver_utilization", "--visits", VISITS,
                         "--caregivers", CAREGIVERS)
        self.assertEqual(len(rows), 13)
        for row in rows:
            rate = float(row["utilization_pct"])
            self.assertAlmostEqual(
                rate, 100 * float(row["worked_hours"]) / float(row["available_hours"]),
                delta=0.06)
            expected = "under" if rate < 60 else "over" if rate > 100 else "within"
            self.assertEqual(row["status"], expected)
        self.assertEqual({r["status"] for r in rows}, {"under", "within", "over"})
        weekly = self.rows("caregiver_utilization", "--visits", VISITS,
                           "--caregivers", CAREGIVERS, "--by-week")
        self.assertAlmostEqual(sum(float(r["worked_hours"]) for r in weekly),
                               sum(float(r["worked_hours"]) for r in rows), places=1)

    def test_open_shifts(self):
        sample = read_sample(SHIFTS)
        open_count = sum(s["status"] == "open" for s in sample)
        rows = self.rows("open_shifts", "--shifts", SHIFTS)
        self.assertEqual(len(rows), open_count)
        self.assertEqual({r["urgency"] for r in rows}, {"past_due", "urgent", "upcoming"})
        for row in rows:
            self.assertEqual(row["urgency"] == "past_due", int(row["days_until_shift"]) < 0)
        summary = self.rows("open_shifts", "--shifts", SHIFTS, "--summary")
        total = summary[-1]
        self.assertEqual(total["territory"], "ALL")
        self.assertEqual(int(total["total_shifts"]), len(sample))
        self.assertEqual(int(total["open_shifts"]), open_count)
        self.assertEqual(int(total["filled_shifts"]) + open_count, len(sample))
        early = self.rows("open_shifts", "--shifts", SHIFTS, "--as-of", "2026-01-01")
        self.assertNotIn("past_due", {r["urgency"] for r in early})

    def test_turnover_retention(self):
        rows = self.rows("turnover_retention", "--roster", CAREGIVERS, "--period", "quarter")
        roster = read_sample(CAREGIVERS)
        self.assertEqual(sum(int(r["hires"]) for r in rows), len(roster))
        self.assertEqual(sum(int(r["terminations"]) for r in rows),
                         sum(bool(p["termination_date"]) for p in roster))
        previous_end = 0
        for row in rows:
            self.assertEqual(int(row["headcount_start"]), previous_end)
            self.assertEqual(int(row["headcount_end"]),
                             int(row["headcount_start"]) + int(row["hires"])
                             - int(row["terminations"]))
            previous_end = int(row["headcount_end"])
            if row["retention_rate_pct"]:
                self.assertTrue(0 <= float(row["retention_rate_pct"]) <= 100)
        self.assertTrue(any(float(r["turnover_rate_pct"]) > 0 for r in rows))
        january = self.rows("turnover_retention", "--roster", CAREGIVERS, "--period", "month",
                            "--start", "2026-01-01", "--end", "2026-01-31")
        self.assertEqual(len(january), 1)
        self.assertEqual((january[0]["hires"], january[0]["terminations"]), ("1", "1"))

    def test_budget_variance(self):
        rows = self.rows("budget_variance", "--visits", VISITS, "--caregivers", CAREGIVERS,
                         "--budget", BUDGET)
        self.assertEqual(len(rows), 8)
        for row in rows:
            variance = float(row["actual_labor_cost"]) - float(row["budgeted_labor_cost"])
            self.assertAlmostEqual(float(row["variance"]), variance, delta=0.01)
            self.assertIn(row["status"], ("over", "under", "on_budget"))
            if row["status"] == "over":
                self.assertGreater(variance, 0)
            if row["status"] == "under":
                self.assertLess(variance, 0)
        self.assertTrue({"over", "under"} <= {r["status"] for r in rows})
        costs = self.rows("labor_cost", "--visits", VISITS, "--caregivers", CAREGIVERS)
        self.assertEqual(
            sorted(r["actual_labor_cost"] for r in rows),
            sorted(r["labor_cost"] for r in costs))

    def test_admin_dashboard_json(self):
        result = run_tool("admin_dashboard", "--visits", VISITS, "--caregivers", CAREGIVERS,
                          "--authorizations", AUTHS, "--shifts", SHIFTS, "--budget", BUDGET,
                          "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        for key in ("report", "coverage", "labor_cost", "overtime", "utilization",
                    "authorized_hours", "open_shifts", "turnover", "budget",
                    "territories", "attention"):
            self.assertIn(key, report)
        sample = read_sample(VISITS)
        self.assertEqual(report["coverage"]["scheduled_visits"], len(sample))
        self.assertEqual(len(report["territories"]), 3)
        self.assertAlmostEqual(sum(t["labor_cost"] for t in report["territories"]),
                               report["labor_cost"]["labor_cost"], delta=0.05)
        self.assertAlmostEqual(report["budget"]["actual_labor_cost"],
                               report["labor_cost"]["labor_cost"], delta=0.01)
        self.assertGreater(report["overtime"]["overtime_hours"], 0)
        self.assertTrue(report["attention"])

    def test_admin_dashboard_markdown_and_optional_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "dashboard.md")
            result = run_tool("admin_dashboard", "--visits", VISITS,
                              "--caregivers", CAREGIVERS, "--output", target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            with open(target, encoding="utf-8") as handle:
                text = handle.read()
        self.assertTrue(text.startswith("# Home care staffing and labor-cost dashboard"))
        self.assertIn("## Visit coverage", text)
        self.assertIn("## By territory", text)
        self.assertNotIn("## Open shifts", text)
        self.assertNotIn("## Budget", text)

    def test_output_formats(self):
        as_json = run_tool("visit_coverage", "--visits", VISITS, "--format", "json")
        self.assertEqual(as_json.returncode, 0, as_json.stderr)
        self.assertEqual(len(json.loads(as_json.stdout)),
                         len(self.rows("visit_coverage", "--visits", VISITS)))
        as_md = run_tool("labor_cost", "--visits", VISITS, "--caregivers", CAREGIVERS,
                         "--format", "markdown")
        self.assertEqual(as_md.returncode, 0, as_md.stderr)
        self.assertIn("| period | territory |", as_md.stdout)

    def test_date_range_filter(self):
        rows = self.rows("visit_coverage", "--visits", VISITS,
                         "--start", "2026-01-12", "--end", "2026-01-18")
        self.assertEqual({r["period"] for r in rows}, {"2026-01-12"})

    def test_bad_input_exits_non_zero(self):
        missing = run_tool("visit_coverage", "--visits", os.path.join(DATA, "nope.csv"))
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("error: file not found", missing.stderr)

        no_args = run_tool("labor_cost")
        self.assertNotEqual(no_args.returncode, 0)

        bad_date = run_tool("visit_coverage", "--visits", VISITS, "--start", "01/05/2026")
        self.assertNotEqual(bad_date.returncode, 0)
        self.assertIn("YYYY-MM-DD", bad_date.stderr)

        with tempfile.TemporaryDirectory() as folder:
            wrong_columns = os.path.join(folder, "wrong.csv")
            with open(wrong_columns, "w", encoding="utf-8") as handle:
                handle.write("visit_id,visit_date\nV1,2026-01-05\n")
            result = run_tool("missed_visits", "--visits", wrong_columns)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing required column", result.stderr)

            bad_value = os.path.join(folder, "bad.csv")
            with open(bad_value, "w", encoding="utf-8") as handle:
                handle.write("visit_id,visit_date,territory,client_id,caregiver_id,"
                             "scheduled_hours,actual_hours,status,missed_reason\n"
                             "V1,2026-01-05,East,CL001,CG001,four,4,completed,\n")
            result = run_tool("overtime_report", "--visits", bad_value,
                              "--caregivers", CAREGIVERS)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-numeric", result.stderr)
            self.assertIn("line 2", result.stderr)

            unknown = os.path.join(folder, "unknown.csv")
            with open(unknown, "w", encoding="utf-8") as handle:
                handle.write("visit_id,visit_date,territory,client_id,caregiver_id,"
                             "scheduled_hours,actual_hours,status,missed_reason\n"
                             "V1,2026-01-05,East,CL001,CG999,4,4,completed,\n")
            result = run_tool("labor_cost", "--visits", unknown, "--caregivers", CAREGIVERS)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not in the roster", result.stderr)


if __name__ == "__main__":
    unittest.main()
