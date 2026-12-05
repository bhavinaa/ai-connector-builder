# Project Scope: AI Connector Builder (draft)

Status: **draft — open decisions at the bottom need owner sign-off.**

## Problem
Data platforms list hundreds of connectors, but companies use thousands of APIs. Each missing
connector costs an engineer hours to days to build. LLMs promise to generate connectors from API
docs, but nobody has clearly measured how reliable they are, where they fail, or whether the
failures are detectable. Loud failures (errors) are cheap; the expensive failure is a connector
that runs fine and quietly misses data.

## Who cares
- **Data engineer**: needs a niche connector fast.
- **Connector-platform PM**: decides how much to automate and where a human must review.
- **Analyst without engineering skills**: wants self-serve connectors.

## Research question
Given a REST API's docs and a target endpoint, how far up the levels ladder (0–3) does an
LLM-generated Airbyte low-code manifest get, which failure types stop it, and do those failures
announce themselves or stay silent?

## Hypotheses
| ID | Hypothesis |
|----|------------|
| H1 | Most models reach Level 1 (it runs); the big drop is at Level 3 (pagination). |
| H2 | The repair loop fixes loud errors (auth, YAML, record path) but not silent ones (incomplete pagination). |
| H3 | Few-shot example manifests help more than switching to a bigger model. |
| H4 | Scores are higher on APIs already in Airbyte's catalog than on lesser-known ones (memorization). |

## Levels of "working"
| Level | Meaning |
|-------|---------|
| 0 | Manifest invalid / does not parse |
| 1 | Runs without errors (auth OK, HTTP 2xx) |
| 2 | Returns correct records (right fields and shape) |
| 3 | Returns all records (pagination correct) for a bounded query |

Levels 4 (incremental sync) and 5 (rate limits / schema changes) are phase 2+.

## MVP scope (in)
- REST + JSON APIs with no auth or API key/token auth.
- One stream (endpoint) per API, full refresh only.
- 6 APIs: 2 easy, 2 medium, 1 hard, with at least 2 not in Airbyte's catalog.
- 3 models: 2 open-weight (free tiers), 1 cheap closed baseline.
- 2 context modes: zero-shot and few-shot. Up to 3 repair attempts.
- 3 repeat runs per configuration, for variance.
- About 6 × 3 × 2 × 3 = 108 trials.

## Out of scope (for now)
OAuth, GraphQL, multiple streams per API, incremental sync (Level 4, phase 2), rate-limit handling
(Level 5), loading into a warehouse, and the HTML-vs-OpenAPI docs experiment (phase 2).

## Ground truth
For each API: one fixed, bounded query with known record IDs and count, captured by a plain
script independent of the AI.

## Project is done when
- About 100+ trials are logged and reproducible.
- Each hypothesis has one chart and a two-sentence answer.
- At least 3 documented surprises.
- There is enough evidence to write the PRD.

## Open decisions (owner)
1. **Endpoint choice**: give the model the target endpoint (recommended), or make it pick one from the docs?
2. **Closed baseline**: include one cheap closed model (recommended, a few dollars)?
3. **Python comfort**: none, basic, or solid? (Sets how much the docs explain.)
4. Any hypotheses or out-of-scope items to add or drop?
