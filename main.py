"""Step 1: stream reports, extract recurring keyphrases, write analytics."""
import argparse
import os
import time

from tqdm import tqdm

from src.aggregator import PhraseAggregator
from src.cleaner import clean_text
from src.excel_reader import stream_records
from src.json_writer import write_json
from src.keyphrase_extractor import KeyphraseExtractor
from src.summary_generator import generate_summary


def parse_args():
    parser = argparse.ArgumentParser(description="Extract recurring operational keyphrases from reports")
    parser.add_argument("--input", default="data/test data(2).xlsx", help=".xlsx, .csv or .tsv")
    parser.add_argument("--text-column", type=int, default=0)
    parser.add_argument("--id-column", type=int, default=1)
    parser.add_argument("--analytics-output", default="outputs/analytics.json")
    parser.add_argument("--summary-output", default="outputs/summary.json")
    parser.add_argument("--batch-size", type=int, default=256, help="documents per spaCy batch")
    parser.add_argument("--workers", type=int, default=1, help="spaCy processes (0 = all CPU cores)")
    parser.add_argument("--min-count", type=int, default=1, help="drop phrases seen fewer times")
    parser.add_argument("--quiet", action="store_true", help="no progress bar")
    return parser.parse_args()


def run(args):
    workers = args.workers or os.cpu_count() or 1
    extractor = KeyphraseExtractor()
    aggregator = PhraseAggregator()

    def cleaned():
        for record in stream_records(args.input, args.text_column, args.id_column):
            record["text"] = clean_text(record["text"])
            yield record

    started = time.perf_counter()
    total = 0
    stream = extractor.extract_many(cleaned(), batch_size=args.batch_size, n_process=workers)
    for record_id, phrases in tqdm(stream, desc="Processing records", unit="rec", disable=args.quiet):
        total += 1
        aggregator.add(record_id, phrases)
    elapsed = time.perf_counter() - started

    analytics = aggregator.results(min_count=args.min_count)
    summary = generate_summary(results=analytics, total_records=total, top_n=10)
    summary["throughput"] = {
        "seconds": round(elapsed, 2),
        "records_per_second": round(total / elapsed, 1) if elapsed else None,
        "workers": workers,
        "batch_size": args.batch_size,
    }
    write_json(analytics, args.analytics_output)
    write_json(summary, args.summary_output)
    return summary


def main():
    args = parse_args()
    summary = run(args)
    tp = summary["throughput"]
    print(f"{summary['total_records_processed']} records in {tp['seconds']}s "
          f"({tp['records_per_second']} rec/s, {tp['workers']} worker(s))")
    print(f"Analytics saved to {args.analytics_output}")
    print(f"Summary saved to {args.summary_output}")


if __name__ == "__main__":
    main()
