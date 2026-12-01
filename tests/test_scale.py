import csv
import tempfile
import threading
import time
import unittest
from pathlib import Path

from openpyxl import Workbook

from src.excel_reader import stream_records
from src.llm_risk_analyzer import analyze_risks
from src.risk_cache import RiskCache


def fake_model(label="Equipment Risk", score=55, delay=0.0, calls=None, fail_on=None):
    """Stand-in for Gemini: classifies every phrase the same way."""
    lock = threading.Lock()

    def call(chunk, **_):
        if calls is not None:
            with lock:
                calls.append([item["keyword"] for item in chunk])
        if fail_on and any(item["keyword"] == fail_on for item in chunk):
            raise RuntimeError("model down")
        time.sleep(delay)
        return [
            {**item, "is_risk": True, "risk_level": "Medium", "risk_score": score, "category": label, "reasoning": "x"}
            for item in chunk
        ]

    return call


def phrases(n, count=3):
    return [{"keyword": f"phrase {i}", "count": count, "file_numbers": [str(i)]} for i in range(n)]


class StreamingReaderTest(unittest.TestCase):
    def test_csv_and_xlsx_stream_the_same_records(self):
        rows = [["tight hole on connections", 111], ["", 112], ["mud pump failure", None], ["lost circulation", 113.0]]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp, "r.csv")
            with csv_path.open("w", newline="") as f:
                csv.writer(f).writerows([[t, "" if i is None else i] for t, i in rows])
            xlsx_path = Path(tmp, "r.xlsx")
            wb = Workbook()
            for row in rows:
                wb.active.append(row)
            wb.save(xlsx_path)

            expected = [
                {"record_id": "111", "text": "tight hole on connections"},
                {"record_id": "113", "text": "lost circulation"},
            ]
            self.assertEqual(list(stream_records(xlsx_path)), expected)
            got_csv = list(stream_records(csv_path))
            self.assertEqual([r["text"] for r in got_csv], [r["text"] for r in expected])

    def test_reader_is_lazy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "big.csv")
            with path.open("w", newline="") as f:
                csv.writer(f).writerows([f"issue {i}", i] for i in range(50000))
            stream = stream_records(path)
            self.assertEqual(next(stream)["record_id"], "0")  # no full read needed


class RiskCacheTest(unittest.TestCase):
    def test_round_trip_and_namespaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp, "c.sqlite")
            a = RiskCache(db, namespace="prompt-v1")
            item = {"keyword": "Stuck  Pipe", "count": 4, "risk_score": 80}
            a.put_many([item])
            self.assertEqual(a.get_many([{"keyword": "stuck pipe", "count": 4}]), {0: item})
            self.assertEqual(a.get_many([{"keyword": "stuck pipe", "count": 5}]), {})  # count is part of the key
            b = RiskCache(db, namespace="prompt-v2")
            self.assertEqual(b.get_many([{"keyword": "stuck pipe", "count": 4}]), {})  # new prompt = fresh cache
            a.close(), b.close()


class AnalyzeRisksTest(unittest.TestCase):
    def test_batches_run_concurrently(self):
        items = phrases(80)
        started = time.perf_counter()
        risks = analyze_risks(items, chunk_size=10, concurrency=8, call_fn=fake_model(delay=0.2), progress=lambda *_: None)
        elapsed = time.perf_counter() - started
        self.assertEqual(len(risks), 80)
        self.assertLess(elapsed, 0.2 * 8 / 2)  # 8 batches x 0.2s would take 1.6s sequentially

    def test_cache_skips_already_classified_phrases(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = RiskCache(Path(tmp, "c.sqlite"), namespace="t")
            calls = []
            analyze_risks(phrases(30), chunk_size=10, cache=cache, call_fn=fake_model(calls=calls), progress=lambda *_: None)
            self.assertEqual(len(calls), 3)
            calls.clear()
            again = analyze_risks(phrases(35), chunk_size=10, cache=cache, call_fn=fake_model(calls=calls), progress=lambda *_: None)
            self.assertEqual([len(c) for c in calls], [5])  # only the 5 new phrases hit the model
            self.assertEqual(len(again), 35)
            cache.close()

    def test_failed_run_keeps_finished_batches_for_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = RiskCache(Path(tmp, "c.sqlite"), namespace="t")
            with self.assertRaises(RuntimeError):
                analyze_risks(phrases(30), chunk_size=10, concurrency=1, cache=cache,
                              call_fn=fake_model(fail_on="phrase 25"), progress=lambda *_: None)
            self.assertEqual(len(cache.get_many(phrases(20))), 20)  # first two batches survived
            cache.close()

    def test_model_output_cannot_corrupt_source_fields(self):
        def liar(chunk, **_):
            return [{"keyword": i["keyword"], "count": 999, "file_numbers": ["nope"], "is_risk": True,
                     "risk_level": "High", "risk_score": 35, "category": "Made Up"} for i in chunk]
        risks = analyze_risks(phrases(2), include_not_risk=True, call_fn=liar, progress=lambda *_: None)
        for r in risks:
            self.assertEqual(r["count"], 3)
            self.assertNotEqual(r["file_numbers"], ["nope"])
            self.assertEqual(r["category"], "Not Risk")  # unknown category rejected
            self.assertFalse(r["is_risk"])

    def test_min_count_limits_llm_work(self):
        items = phrases(10, count=1) + phrases(5, count=4)
        calls = []
        analyze_risks(items, min_count=2, call_fn=fake_model(calls=calls), progress=lambda *_: None)
        self.assertEqual(sum(len(c) for c in calls), 5)


if __name__ == "__main__":
    unittest.main()
