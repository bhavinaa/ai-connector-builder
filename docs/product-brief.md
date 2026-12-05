# Product Brief: AI Connector Builder

Status: **draft**. Open decisions are tracked in [design-decisions.md](design-decisions.md).

## 1. The problem

**Business problem.** Data integration platforms compete on catalog coverage: "do you connect to
the tools my company uses?" Catalogs hold hundreds of connectors, but companies use thousands of
SaaS tools and internal APIs. The long tail is where customers get stuck.

**Why the long tail stays unserved.**
- Each new connector needs an engineer to read API docs, then handle auth, pagination, record
  shapes, and edge cases. That takes hours to days per connector.
- Demand for any single long-tail API is small, so the platform can't justify the engineering
  cost, and customers either build it themselves or churn to another tool.
- Connectors that do get built break when APIs change, adding ongoing maintenance cost.

**Who feels it.**
| Persona | Pain |
|---------|------|
| Data engineer at a customer | Needs a niche connector now; building one by hand is slow and tedious. |
| Analyst without engineering skills | Can't build a connector at all; blocked on engineering. |
| Connector-platform PM | Must decide which connectors to build, and can't cover the long tail with headcount. |

## 2. The intended solution

An **AI Connector Assistant**: the user points it at an API's documentation, and it generates a
connector (an Airbyte low-code manifest), tests it against the real API, repairs its own errors,
and reports **how confident** it is that the connector is correct, so a human reviews only
where needed.

**This project does not build that product.** It builds the **evidence** a PM needs before
committing to it: a test harness that measures how well today's LLMs generate connectors, where
they fail, and whether those failures are detectable. The findings feed a PRD.

## 3. Value

**For the business (if the assistant works):**
- **Coverage**: more connectors without adding headcount, closing deals blocked on missing ones.
- **Speed**: connector build time drops from hours/days to minutes plus a review.
- **Self-serve**: non-engineers can create connectors, expanding the user base.

**The key risk to the value: silent wrongness.** A connector that errors is cheap: the user sees
it and fixes it. A connector that runs and quietly misses data is expensive: bad numbers reach
dashboards and decisions, and trust in the platform drops. The product only creates value if it
can tell users *when not to trust it*. Measuring this is the core of the project.

**For the owner (portfolio):** practice in ecosystem research, eval design, reliability
analysis, and turning data into a PRD.

## 4. Research question and hypotheses

**Question:** Given a REST API's docs and a target endpoint, how far up the levels ladder does
an LLM-generated manifest get, which failure types stop it, and do those failures announce
themselves or stay silent?

| ID | Hypothesis | Product implication if true |
|----|------------|-----------------------------|
| H1 | Most models reach Level 1 (runs); the big drop is at Level 3 (pagination). | Review UI should focus on pagination. |
| H2 | The repair loop fixes loud errors (auth, YAML, record path) but not silent ones. | Automated repair is not enough; need completeness checks. |
| H3 | Few-shot examples help more than a bigger model. | Invest in context/retrieval, not model spend. |
| H4 | Scores are higher on APIs already in Airbyte's catalog (memorization). | Benchmarks on popular APIs overstate long-tail performance. |

**Levels of "working"** (score the highest level reached):
| Level | Meaning |
|-------|---------|
| 0 | Manifest invalid / does not parse |
| 1 | Runs without errors (auth OK, HTTP 2xx) |
| 2 | Returns correct records (right fields and shape) |
| 3 | Returns all records (pagination correct) for a bounded query |
| 4 | Incremental sync works (phase 2) |
| 5 | Handles rate limits and schema changes (stretch) |

## 5. MVP scope

**In:**
- REST + JSON APIs with no auth or API key/token auth.
- One stream (endpoint) per API, full refresh only, Levels 0–3.
- 6 APIs: 2 easy, 2 medium, 1 hard, with at least 2 not in Airbyte's catalog.
- 3 models: 2 open-weight (free tiers) + 1 cheap closed baseline (pending decision).
- Zero-shot vs few-shot; up to 3 repair attempts; 3 repeat runs per configuration.
- About 6 × 3 × 2 × 3 = 108 trials.

**Out (for now):** OAuth, GraphQL, multiple streams per API, incremental sync (phase 2),
rate-limit handling, loading into a warehouse, HTML-vs-OpenAPI docs experiment (phase 2), any
production UI.

## 6. Success metrics

**Project success (the research is done when):**
- About 100+ trials logged and reproducible from logged config.
- Each hypothesis has one chart and a two-sentence answer.
- At least 3 documented surprises (docs vs. real behavior, interesting model failures).
- Enough evidence to write the PRD.

**Product metrics the findings should estimate (for the PRD):**
- % of connectors reaching Level 3 with no human edits.
- % of failures that are silent vs. loud.
- Human fix effort: how much the AI manifest differs from a hand-built reference.
- Cost and latency per working connector.
