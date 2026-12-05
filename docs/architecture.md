# Technical Architecture

Status: **draft v2**. Details marked *(verify in spike)* depend on the week-1 tooling spike.

## 1. Overview

A Python command-line harness. For each **trial** (one target × model × context mode × repeat),
it turns API docs into an Airbyte low-code manifest using an LLM, runs the manifest against the
API, repairs on failure, scores the result against ground truth, computes ground-truth-free
trust checks, and logs everything.

```
apis/<name>.yaml ──► [Ingest + trim spec] ──► docs text (logged)
                                   │
                                   ▼
                     [Understand: LLM] ──► facts.json ──► scored vs. expected facts
                                   │
                                   ▼
                      [Generate: LLM] ──► manifest.yaml
                                   │
                                   ▼
                       [Static validate] ──► [Run vs. real or mock API]
                                   ▲                 │
                                   └─ runtime errors ┘   repair loop, max 3 attempts
                                   │
                         ┌─────────┴──────────┐
                         ▼                    ▼
              [Score vs. ground truth]   [Trust checks (no ground truth)]
                         └─────────┬──────────┘
                                   ▼
                            results.duckdb ──► charts + findings report
                                   │
                                   ▼
                          Review Console (prototype)
```

## 2. Components

| Component | Responsibility | Location |
|-----------|----------------|----------|
| API configs | One YAML per target: docs source, auth, target endpoint, group (well-known, long-tail, mock), business category, `in_airbyte_catalog`, `is_mock`, **expected facts** (base URL, auth type, pagination style, record path, cursor field) | `apis/` |
| Mock API | Local FastAPI app serving synthetic data with configurable pagination (offset, page number, cursor, link header), invented field names, perturbed clones of Stripe/HubSpot/Shopify/Zendesk, a simulated internal company API, and (phase 2) injectable 429/5xx errors | `mock_api/` |
| Ground truth | Script that queries each target directly (no AI) and snapshots expected record IDs, count, and spot-check values; validated against the reference manifest | `src/scoring/ground_truth.py`, `ground_truth/` |
| Reference manifests | A hand-built manifest for every target: proves solvability and is used for fix-effort scoring and few-shot examples | `reference_connectors/` |
| Model adapters | One interface `complete(prompt, model) -> Completion` (text, tokens, latency, resolved model ID) | `src/models/` |
| Pipeline | Ingest, understand, generate, validate, run, repair | `src/pipeline/` |
| Scorer | Level reached, per-level pass/fail, failure cause and visibility | `src/scoring/` |
| Trust checks | Ground-truth-free signals that flag a connector as "review this" | `src/scoring/trust_checks.py` |
| Results store | DuckDB table, one row per attempt | `src/results/` |
| Prompts | Versioned templates; version is logged with each attempt | `prompts/` |
| CLI | `run --api X --model Y`, `run-all`, `report` | `src/cli.py` |
| Report | Static charts and a findings summary from DuckDB | `report/` |
| Review Console | Prototype UI (Streamlit): pick a target and trial, view manifest, level, trust flags and records preview; approve or send to human. Reads DuckDB and `runs/`; can trigger one live trial | `console/` |

## 3. Pipeline stages

1. **Ingest**: load the OpenAPI spec and trim it to the target endpoint plus the definitions it
   references (auth, schemas, pagination params). The trimmed text is logged, because trimming
   can remove or reveal the answer.
2. **Understand**: LLM extracts facts as JSON. Each fact is scored against the config's
   expected facts, so "misread the docs" is measured separately from "wrote bad YAML".
3. **Generate**: LLM writes a manifest from the facts. In few-shot mode, examples come from
   `reference_connectors/` **excluding the target's own manifest**; the examples used are logged.
4. **Static validate**: YAML parses and conforms to the declarative manifest schema of the
   pinned `airbyte-cdk`. Schema-valid does not mean correct.
5. **Run**: execute the manifest with the pinned CDK using a config and configured catalog, and
   parse the Airbyte message stream (records, logs, traces) rather than relying on exceptions
   *(exact invocation: verify in spike)*. Every read has a page cap and a wall-time cap;
   hitting a cap is recorded, not treated as success.
6. **Repair**: on failure, send **only runtime errors and validator output** plus the current
   manifest back to the LLM. Never ground-truth diffs. Max 3 attempts.
7. **Score**: levels and failure tags (Section 5).
8. **Trust checks**: compute signals (Section 6) on the final attempt.
9. **Log**: one row per attempt; prompts, raw outputs, manifests, and trimmed docs saved to
   `runs/<run_id>/`.

## 4. Model layer

- Providers: OpenRouter and Groq (free tiers) for open-weight models; one closed model as
  baseline (pending decision); Ollama as an offline fallback.
- Fixed low temperature for all trials; 3 repeats per configuration to measure variance.
- Response cache keyed on `(provider, model, prompt, repeat_index)`, so reruns are free but
  repeats are independent samples.
- Log the provider-resolved model ID and date with every call; free-tier models can change
  without notice.
- Separate provider errors (LLM rate limits, timeouts) from API errors so harness problems
  aren't counted as connector failures.
- Keys only from environment variables; `.env.example` documents them.

## 5. Scoring

| Level | Check |
|-------|-------|
| 0 | YAML parse or schema validation fails |
| 1 | Read completes, no error-level messages in the Airbyte message stream, at least 1 record |
| 2 | Harness validates records itself (Airbyte does not enforce the declared schema): expected fields and types present, and spot-check values match ground truth (e.g. amount units, timestamp format) |
| 3 | Bounded query forced to span **at least 3 pages** (small page size); record IDs match ground truth **as a multiset** (catches duplicates); last-page signal reached; page cap not hit |

**Failure tags** use two fields per failed attempt:
- **cause** (one or more): `auth`, `pagination`, `record_selection`, `schema`, `value_mapping`,
  `invalid_yaml`, `schema_version_drift`, `hallucinated_field`, `docs_mismatch`, `other`.
  Provider errors are logged separately as `provider_error`.
- **visibility**: `loud` (the read errored) or `silent` (the read succeeded but failed Level 2
  or Level 3).

Tags are assigned by rules; the owner hand-audits 20–30 tagged failures and reports agreement.

## 6. Trust checks (H5)

Signals computed **without ground truth**, as a real product would have to:

| Signal | Flags when |
|--------|------------|
| Pagination expected but absent | Docs/facts describe pagination but the manifest has no paginator |
| No terminal page | Read stopped without a last-page signal (`has_more=false`, no `next` link, short page) |
| Suspicious count | Record count is an exact multiple of the page size |
| Total mismatch | API returns a `total`/`count` field that differs from records read |
| Duplicates | Same record ID appears more than once |
| Facts vs. manifest disagree | facts.json says one pagination/record path, manifest uses another |
| Schema mismatch | Records don't match the OpenAPI response schema |

A connector is **flagged** if any signal fires. Report precision and recall of "flagged" against
the ground-truth `silent` label, per signal and combined.

## 7. Results schema (one row per attempt)

`run_id, trial_id, timestamp, api_name, api_group, category, is_mock, in_airbyte_catalog, model, provider,
resolved_model_id, temperature, context_mode, few_shot_examples, docs_format, spec_tokens,
repeat_index, attempt_number, prompt_version, cdk_version, manifest_path, facts_score,
level_reached, level_0..level_3, failure_causes, visibility, error_message, records_returned,
records_expected, pages_fetched, hit_page_cap, trust_signals, flagged, fix_effort_edits,
tokens_in, tokens_out, est_cost_usd (list price), latency_seconds`

## 8. Tech stack

Python 3.11+, `airbyte-cdk` (pinned), FastAPI + uvicorn (mock API), DuckDB, matplotlib or
Altair for charts, Streamlit (Review Console), pytest, ruff, Docker Compose, pre-commit, GitHub Actions for lint
and tests.

## 9. Infrastructure

Everything runs on a laptop; no cloud servers (DD-27).

| Layer | What | Notes |
|-------|------|-------|
| Backend | Python harness (pipeline, scoring, trust checks), FastAPI mock API, DuckDB file | The only stateful piece is `results.duckdb` plus `runs/` |
| Frontend | Streamlit Review Console | Python only; reads DuckDB and `runs/` |
| Local services | `docker-compose.yml` starts the mock API and the harness | One command to reproduce a run |
| CI | GitHub Actions: ruff + pytest on every PR | No live API or LLM calls in CI |
| Secrets | API keys from environment variables; `.env.example` documents them | Never committed; CI needs none |
| Demo hosting (optional) | Read-only console on Streamlit Community Cloud, reading a published results file | Public demo link; no live LLM calls |

## 10. Testing strategy

The grader must be trustworthy before any model is graded.

| Test type | What it checks | Runs in CI |
|-----------|----------------|------------|
| Unit | Level scoring, failure tagging, each trust check, on small fixed inputs | Yes |
| Test the tester | Every reference manifest reaches Level 3 against its target; deliberately broken manifests (no paginator, wrong record path, duplicated pages, wrong value units) get the expected level, tags and trust flags | Yes (mock targets); real targets run manually |
| Mock API | Each pagination style returns correct pages and a correct last-page signal; seeded data is deterministic | Yes |
| Integration | One full trial end to end against the mock API using a recorded LLM response (no network) | Yes |
| Ground-truth cross-check | Ground-truth script and reference manifest return the same IDs; if not, one of them is wrong | Manual, before experiments |
| Tag audit | Owner hand-checks 20–30 rule-assigned failure tags and reports agreement | Manual, week 4 |

**Planned test layout:** `tests/unit/`, `tests/grader/` (reference and broken manifests in
`tests/fixtures/broken_manifests/`), `tests/mock_api/`, `tests/integration/` (recorded LLM
responses in `tests/fixtures/llm_responses/`).

## 11. Repo layout

See the README for the annotated folder structure.

```
apis/  mock_api/  ground_truth/  reference_connectors/  prompts/
src/{models,pipeline,scoring,results}/  src/cli.py
console/  report/  tests/  docs/  runs/ (gitignored)
.env.example  pyproject.toml
```

## 10. Safety and limits

- Never commit secrets; `.env` is gitignored.
- Cap pages, records, and wall time per read; respect each API's documented rate limits.
- Record the API version and date with each ground-truth snapshot, since public APIs change.
