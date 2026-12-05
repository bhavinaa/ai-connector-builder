# Technical Architecture

Status: **draft**. Details marked *(verify in spike)* depend on the week-1 tooling spike.

## 1. Overview

A Python command-line harness. For each **trial** (one API × model × context mode × run), it
turns API docs into an Airbyte low-code manifest using an LLM, runs the manifest against the
real API, repairs on failure, scores the result against ground truth, and logs everything.

```
apis/<name>.yaml ──► [Ingest] ──► docs text
                                   │
                                   ▼
                     [Understand: LLM] ──► facts.json (base URL, auth, pagination, ...)
                                   │
                                   ▼
                      [Generate: LLM] ──► manifest.yaml
                                   │
                                   ▼
                       [Static validate] ──► [Run vs. real API]
                                   ▲                 │
                                   └──── errors ─────┘   repair loop, max 3 attempts
                                   │
                                   ▼
                       [Score vs. ground truth] ──► results.duckdb ──► Streamlit dashboard
```

## 2. Components

| Component | Responsibility | Location |
|-----------|----------------|----------|
| API configs | One YAML per API: docs source, auth, target endpoint, tier, in-Airbyte-catalog flag | `apis/` |
| Ground truth | Script that queries each API directly (no AI) and snapshots expected record IDs/count | `src/scoring/ground_truth.py`, `ground_truth/` |
| Model adapters | One interface `complete(prompt, model) -> Completion` (text, tokens, latency) with providers behind it | `src/models/` |
| Pipeline | Ingest, understand, generate, validate, run, repair | `src/pipeline/` |
| Scorer | Computes level reached, per-level pass/fail, failure category | `src/scoring/` |
| Results store | DuckDB table, one row per attempt | `src/results/` |
| Prompts | Versioned templates; version is logged with each attempt | `prompts/` |
| Reference connectors | Hand-built manifests: ground truth for "fix effort" and few-shot examples | `reference_connectors/` |
| CLI | `run --api X --model Y`, `run-all`, `report` | `src/cli.py` |
| Dashboard | Charts per hypothesis | `dashboard/app.py` |

## 3. Pipeline stages

1. **Ingest**: load docs (OpenAPI JSON/YAML for MVP). Trim large specs to the target endpoint
   plus shared definitions (auth, schemas) so they fit model context.
2. **Understand**: LLM extracts structured facts as JSON: base URL, auth type, pagination
   style, record path, fields.
3. **Generate**: LLM writes a manifest for the target stream from the facts (+ example
   manifests in few-shot mode).
4. **Static validate**: YAML parses and conforms to the Airbyte declarative manifest schema.
5. **Run**: execute the manifest with the Airbyte CDK and read a bounded number of records
   *(exact command: verify in spike)*.
6. **Repair**: on failure, send the error + current manifest back to the LLM. Max 3 attempts.
7. **Score**: compare output to ground truth (Section 5).
8. **Log**: write one row per attempt; save prompts, raw outputs, manifests to `runs/<run_id>/`.

## 4. Model layer

- Providers: OpenRouter and Groq (free tiers) for open-weight models; one closed model as
  baseline (pending decision); Ollama as an offline fallback.
- Temperature 0 (or lowest supported), fixed seed where supported.
- Responses cached by hash of (provider, model, prompt) to save free-tier quota on reruns.
- Keys only from environment variables; `.env.example` documents them.

## 5. Scoring

| Level | Check |
|-------|-------|
| 0 | YAML parse or schema validation fails |
| 1 | Read completes with HTTP 2xx and no exception |
| 2 | Records contain the expected fields with the expected types |
| 3 | Record IDs and count match the ground-truth snapshot for the bounded query |

**Failure taxonomy** (one tag per failed attempt): `auth`, `pagination`, `record_selection`,
`schema`, `invalid_yaml`, `hallucinated_field`, `docs_mismatch`, `rate_limit`,
`silent_incomplete`, `other`. `silent_incomplete` = reached Level 1–2 with no error, but fails
Level 3.

## 6. Results schema (one row per attempt)

`run_id, trial_id, timestamp, api_name, tier, in_airbyte_catalog, model, provider, context_mode,
docs_format, repeat_index, attempt_number, prompt_version, manifest_path, level_reached,
level_0..level_3, failure_category, error_message, records_returned, records_expected,
tokens_in, tokens_out, est_cost_usd, latency_seconds`

## 7. Tech stack

Python 3.11+, `airbyte-cdk` (pinned), DuckDB, Streamlit, pytest, ruff, pre-commit, GitHub
Actions for lint and tests.

## 8. Repo layout

```
apis/  ground_truth/  reference_connectors/  prompts/
src/{models,pipeline,scoring,results}/  src/cli.py
dashboard/app.py  tests/  docs/  runs/ (gitignored)
.env.example  pyproject.toml
```

## 9. Safety and limits

- Never commit secrets; `.env` is gitignored.
- Cap records per read; respect each API's documented rate limits; add a delay between calls.
- Record API name and date with each ground-truth snapshot, since public APIs change.
