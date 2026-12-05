# AI Connector Builder

**Can an LLM read API docs and build a working data connector, and can we tell when it
silently gets the data wrong?**

An independent evaluation of LLM-generated [Airbyte](https://airbyte.com) low-code connectors.
For each target API, a model reads the docs, writes a connector manifest, runs it, repairs its
own errors, and is scored against independently collected ground truth. Cheap runtime
**trust checks** then try to flag connectors that run fine but return incomplete or wrong data,
without access to ground truth.

> Status: **planning**. Docs are written; the week-1 tooling spike is next. No results yet.

## Why it matters

Integration platforms can't hand-build connectors for the long tail of SaaS and internal APIs.
AI generation could close that gap, but only if users know **when not to trust** a generated
connector. A connector that errors is cheap to fix; one that quietly drops records puts wrong
numbers in dashboards. This project measures both.

## What it measures

| Level | Meaning |
|-------|---------|
| 0 | Manifest invalid |
| 1 | Runs and returns records |
| 2 | Right fields, types and values |
| 3 | Exactly the right records across at least 3 pages |

Plus: which failures are **loud** (errors) vs. **silent** (runs, wrong data), and the
precision/recall of trust checks at catching the silent ones.

## Eval set (10 targets)

| Group | Targets |
|-------|---------|
| Well-known (in Airbyte's catalog) | Stripe, HubSpot, GitHub |
| Long tail (not in the catalog) | Lemon Squeezy, Attio |
| Mock (local, renamed fields) | Stripe-like billing, HubSpot-like CRM, Shopify-like orders, Zendesk-like tickets, an internal company API |

Covers payments, CRM, support, e-commerce, dev tools and internal APIs, and all 4 pagination
styles. 3 models × zero-/few-shot × 3 repeats ≈ 180 trials.

## Folder structure (planned)

```
ai-connector-builder/
├── docs/                    # Product brief, architecture, design decisions
├── apis/                    # One YAML per target: docs source, auth, endpoint, expected facts
│   └── stripe.yaml
├── mock_api/                # FastAPI app serving the 5 mock targets
│   ├── app.py
│   └── data/                # Seeded synthetic records
├── ground_truth/            # Expected record IDs, counts and spot-check values per target
├── reference_connectors/    # Hand-built manifest for every target (the answer key)
├── prompts/                 # Versioned prompt templates (understand, generate, repair)
├── src/
│   ├── cli.py               # run --api X --model Y | run-all | report
│   ├── models/              # One adapter per LLM provider (OpenRouter, Groq, closed baseline)
│   ├── pipeline/            # ingest → understand → generate → validate → run → repair
│   ├── scoring/             # Levels, failure tags, ground_truth.py, trust_checks.py
│   └── results/             # DuckDB writer and queries
├── console/                 # Connector Review Console prototype (Streamlit)
├── report/                  # Static charts and findings report
├── tests/
│   ├── unit/                # Scoring, tagging, trust checks
│   ├── grader/              # "Test the tester": reference + deliberately broken manifests
│   ├── mock_api/            # Pagination styles and last-page signals
│   ├── integration/         # One full trial with a recorded LLM response (offline)
│   └── fixtures/            # broken_manifests/, llm_responses/
├── runs/                    # Per-run prompts, outputs, manifests (gitignored)
├── .github/workflows/ci.yml # ruff + pytest on every PR (no live API/LLM calls)
├── docker-compose.yml       # Mock API + harness, one-command reproduction
├── .env.example             # Required API keys (never commit real ones)
└── pyproject.toml
```

## Stack

| Layer | Choice |
|-------|--------|
| Backend | Python pipeline, FastAPI mock API, DuckDB |
| Frontend | Streamlit Review Console (prototype) |
| Infra | Local + Docker Compose; GitHub Actions CI; optional Streamlit Cloud demo |
| Testing | pytest: unit, grader ("test the tester"), mock API, offline integration |

## Docs

- [Product brief](docs/product-brief.md): problem, solution, value, hypotheses, scope, milestones
- [Technical architecture](docs/architecture.md): pipeline, scoring, trust checks, infra, testing
- [Design decisions](docs/design-decisions.md): every key choice, options considered, and why

## Roadmap

| Week | Milestone |
|------|-----------|
| 1 | Tooling spike, scaffold, first model adapter, 2 hand-built reference manifests |
| 2 | Mock API, 10 target configs, ground truth, reference manifests |
| 3 | End-to-end pipeline into DuckDB |
| 4 | All trials run, trust checks scored, failure tags audited |
| 5 | Charts, Review Console, user tests, PRD, demo video, write-up |
