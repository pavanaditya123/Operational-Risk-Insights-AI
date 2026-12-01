# Operational Risk Insights AI

**Turns piles of free-text drilling reports into a ranked list of operational risks, at a million reports a minute.**

Daily drilling reports are written by people in a hurry, so the same problems (tight hole, pump failure, lost circulation) show up again and again in slightly different words, spread across thousands of files. This pipeline streams the reports, finds the phrases that keep recurring, traces each one back to the files it came from, and has an LLM classify and score each one as a drilling risk. Guardrails make sure the LLM's answers can't break the output.

![tests](https://github.com/pavanaditya123/Operational-Risk-Insights-AI/actions/workflows/tests.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white)
![spaCy](https://img.shields.io/badge/NLP-spaCy-09a3d5)
![Gemini](https://img.shields.io/badge/LLM-Gemini_2.5_Flash-8e75b2)
![Docker](https://img.shields.io/badge/Docker-ready-2496ed?logo=docker&logoColor=white)

---

## Built for scale

Measured with `scripts/benchmark.py` on synthetic drilling reports, on a 20-core Linux machine:

| Reports | 1 core | 8 cores | Speed-up | Peak memory (8 cores) |
|---:|---:|---:|---:|---:|
| 10,000 | 4.7 s | **1.8 s** | 2.6× | 350 MB |
| 100,000 | 57 s | **5.9 s** | 9.6× | 354 MB |
| 1,000,000 | 9 min 39 s | **59 s** | 9.9× | 445 MB |

At 8 cores the pipeline handles about **17,000 reports a second**. Memory barely moves between 100k and 1M reports, because nothing is ever loaded all at once. Multi-core output is tested to be identical to single-core output, in the same order.

What makes that possible:

| Technique | Where |
|---|---|
| **Streaming input.** `.xlsx` is read in openpyxl's read-only mode and `.csv`/`.tsv` with the `csv` module, one row at a time. There's no DataFrame, so file size doesn't matter. | `src/excel_reader.py` |
| **Lean NLP.** Only spaCy's tagger and parser run (noun chunks need nothing else); NER and the lemmatizer are switched off. | `src/keyphrase_extractor.py` |
| **Multi-core extraction.** Batches go to a pool of worker processes. Each loads the model once and returns only phrase sets, not spaCy `Doc` objects (shipping Docs between processes cost more than parsing them; with spaCy's built-in multiprocessing, 4 cores gave only 1.2×; this design gives 9.9× on 8). | `src/keyphrase_extractor.py` |
| **Back-pressure.** At most `2 × workers` batches are in flight, so a huge file is never read faster than it can be processed. | `src/keyphrase_extractor.py` |
| **Flat-memory aggregation.** A `Counter` and a phrase → file-numbers map grow with *unique* phrases, not with report count. | `src/aggregator.py` |
| **Concurrent LLM calls.** Up to `--concurrency` Gemini batches run at once. | `src/llm_risk_analyzer.py` |
| **Classification cache.** Each result is stored in SQLite, keyed by prompt, model, phrase and count. Re-runs and new data only pay for phrases never seen before, and a crashed run resumes where it stopped. | `src/risk_cache.py` |
| **LLM budget control.** `--min-count` sends only recurring phrases to the model, which is usually what matters at scale. | `risk_analysis.py` |

## Results on the sample dataset

| Stage | Result |
|---|---|
| Report records processed | **183** |
| Unique keyphrases extracted | **257** |
| Phrases recurring across reports | **19** |
| Classified as real risks | **56**: 3 High, 6 Medium, 47 Low |

## How it works

```mermaid
flowchart LR
    A[Reports<br/>.xlsx / .csv, streamed] --> B[Clean &<br/>normalise]
    B --> C[spaCy noun chunks<br/>N worker processes]
    C --> D[Aggregate<br/>counts + phrase→files]
    D --> E[(analytics.json<br/>summary.json)]
    E --> F{SQLite cache}
    F -- miss --> G[Gemini batches<br/>concurrent, JSON schema]
    G --> H[Validate & repair]
    H --> F
    F -- hit --> I[(final_risk_summary.json<br/>ranked High → Low)]
    H --> I
```

**1. Extract.** spaCy pulls out noun phrases of 2 to 8 words (`"tight hole on connections"`, `"mud pump failure"`). Phrases are normalised (case, hyphens, punctuation), so `"Mud-Pump Failure"` and `"mud pump failure"` count as one issue.

**2. Aggregate.** Each issue gets a count and the exact file numbers it appeared in.

**3. Classify.** Phrases go to Gemini in batches with a strict system prompt:
- six approved risk categories, with a priority order for ties
- a **deterministic scoring rubric**, e.g. +40 for a threat to well control or safety, +25 for recurring 5 or more times, −20 for administrative phrases
- explicit "Not Risk" rules for names, dates, meetings and routine operations

## The LLM guardrails

The LLM is the least reliable part of the pipeline, so its output is never trusted as-is:

| Guardrail | Why it's there |
|---|---|
| **Schema-constrained output** | Gemini is called with `response_json_schema`, so it must return typed JSON with enum-restricted categories and levels |
| **Re-keyed to the source** | Results are matched back to the input by normalised keyword. `keyword`, `count` and `file_numbers` always come from *our* data, never from the model |
| **Level derived from score** | The risk level is recomputed from the score (70+ High, 40+ Medium, 10+ Low), so "High" with a score of 35 can't happen |
| **Repair, don't crash** | Unknown categories, missing items and out-of-range scores fall back to safe defaults. Reasoning text is capped at 25 words |
| **Retry with backoff** | Status codes 429 and 5xx are retried with exponential backoff (`delay × 2^attempt`). Other errors fail fast |

## Sample output

```json
{
  "keyword": "Microwave Tower Rigidity Risk",
  "count": 1,
  "file_numbers": ["111025"],
  "is_risk": true,
  "risk_level": "High",
  "risk_score": 70,
  "category": "Safety Risk",
  "reasoning": "Rigidity risk for a microwave tower implies potential structural failure, posing a safety hazard or causing operational disruption."
}
```

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

**Step 1: extract.** This needs no API key.

```bash
python main.py                                        # sample data
python main.py --input data/reports.csv --workers 0   # big data, use every core
```

| Flag | Default | Purpose |
|---|---|---|
| `--input` | sample `.xlsx` | `.xlsx`, `.csv` or `.tsv`, no header row |
| `--text-column` / `--id-column` | 0 / 1 | which columns hold the report text and the file number |
| `--workers` | 1 | spaCy processes; `0` means every CPU core |
| `--batch-size` | 256 | reports per batch |
| `--min-count` | 1 | drop phrases seen fewer times than this |

**Step 2: classify.**

```bash
cp .env.example .env          # add GEMINI_API_KEY
python risk_analysis.py --concurrency 8 --min-count 2
```

| Flag | Default | Purpose |
|---|---|---|
| `--concurrency` | 4 | Gemini calls in flight at once |
| `--chunk-size` | 25 | phrases per call |
| `--min-count` | 1 | only classify phrases seen at least this often |
| `--cache-path` / `--no-cache` | `.cache/risk_cache.sqlite` | where results are cached; turn caching off |
| `--max-retries` / `--retry-delay` | 3 / 10 | backoff on 429 and 5xx |
| `--model` | `gemini-2.5-flash` | any Gemini model |
| `--include-not-risk` | off | keep non-risk phrases in the output |

**Docker:**

```bash
docker build -t risk-insights .
docker run --rm -v "$PWD/data:/app/data" -v "$PWD/outputs:/app/outputs" \
  risk-insights --input data/reports.csv --workers 0
```

## Benchmark it yourself

```bash
python scripts/generate_synthetic.py --rows 1000000 --out bench/reports_1m.csv
python scripts/benchmark.py --sizes 10000 100000 1000000 --workers 1 8
```

The generator writes realistic drilling-report lines (recurring issues, locations and admin filler) with a fixed seed, so runs are reproducible.

## Tests

```bash
python -m unittest discover -s tests -v
```

17 tests, run in CI on every push. They cover:
- the streaming readers (CSV and XLSX, laziness)
- multi-core extraction matching single-core output, in order
- concurrent LLM batches
- the cache: hits, namespacing, and resuming after a failure
- the guardrails, using a fake model that returns bad data on purpose
- phrase normalisation, `.env` loading, and which errors count as retryable

## Project layout

```text
main.py                   step 1: streaming extraction CLI
risk_analysis.py          step 2: concurrent, cached LLM classification CLI
src/
  excel_reader.py         streaming .xlsx / .csv / .tsv readers
  keyphrase_extractor.py  spaCy noun chunks, multi-process with back-pressure
  aggregator.py           normalisation, counts, phrase→files map
  llm_risk_analyzer.py    prompt, schema, concurrency, retries, validation, ranking
  risk_cache.py           SQLite classification cache
  cleaner.py, summary_generator.py, json_writer.py
scripts/
  generate_synthetic.py   reproducible load-test data
  benchmark.py            throughput + memory benchmark
tests/
Dockerfile
```

## Limits and next steps

- **Accuracy isn't measured yet.** Output is always well-formed, but whether each risk call is *right* needs a human-labelled answer set to score against.
- **Scaling past 8 cores flattens out**, because the main process is aggregating everything (16 cores ≈ 8 cores). The next step for very large data would be to shard the input and merge partial counts.
- **Wording variants.** Different phrasings of the same issue (`"26-inch hole"` vs `"26-inch hole section"`) are still counted separately. Embedding-based clustering would merge them.
