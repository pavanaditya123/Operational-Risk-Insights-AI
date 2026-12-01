# Operational Risk Insights AI

**Turns piles of free-text drilling reports into a ranked list of operational risks.**

Daily drilling reports are written by people in a hurry, so the same problems (tight hole, pump failure, lost circulation) show up again and again in slightly different words, spread across hundreds of files. This pipeline finds the phrases that keep recurring, traces each one back to the files it came from, and has an LLM classify and score each one as a drilling risk. Guardrails make sure the LLM's answers can't break the output.

![Python](https://img.shields.io/badge/Python-3-3776ab?logo=python&logoColor=white)
![spaCy](https://img.shields.io/badge/NLP-spaCy-09a3d5)
![Gemini](https://img.shields.io/badge/LLM-Gemini_2.5_Flash-8e75b2)
![pandas](https://img.shields.io/badge/Data-pandas-150458?logo=pandas)

---

## Results on the sample dataset

| Stage | Result |
|---|---|
| Report records processed | **183** |
| Unique keyphrases extracted | **257** |
| Phrases recurring across reports | **19** |
| Classified as real risks | **56**: 3 High, 6 Medium, 47 Low |

Risks were found across all six categories: wellbore stability, equipment, drilling performance, safety, hydraulic, and survey.

## How it works

```mermaid
flowchart LR
    A[Excel reports<br/>text + file no.] --> B[Clean &<br/>normalise text]
    B --> C[spaCy noun-chunk<br/>keyphrases]
    C --> D[Aggregate<br/>Counter + phrase→files map]
    D --> E[(analytics.json<br/>summary.json)]
    E --> F[Gemini in batches<br/>JSON-schema output]
    F --> G[Validate & repair<br/>every item]
    G --> H[(final_risk_summary.json<br/>ranked High → Low)]
```

**1. Extract.** Each report is cleaned, and spaCy pulls out noun phrases of 2 to 8 words (`"tight hole on connections"`, `"mud pump failure"`). Phrases are normalised (case, hyphens, punctuation), so `"Mud-Pump Failure"` and `"mud pump failure"` count as one issue.

**2. Aggregate.** A `Counter` tracks how often each issue appears, and a `defaultdict(set)` maps it to the exact file numbers it appeared in. Records are processed one at a time, so memory stays flat as the input grows.

**3. Classify.** Phrases go to Gemini in batches with a strict system prompt:
- six approved risk categories, with a priority order for ties
- a **deterministic scoring rubric**, e.g. +40 for a threat to well control or safety, +25 for recurring 5 or more times, −20 for administrative phrases
- explicit "Not Risk" rules for names, dates, meetings and routine operations

## The LLM guardrails

An LLM is the least reliable part of the pipeline, so its output is never trusted as-is:

| Guardrail | Why it's there |
|---|---|
| **Schema-constrained output** | Gemini is called with `response_json_schema`, so it must return typed JSON with enum-restricted categories and levels |
| **Re-keyed to the source** | Results are matched back to the input by normalised keyword. `keyword`, `count` and `file_numbers` always come from *our* data, never from the model |
| **Level derived from score** | The risk level is recomputed from the score (70+ High, 40+ Medium, 10+ Low), so a model that says "High" with a score of 35 can't produce a contradiction |
| **Repair, don't crash** | Missing items, unknown categories and out-of-range scores fall back to safe defaults. Reasoning text is capped at 25 words |
| **Retry with backoff** | Status codes 429 and 5xx are retried with exponential backoff (`delay × 2^attempt`). Other errors fail fast with a clear message |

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

Every risk links back to `file_numbers`, so a reviewer can open the original report in one step.

## Run it

```bash
python -m venv venv && source venv/bin/activate
python -m pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

**Step 1: extract keyphrases.** This needs no API key.

```bash
python main.py
# -> outputs/analytics.json, outputs/summary.json
```

**Step 2: classify the risks.**

```bash
cp .env.example .env        # add GEMINI_API_KEY (and optionally GEMINI_MODEL)
python risk_analysis.py
# -> outputs/final_risk_summary.json
```

| Flag | Default | Purpose |
|---|---|---|
| `--chunk-size` | 25 | phrases per Gemini call |
| `--max-retries` | 3 | retries on 429/5xx |
| `--retry-delay` | 10 | base seconds for backoff |
| `--model` | `gemini-2.5-flash` | any Gemini model |
| `--include-not-risk` | off | keep non-risk phrases in the output |

If Gemini is overloaded (`503`), use smaller batches and more retries: `--chunk-size 10 --max-retries 6 --retry-delay 20`.

**Input format:** an Excel sheet with no header row. Column A holds the report text and column B the file number. The path is set in `main.py`.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover phrase normalisation and deterministic ordering, `.env` loading, and which Gemini errors count as retryable.

## Project layout

```text
main.py                  step 1: extraction pipeline
risk_analysis.py         step 2: LLM classification CLI
src/
  excel_reader.py        streams records from Excel, skips empty rows
  cleaner.py             whitespace / newline normalisation
  keyphrase_extractor.py spaCy noun chunks, 2–8 word filter
  aggregator.py          phrase normalisation, counts, phrase→files map
  summary_generator.py   totals + top recurring issues
  llm_risk_analyzer.py   prompt, schema, batching, retries, validation, ranking
  json_writer.py
tests/
```

## Limits and next steps

- **Accuracy isn't measured yet.** The output is always well-formed, but whether each risk call is *right* needs a human-labelled answer set to score against (risk vs. not, category, level, score).
- **Speed.** For much larger datasets, switch extraction to spaCy's `nlp.pipe()` batch processing.
- **Wording variants.** Different phrasings of the same issue (`"26-inch hole"` vs `"26-inch hole section"`) are still counted separately. Embedding-based clustering would merge them.
