# Product Brief: AI Connector Builder

Status: **draft v2**, revised after a 3-reviewer plan review. Open decisions are tracked in
[design-decisions.md](design-decisions.md).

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

These personas are assumptions until validated by user interviews (Section 8).

## 2. The intended solution

An **AI Connector Assistant**: the user points it at an API's documentation, and it generates a
connector (an Airbyte low-code manifest), tests it against the real API, repairs its own errors,
and **flags connectors it can't vouch for** using runtime trust checks, so a human reviews only
where needed.

**This project does not build that product.** It builds the **evidence** a PM needs before
committing to it: a harness that measures how well today's LLMs generate connectors, where they
fail, whether failures are silent, and whether cheap trust checks can catch the silent ones.

It also ships a thin **Connector Review Console** prototype (DD-26): pick a target, see the
generated manifest, the level reached, the trust flags ("pagination stopped early: review
this"), and approve or send to a human. The console makes the PRD tangible and is what real
users test (Section 8).

## 3. Competitive context

Airbyte's Connector Builder already offers AI assistance for generating low-code connectors
(verify current capabilities before publishing). This project is positioned as an
**independent evaluation of AI-generated connectors**, focused on what shipped tools don't
report publicly: silent-failure rates and whether they can be detected. Where feasible, the owner
runs Airbyte's AI assist by hand on 3–4 of the same APIs as a baseline.

## 4. Value

**For the business (if the assistant works):**
- **Coverage**: more connectors without adding headcount, closing deals blocked on missing ones.
- **Speed**: connector build time drops from hours/days to minutes plus a review.
- **Self-serve**: non-engineers can create connectors, expanding the user base.

**The key risk to the value: silent wrongness.** A connector that errors is cheap: the user sees
it and fixes it. A connector that runs and quietly returns incomplete or wrong data is expensive:
bad numbers reach dashboards and decisions, and trust in the platform drops. The product only
creates value if it can tell users *when not to trust it*. Measuring that is the core of the
project (H5).

## 5. Research question and hypotheses

**Question:** Given a REST API's docs and a target endpoint, how far up the levels ladder does
an LLM-generated manifest get, how often does it fail *silently*, and can cheap runtime checks
catch those silent failures without ground truth?

With about 10 eval targets, results are **directional**: reported per API with intervals, not as
general claims.

| ID | Hypothesis | Product implication if true |
|----|------------|-----------------------------|
| H1 | Most runnable connectors fail at Level 3 (pagination), not earlier. | Review UI should focus on pagination. |
| H2 | Repair fixes most loud failures; most *final* failures are silent. | Automated repair isn't enough; need trust checks. |
| H3 | Few-shot examples improve results more than switching model. | Invest in context/retrieval, not model spend. |
| H4 | Models score higher on real popular APIs than on perturbed mock clones of them. | Benchmarks on popular APIs overstate long-tail performance. |
| H5 | Ground-truth-free trust checks catch most silent failures at a tolerable false-alarm rate. | Ship the checks as the "review this" signal; set thresholds from the data. |

**Levels of "working"** (score the highest level reached):
| Level | Meaning |
|-------|---------|
| 0 | Manifest invalid / does not parse |
| 1 | Read completes with no error messages and returns at least 1 record |
| 2 | Records have the right fields, types, and values (spot-checked fields) |
| 3 | Returns exactly the right records across at least 3 pages, and reaches the last page |
| 4 | Incremental sync works (phase 2, on the mock API) |
| 5 | Handles rate limits and errors (phase 2, mock API fault injection) |

## 6. MVP scope

**In:**
- REST + JSON APIs with no auth or API key/token auth.
- One stream (endpoint) per target, full refresh only, Levels 0–3, plus trust checks (H5).
- **10 business eval targets** (DD-25) across payments, CRM, support, e-commerce, dev tools and
  internal APIs: 3 well-known APIs in Airbyte's catalog (Stripe, HubSpot, GitHub), 2 long-tail
  APIs outside it (Lemon Squeezy, Attio), and 5 mocks (clones of Stripe, HubSpot, Shopify and
  Zendesk with renamed fields, plus a simulated internal company API). All 4 pagination styles
  are covered.
- 3 models: 2 open-weight (free tiers) + 1 cheap closed baseline (pending decision).
- Zero-shot vs few-shot (never using the target's own reference manifest); up to 3 repair
  attempts; 3 repeats per configuration.
- About 10 × 3 × 2 × 3 = 180 trials.
- A reference manifest for every target, proving each task is solvable from the given docs.
- Static charts and a findings report.
- A Connector Review Console prototype (DD-26), built in week 5 on top of real results.

**Out (for now):** OAuth, GraphQL, multiple streams per target, Levels 4–5 (phase 2),
loading into a warehouse, HTML-vs-OpenAPI docs experiment, a production UI (the console is a
prototype), a metrics dashboard.

## 7. Success metrics

**Project success (the research is done when):**
- About 180 trials logged and reproducible from logged config.
- Each hypothesis has one chart and a two-sentence answer, with per-API results.
- Trust-check precision and recall against silent failures are reported (H5).
- At least 3 documented surprises (docs vs. real behavior, interesting model failures).
- Enough evidence to write the PRD.
- Console prototype tested by at least 3 data engineers (Section 8).

**Product metrics the findings should estimate (for the PRD):**
- % of connectors reaching Level 3 with no human edits.
- % of final failures that are silent vs. loud.
- Trust-check recall on silent failures, and false-alarm rate on correct connectors.
- Human fix effort: number of component-level edits needed to reach Level 3.
- Cost (tokens priced at list rates) and latency per working connector.

## 8. User validation

Before writing the PRD, the owner interviews 3–5 data engineers or analytics engineers about
how they build long-tail connectors today, what a silent failure has cost them, and what would
make them trust a generated connector. Quotes go in the findings write-up.

**Prototype test.** In week 5, 3–5 data engineers each use the Review Console on one connector.
Record time to a decision, which trust flags they believed, and where they would still read the
YAML. "Validated with users" beats "interviewed users".

## 9. Milestones

| Week | Milestone | Done when |
|------|-----------|-----------|
| 1 | Foundations | Tooling spike passes (manifest runs locally vs. PokeAPI); repo scaffolded; one model adapter works; owner hand-builds 2 reference manifests |
| 2 | Eval set | Mock API with 4 pagination styles; 10 target configs with expected facts and ground truth; reference manifest for every target |
| 3 | Pipeline | Generate, validate, run, repair, score end to end; results in DuckDB |
| 4 | Experiments | All 180 trials run; trust checks scored; failure tags hand-audited |
| 5 | Packaging | Charts, findings report, Review Console, prototype tests, PRD, demo video, public write-up |

## 10. Beyond the MVP: evidence that makes it stand out

The MVP proves the core loop. These items turn it into evidence few portfolios have:

| Item | What it is | Why it matters |
|------|------------|----------------|
| Prototype user test | Section 8 | Real users acting on the trust flags, not just opinions |
| Reusable benchmark | Publish the 10 targets, ground truth and scorer as an open connector eval anyone can rerun with new models | Other people using your work is the strongest signal |
| Business case in the PRD | Hand-built connector cost vs. AI + review cost vs. cost of a silent failure, using measured rates | Turns findings into a roadmap decision |
| Upstream contribution | Share a trust check or pagination finding with the Airbyte community (issue, PR or post) | Public reaction from the connector platform itself |
| One quotable finding | e.g. score on Stripe vs. its renamed-field clone (H4) | The sentence people remember and repeat |

Priority order: core loop first, then the console on real results, then users and publishing.
