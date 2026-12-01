"""Generate synthetic drilling-report records for load testing.

Records look like the real input (a short risk/observation line + a file
number) and reuse a realistic vocabulary, so phrases recur the way they do in
real reports. Deterministic for a given --seed.

    python scripts/generate_synthetic.py --rows 100000 --out bench/reports_100k.csv
"""
import argparse
import csv
import random
from pathlib import Path

ISSUES = [
    "tight hole", "stuck pipe", "lost circulation", "mud pump failure", "top drive fault", "high torque",
    "surface line leak", "gas influx", "wellbore washout", "bit balling", "MWD signal loss", "shale cavings",
    "high ECD", "low rate of penetration", "BOP test failure", "gyro survey error", "pack-off",
    "string vibration", "casing wear", "cement channeling", "H2S alarm", "dropped object",
]
PLACES = [
    "on connections", "in the 26-inch section", "in the 17.5-inch hole", "while tripping out",
    "during reaming", "at the casing shoe", "in the reservoir section", "while circulating",
    "after the bit trip", "during the cement job", "near the kick-off point",
]
LEADS = [
    "Recurring", "Observed", "Reported", "Intermittent", "Severe", "Minor", "Suspected", "Repeated",
    "Persistent", "Possible", "Confirmed",
]
FILLERS = [
    "Morning meeting held with the drilling crew.", "Daily report updated by the night shift.",
    "Reviewed drilling parameters with the company man.", "Routine safety briefing completed.",
]


def rows(count, seed):
    rnd = random.Random(seed)
    files = max(10, count // 40)  # ~40 lines per report file
    for _ in range(count):
        file_no = 100000 + rnd.randrange(files)
        if rnd.random() < 0.15:
            text = rnd.choice(FILLERS)
        else:
            text = f"{rnd.choice(LEADS)} {rnd.choice(ISSUES)} {rnd.choice(PLACES)}"
            if rnd.random() < 0.3:
                text += f" with {rnd.choice(ISSUES)} risk"
        yield text, file_no


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", default="bench/reports.csv")
    args = parser.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows(args.rows, args.seed))
    print(f"wrote {args.rows} rows to {out}")


if __name__ == "__main__":
    main()
