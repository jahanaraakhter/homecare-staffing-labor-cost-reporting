"""Generate the synthetic sample data used by the tools and the tests.

Writes five CSV files into sample_data/ (or --out-dir):

  visits.csv          scheduled visits for six weeks, completed or missed
  caregivers.csv      roster with hire/termination dates, rates, availability
  authorizations.csv  weekly authorized hours per client
  shifts.csv          posted shifts, filled or still open
  budget.csv          monthly labor budget per territory

The random seed is fixed, so the output is identical on every run. All
identifiers and values are invented; no real client, patient, or employee
data is involved.

Usage:
  python generate_sample_data.py
"""

import argparse
import csv
import math
import os
import random
from collections import defaultdict
from datetime import date, timedelta

SEED = 2026
FIRST_MONDAY = date(2026, 1, 5)
WEEKS = 6
LAST_DAY = FIRST_MONDAY + timedelta(days=7 * WEEKS - 1)
TERRITORIES = ["East", "North", "South"]
MISS_RATE = {"East": 0.09, "North": 0.05, "South": 0.14}
MISS_REASONS = [
    ("caregiver_call_out", 35), ("client_cancelled", 20),
    ("caregiver_no_show", 15), ("client_hospitalized", 15),
    ("no_replacement_available", 10), ("weather", 5),
]
# workload profile: (visits per week, visit lengths, weekly available hours)
PROFILES = {
    "heavy": (6, [7.0, 7.5, 8.0, 8.0], 40),
    "medium": (5, [5.0, 6.0, 6.0, 7.0], 32),
    "light": (3, [3.0, 4.0, 4.0, 5.0], 20),
}


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
    print("wrote %s (%d rows)" % (path, len(rows)))


def random_day(rng, first, last):
    return first + timedelta(days=rng.randint(0, (last - first).days))


def build_roster(rng):
    """Active caregivers (with a workload profile) plus former employees."""
    active = []
    number = 1
    for territory in TERRITORIES:
        for profile in ("heavy", "medium", "medium", "light"):
            active.append({
                "id": "CG%03d" % number, "territory": territory, "profile": profile,
                "hire": random_day(rng, date(2024, 3, 1), date(2025, 10, 31)),
                "term": None,
                "rate": rng.choice([17.0, 17.5, 18.0, 18.5, 19.0, 19.5, 20.0, 21.0]),
                "available": PROFILES[profile][2],
            })
            number += 1
    # One caregiver leaves during the visit window, one is hired during it,
    # and one medium-profile caregiver is contracted for more hours than
    # they are scheduled, so the utilization report has something to flag.
    active[9]["term"] = date(2026, 1, 23)
    active[2]["available"] = 40
    active.append({"id": "CG%03d" % number, "territory": "South", "profile": "light",
                   "hire": date(2026, 1, 19), "term": None, "rate": 17.5, "available": 20})
    number += 1
    former = []
    for _ in range(15):
        hire = random_day(rng, date(2024, 6, 1), date(2025, 8, 31))
        term = min(hire + timedelta(days=rng.randint(45, 300)), date(2025, 12, 19))
        former.append({"id": "CG%03d" % number, "territory": rng.choice(TERRITORIES),
                       "profile": None, "hire": hire, "term": term,
                       "rate": rng.choice([17.0, 17.5, 18.0, 18.5, 19.0]),
                       "available": rng.choice([20, 32, 40])})
        number += 1
    return active, former


def build_visits(rng, active, clients):
    visits = []
    reasons = [name for name, _ in MISS_REASONS]
    weights = [weight for _, weight in MISS_REASONS]
    for person in active:
        count, lengths, _ = PROFILES[person["profile"]]
        own_clients = rng.sample(clients[person["territory"]], 4 if count > 3 else 2)
        # A recurring weekly schedule: the same weekday, client, and visit
        # length every week, as in a standing care plan.
        slots = [(offset, rng.choice(own_clients), rng.choice(lengths))
                 for offset in sorted(rng.sample(range(6), count))]
        for week in range(WEEKS):
            monday = FIRST_MONDAY + timedelta(days=7 * week)
            for offset, client, scheduled in slots:
                day = monday + timedelta(days=offset)
                if day < person["hire"] or (person["term"] and day > person["term"]):
                    continue
                missed = rng.random() < MISS_RATE[person["territory"]]
                actual = 0.0 if missed else scheduled + rng.choice(
                    [0, 0, 0, 0, 0.25, 0.5, -0.25, -0.5])
                visits.append([day, person["territory"], client,
                               person["id"], scheduled, actual,
                               "missed" if missed else "completed",
                               rng.choices(reasons, weights)[0] if missed else ""])
    visits.sort(key=lambda v: (v[0], v[3]))
    return [["V%04d" % (i + 1), v[0].isoformat()] + v[1:] for i, v in enumerate(visits)]


def build_authorizations(rng, visits, clients):
    scheduled = defaultdict(float)
    for visit in visits:
        day = date.fromisoformat(visit[1])
        scheduled[(visit[3], day - timedelta(days=day.weekday()))] += visit[5]
    busiest = defaultdict(float)
    for (client, _), hours in scheduled.items():
        busiest[client] = max(busiest[client], hours)
    rows = []
    for territory in TERRITORIES:
        for client in clients[territory]:
            weekly = math.ceil(busiest.get(client, 0.0))
            hours = weekly + rng.choice([0, 0, 0, 1, 2, 4]) if weekly else 10
            rows.append([client, territory, hours, "2025-10-01", "2026-06-30"])
    # One authorization lapses inside the visit window.
    rows[4][4] = "2026-01-31"
    return rows


def build_shifts(rng, active, clients):
    rows = []
    fill_rate = {"East": 0.8, "North": 0.85, "South": 0.6}
    by_territory = defaultdict(list)
    for person in active:
        by_territory[person["territory"]].append(person["id"])
    while len(rows) < 48:
        territory = rng.choice(TERRITORIES)
        shift_day = random_day(rng, FIRST_MONDAY + timedelta(days=3),
                               LAST_DAY + timedelta(days=9))
        posted = shift_day - timedelta(days=rng.randint(3, 12))
        if posted > LAST_DAY:
            continue
        chance = fill_rate[territory] * (1.0 if shift_day <= LAST_DAY else 0.4)
        row = [shift_day.isoformat(), territory, rng.choice(clients[territory]),
               rng.choice([3, 4, 4, 6, 8]), posted.isoformat()]
        if rng.random() < chance:
            filled = random_day(rng, posted, min(shift_day, LAST_DAY))
            row += ["filled", filled.isoformat(), rng.choice(by_territory[territory])]
        else:
            row += ["open", "", ""]
        rows.append(row)
    rows.sort(key=lambda r: (r[0], r[1]))
    return [["S%03d" % (i + 1)] + row for i, row in enumerate(rows)]


def build_budget(rng, visits, rates):
    spend = defaultdict(float)
    for visit in visits:
        spend[(visit[1][:7], visit[2])] += visit[6] * rates[visit[4]]
    return [[period, territory, int(round(amount * rng.uniform(0.93, 1.10), -2))]
            for (period, territory), amount in sorted(spend.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", metavar="DIR",
                        default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "sample_data"),
                        help="directory to write the CSV files into (default: sample_data)")
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    rng = random.Random(SEED)

    clients = {t: ["CL%03d" % (i * 8 + n + 1) for n in range(8)]
               for i, t in enumerate(TERRITORIES)}
    active, former = build_roster(rng)
    visits = build_visits(rng, active, clients)
    rates = {p["id"]: p["rate"] for p in active}

    def out(name):
        return os.path.join(args.out_dir, name)

    write_csv(out("caregivers.csv"),
              ["caregiver_id", "territory", "hire_date", "termination_date",
               "hourly_rate", "weekly_available_hours"],
              [[p["id"], p["territory"], p["hire"].isoformat(),
                p["term"].isoformat() if p["term"] else "", "%.2f" % p["rate"],
                p["available"]] for p in active + former])
    write_csv(out("visits.csv"),
              ["visit_id", "visit_date", "territory", "client_id", "caregiver_id",
               "scheduled_hours", "actual_hours", "status", "missed_reason"], visits)
    write_csv(out("authorizations.csv"),
              ["client_id", "territory", "authorized_hours_per_week", "auth_start",
               "auth_end"], build_authorizations(rng, visits, clients))
    write_csv(out("shifts.csv"),
              ["shift_id", "shift_date", "territory", "client_id", "hours",
               "posted_date", "status", "filled_date", "caregiver_id"],
              build_shifts(rng, active, clients))
    write_csv(out("budget.csv"), ["period", "territory", "budgeted_labor_cost"],
              build_budget(rng, visits, rates))


if __name__ == "__main__":
    main()
