# Key Design Decisions

Each entry: the decision, options considered, the choice, and why. Status is **Accepted** or
**Pending** (needs owner sign-off).

---

### DD-01: Generate declarative manifests, not Python code
**Status:** Accepted
**Options:** (a) LLM writes Python connector code; (b) LLM writes an Airbyte low-code YAML manifest.
**Choice:** (b).
**Why:** A manifest is small and structured, so output is easy to validate and each failure maps
to one section (e.g. wrong `field_path` → `record_selection`). Less surface for bugs unrelated to
understanding the API. Matches how Airbyte's own Connector Builder works.
**Trade-off:** Can't express APIs that need custom code; acceptable for REST + JSON MVP.

### DD-02: Score with "levels of working", not pass/fail
**Status:** Accepted
**Options:** (a) binary pass/fail; (b) progressive levels 0–5.
**Choice:** (b), MVP covers 0–3.
**Why:** "It runs" and "it's correct" are different claims. Levels show *where* connectors
break, which is what the PRD needs.

### DD-03: Ground truth comes from outside the AI
**Status:** Accepted
**Choice:** A plain script queries each API for a fixed, bounded query and snapshots expected
record IDs and count.
**Why:** Scoring must not trust the model's own claims. Bounded queries keep snapshots stable.

### DD-04: Treat silent wrongness as a first-class failure
**Status:** Accepted
**Choice:** Tag `silent_incomplete` when a connector runs without error but fails Level 3.
**Why:** This is the main risk to the product's value (see product brief, Section 3).

### DD-05: Include lesser-known APIs to control for memorization
**Status:** Accepted
**Choice:** At least 2 of 6 APIs are not in Airbyte's connector catalog; log `in_airbyte_catalog`.
**Why:** Airbyte's public repo has manifests for popular APIs (e.g. PokeAPI), so models may
recall rather than read docs. Comparing the two groups tests H4.

### DD-06: Model-agnostic adapter interface
**Status:** Accepted
**Choice:** One `complete(prompt, model)` interface; providers are adapters; model is a config value.
**Why:** Free tiers change or disappear; swapping models must not touch pipeline code.

### DD-07: Two-step generation (understand, then generate)
**Status:** Accepted
**Options:** (a) one prompt: docs → manifest; (b) docs → facts JSON → manifest.
**Choice:** (b).
**Why:** The facts JSON is logged, so we can tell whether a failure came from misreading the docs
or from writing the manifest wrong. That distinction is a finding.

### DD-08: Repair loop capped at 3 attempts
**Status:** Accepted
**Why:** Enough to measure repair value (H2) without burning free-tier quota. Every attempt is
logged as its own row.

### DD-09: Version prompts as files
**Status:** Accepted
**Why:** Prompt changes change results; logging `prompt_version` makes every result traceable.

### DD-10: Local CLI + DuckDB + Streamlit, no paid infrastructure
**Status:** Accepted
**Why:** Runs on a laptop for free; DuckDB is a single file that's easy to query and share.

### DD-11: Spike the Airbyte tooling before building the pipeline
**Status:** Accepted
**Why:** Airbyte's local tooling changes often; if running a manifest locally is hard, the
fallback (a thin custom executor for a manifest subset) changes the architecture.

---

### DD-12: Give the model the target endpoint vs. let it choose
**Status:** Pending
**Options:** (a) config names the endpoint; (b) model picks from the docs.
**Recommendation:** (a). Tests connector building, not endpoint selection; keeps ground truth fixed.

### DD-13: Include a closed-model baseline
**Status:** Pending
**Options:** (a) open-weight only; (b) add one cheap closed model (a few dollars total).
**Recommendation:** (b). Enables an "open vs. closed gap" finding.

### DD-14: Hosted free tiers vs. local models
**Status:** Pending
**Recommendation:** Hosted free tiers (OpenRouter, Groq), Ollama as fallback. No GPU needed.

### DD-15: Hard-tier API
**Status:** Pending
**Recommendation:** Stripe test mode: free, token auth, cursor pagination, and writable (useful
for Level 4 later).
