# Key Design Decisions

Each entry: the decision, options considered, the choice, and why. Status is **Accepted** or
**Pending** (needs owner sign-off). v2 adds DD-16 to DD-24 and revises DD-04, DD-05, DD-08 and
DD-15 after a 3-reviewer plan review (Stripe, Google, Anthropic data/ML engineer personas). DD-25
sets the eval lineup and settles DD-15. DD-26 adds the Review Console and revises DD-24. DD-27 and DD-28 set infra and testing.

---

### DD-01: Generate declarative manifests, not Python code
**Status:** Accepted
**Options:** (a) LLM writes Python connector code; (b) LLM writes an Airbyte low-code YAML manifest.
**Choice:** (b).
**Why:** A manifest is small and structured, so output is easy to validate and each failure maps
to one section (e.g. wrong `field_path` → `record_selection`). Matches how Airbyte's own
Connector Builder works.
**Trade-off:** Can't express APIs that need custom code; acceptable for REST + JSON MVP.

### DD-02: Score with "levels of working", not pass/fail
**Status:** Accepted
**Choice:** Progressive levels 0–5; MVP covers 0–3.
**Why:** "It runs" and "it's correct" are different claims. Levels show *where* connectors break.

### DD-03: Ground truth comes from outside the AI
**Status:** Accepted
**Choice:** A plain script snapshots expected record IDs, count, and spot-check values for a
fixed bounded query, and is checked against the hand-built reference manifest.
**Why:** Scoring must not trust the model's own claims, and the ground-truth script must not
share the model's bugs.

### DD-04: Silent wrongness is a first-class failure (revised)
**Status:** Accepted
**Choice:** Each failure gets a `visibility` tag: `silent` if the read succeeded but failed
Level 2 **or** Level 3, `loud` if it errored. Causes are a separate, multi-value field.
**Why:** v1 only counted incomplete pagination as silent and missed wrong values and duplicates.
Separating cause from visibility also stops H2 from being true by definition.

### DD-05: Control for memorization with perturbed mock clones (revised)
**Status:** Accepted
**Choice:** Mock API variants clone popular APIs with renamed fields, paths, and cursor params.
Log `is_mock` and `in_airbyte_catalog`.
**Why:** v1 compared 2 off-catalog APIs to 4 others, which mixed memorization with difficulty,
and "not in Airbyte's catalog" doesn't mean "not in training data". A perturbed clone keeps
difficulty fixed and removes recall.

### DD-06: Model-agnostic adapter interface
**Status:** Accepted
**Choice:** One `complete(prompt, model)` interface; providers are adapters; model is a config value.
**Why:** Free tiers change or disappear; swapping models must not touch pipeline code.

### DD-07: Two-step generation, with the extraction step scored
**Status:** Accepted
**Choice:** docs → facts JSON → manifest. Each API config holds expected facts; facts JSON is
scored field by field.
**Why:** Separates "misread the docs" from "wrote the manifest wrong" as a measured result.

### DD-08: Repair loop: max 3 attempts, runtime errors only (revised)
**Status:** Accepted
**Choice:** Repair prompts contain only runtime errors and validator output. Never ground truth.
**Why:** A real user has no ground truth; leaking it would inflate repair success (H2).

### DD-09: Version prompts as files
**Status:** Accepted
**Why:** Logging `prompt_version` makes every result traceable to a prompt change.

### DD-10: Local CLI + DuckDB, no paid infrastructure
**Status:** Accepted
**Why:** Runs on a laptop for free; DuckDB is a single file that's easy to query and share.

### DD-11: Spike the Airbyte tooling before building the pipeline
**Status:** Accepted
**Why:** Airbyte's local tooling changes often; the spike must confirm the exact read command,
how errors appear in the message stream, and the manifest schema version.

---

### DD-16: Add a local mock API to the eval set
**Status:** Accepted
**Choice:** A FastAPI app provides 5 of 10 targets (see DD-25): perturbed clones of popular
business APIs plus one simulated internal company API, covering all 4 pagination styles.
**Why:** Stable, exact ground truth; deliberate pagination edge cases; unmemorized targets; a
cheap path to Levels 4–5 later. Real APIs remain for realism.

### DD-17: Measure ground-truth-free trust checks (H5)
**Status:** Accepted
**Choice:** Compute runtime signals (architecture §6) and report precision/recall against
ground-truth silent failures.
**Why:** The product's value depends on telling users when not to trust a connector. This turns
the project from "can LLMs do it" into evidence for the PRD's review design.

### DD-18: Level 3 must actually exercise pagination
**Status:** Accepted
**Choice:** Force a small page size so every bounded query spans at least 3 pages; compare IDs as
a multiset; require the last-page signal; cap pages and wall time.
**Why:** If the query fits on one page, a connector with no paginator passes Level 3.

### DD-19: Repeats must be independent samples
**Status:** Accepted
**Choice:** Cache key includes `repeat_index`; log provider-resolved model ID and date.
**Why:** v1's cache made all repeats identical, so variance would have been zero.

### DD-20: Report results as directional, per API
**Status:** Accepted
**Choice:** Report per-API tables with intervals (bootstrap over targets); phrase hypotheses as
directional.
**Why:** The real sample size is the number of targets (10), not trials (180).

### DD-21: Few-shot hold-out
**Status:** Accepted
**Choice:** Never give a target its own reference manifest as an example; log examples used.
**Why:** Otherwise the few-shot gain is copying the answer.

### DD-22: Every target has a reference manifest (solvability)
**Status:** Accepted
**Choice:** A hand-built manifest from the same trimmed docs exists for every target.
**Why:** OpenAPI specs often omit pagination details; unsolvable tasks must not be blamed on models.

### DD-23: Fix effort = component-level edits, not text diff
**Status:** Accepted
**Choice:** Count edits to key components (auth, record path, paginator type and params, schema)
needed to reach Level 3.
**Why:** Many valid manifests exist; YAML text diffs measure formatting, not effort.

### DD-24: Static charts instead of a Streamlit dashboard (revised by DD-26)
**Status:** Accepted
**Choice:** Generate static charts and a findings report from DuckDB. No metrics dashboard; the
only UI is the Review Console (DD-26).
**Why:** The dashboard was the lowest-value use of 5 weeks; the time goes to trust checks and
the mock API.

### DD-25: Eval lineup = business APIs data teams actually sync
**Status:** Accepted
**Options:** (a) easy public toy APIs (PokeAPI, JSONPlaceholder); (b) only popular SaaS APIs;
(c) a mix of well-known SaaS, long-tail SaaS, and mock clones of business APIs.
**Choice:** (c). Toy APIs are used only in the week-1 tooling spike.

| Group | Target | Category | Pagination | Role |
|---|---|---|---|---|
| Well-known (in Airbyte catalog) | Stripe (test mode) | Payments | Cursor | Hard + memorized; large spec tests trimming |
| Well-known | HubSpot (free developer account) | CRM | Cursor | Top data-team source; nested properties |
| Well-known | GitHub | Dev tools | Link header | Token auth; different pagination style |
| Long tail (not in catalog) | Lemon Squeezy (test mode) | Billing | Page number | Real business API, likely unmemorized |
| Long tail | Attio | CRM | Offset | Modern CRM outside Airbyte's catalog |
| Mock | Stripe-like billing clone | Payments | Cursor | Same difficulty as Stripe, renamed fields (H4) |
| Mock | HubSpot-like CRM clone | CRM | Cursor | Same idea for CRM (H4) |
| Mock | Shopify-like orders | E-commerce | Link header | E-commerce without a partner account |
| Mock | Zendesk-like tickets | Support | Offset | Support coverage |
| Mock | Internal company API | Internal | Continuation token | Custom auth header, nested data path |

**Why:** Toy APIs say nothing about connectors data teams pay for. A catalog check found 24 of
26 well-known SaaS tools already have Airbyte connectors, so the real long tail is lesser-known
SaaS and internal APIs. This lineup covers 5 business categories and all 4 pagination styles,
and enables a well-known vs. long-tail vs. unseen comparison. For in-catalog APIs, Airbyte's
production manifest is a second expert reference alongside ours.
**To verify in week 1:** Lemon Squeezy and Attio free/test access, terms of use, and that each
endpoint can return at least 3 pages of seeded test data. Swap for another long-tail business
API if either fails.

### DD-26: A Connector Review Console prototype, not a metrics dashboard
**Status:** Accepted
**Options:** (a) no UI; (b) a Streamlit metrics dashboard; (c) a thin prototype of the product's
review flow.
**Choice:** (c), in Streamlit, built in week 5 after real results exist. It shows one connector
at a time: manifest, level reached, trust flags, records preview, and approve / send to human.
**Why:** A charts dashboard repeats the report. A review console is the product the PRD
proposes, so users can test it (time to decision, which flags they trust) and the demo shows the
product instead of a chart. Building it last keeps it from eating time from the core loop.

### DD-27: Python-only stack, local infrastructure
**Status:** Accepted
**Options:** (a) separate React frontend + hosted backend in the cloud; (b) Python-only
(Streamlit + FastAPI + DuckDB), run locally with Docker Compose, CI on GitHub Actions.
**Choice:** (b).
**Why:** The value is the evaluation, not the web stack. A separate frontend and cloud hosting
would cost weeks and add nothing to the findings. Local + Docker keeps runs reproducible; an
optional read-only Streamlit Cloud deploy covers the public demo.

### DD-28: Test the grader before grading models
**Status:** Accepted
**Choice:** Reference manifests must reach Level 3, and a library of deliberately broken
manifests must receive the expected level, tags and trust flags, in CI (architecture §10).
**Why:** If the grader is wrong, every result is wrong. This is the first question a skeptical
interviewer asks.

---

### DD-12: Give the model the target endpoint vs. let it choose
**Status:** Pending
**Recommendation:** Give it. Tests connector building, not endpoint selection; keeps ground truth fixed.

### DD-13: Include a closed-model baseline
**Status:** Pending
**Recommendation:** Yes, one cheap closed model (a few dollars). Enables an "open vs. closed gap" finding.

### DD-14: Hosted free tiers vs. local models
**Status:** Pending
**Recommendation:** Hosted free tiers (OpenRouter, Groq), Ollama as fallback. Check free-tier
daily request limits against about 180 trials × up to 5 calls each; a small credit top-up may be
needed.

### DD-15: Hard-tier API (revised)
**Status:** Accepted (settled by DD-25)
**Choice:** Keep Stripe test mode but label it "memorized-hard" (it's in Airbyte's
catalog and widely known), and pair it with a lesser-known cursor-paginated API. Stripe's large
spec also makes spec trimming a real test.
