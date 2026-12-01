"""Benchmark the extraction stage (no API key needed).

Generates synthetic reports at each size, runs the real pipeline in a fresh
process, and records wall time, throughput and peak memory.

    python scripts/benchmark.py --sizes 10000 50000 100000 --workers 1 4
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd):
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-c",
         "import resource, runpy, sys; sys.argv = sys.argv[1:]; "
         "runpy.run_path(sys.argv[0], run_name='__main__'); "
         "print('PEAK_KB', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss + "
         "resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)", *cmd],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    elapsed = time.perf_counter() - started
    peak_kb = int(proc.stdout.rsplit("PEAK_KB", 1)[1].strip())
    return elapsed, peak_kb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", default=[10000, 50000, 100000])
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 4])
    parser.add_argument("--out", default="bench/results.json")
    args = parser.parse_args()

    results = []
    for size in args.sizes:
        data = ROOT / f"bench/reports_{size}.csv"
        if not data.exists():
            subprocess.run([sys.executable, "scripts/generate_synthetic.py", "--rows", str(size), "--out", str(data)],
                           cwd=ROOT, check=True, capture_output=True)
        for workers in args.workers:
            summary = ROOT / f"bench/summary_{size}_{workers}.json"
            elapsed, peak_kb = run(["main.py", "--input", str(data), "--workers", str(workers), "--quiet",
                                    "--analytics-output", str(ROOT / f"bench/analytics_{size}.json"),
                                    "--summary-output", str(summary)])
            s = json.loads(summary.read_text())
            row = {
                "records": s["total_records_processed"],
                "workers": workers,
                "pipeline_seconds": s["throughput"]["seconds"],
                "records_per_second": s["throughput"]["records_per_second"],
                "wall_seconds_incl_model_load": round(elapsed, 2),
                "peak_memory_mb": round(peak_kb / 1024),
                "unique_phrases": s["unique_keyphrases_found"],
                "recurring_phrases": s["recurring_issues_found"],
            }
            results.append(row)
            print(json.dumps(row))
    Path(ROOT / args.out).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
