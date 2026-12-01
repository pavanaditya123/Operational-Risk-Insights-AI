"""SQLite cache for LLM risk classifications.

The key covers everything that can change an answer: the system prompt,
the model, the normalised keyword, and its count (count affects the score).
Re-running the pipeline, or resuming after a crash, only pays for phrases
it hasn't classified before.
"""
import hashlib
import json
import sqlite3
from pathlib import Path


class RiskCache:
    def __init__(self, path=".cache/risk_cache.sqlite", namespace=""):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.namespace = namespace
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS risks (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.hits = 0
        self.misses = 0

    def key(self, keyword, count):
        raw = f"{self.namespace}\x00{' '.join(str(keyword).lower().split())}\x00{int(count)}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get_many(self, items):
        """Return {index: cached_result} for the items that are cached."""
        found = {}
        keys = [self.key(item["keyword"], item["count"]) for item in items]
        for start in range(0, len(keys), 500):  # stay under SQLite's variable limit
            batch = keys[start:start + 500]
            marks = ",".join("?" * len(batch))
            rows = dict(self.db.execute(f"SELECT key, value FROM risks WHERE key IN ({marks})", batch))
            for offset, k in enumerate(batch):
                if k in rows:
                    found[start + offset] = json.loads(rows[k])
        self.hits += len(found)
        self.misses += len(items) - len(found)
        return found

    def put_many(self, results):
        rows = [(self.key(r["keyword"], r["count"]), json.dumps(r, ensure_ascii=False)) for r in results]
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO risks (key, value) VALUES (?, ?)", rows)

    def close(self):
        self.db.close()


def prompt_namespace(system_prompt, model):
    return hashlib.sha256(f"{model}\x00{system_prompt}".encode()).hexdigest()[:16]
