# Technical decisions

Numbered sequentially. Entries are never deleted; a replaced decision is marked superseded.

## D-001: Approval enforced server-side; destructive actions stay simulated (2026-09-17)
- **Problem:** An agent that reads untrusted telemetry must not be able to turn a prompt or a tool
  output into production write access.
- **Decision:** The investigation graph has no mutation tools. `POST /incidents/{id}/approval` is a
  separate route that checks persisted incident status. Only `github_issue` executes (when GitHub
  credentials exist); rollback, config and code actions are recorded as simulations.
- **Reasoning:** Safe by construction. The model can propose but never act.
- **Alternatives considered:** Not recorded.
- **Trade-offs:** The eval's resolution metric scores the *proposal*, not real service recovery.
- **Consequences:** A real executor needs a policy-scoped deployment tool behind the same approval gate.
  The route itself was hardened later (D-005).
- **Status:** Accepted

## D-002: Hybrid retrieval with reciprocal-rank fusion (2026-09-17)
- **Problem:** Runbook search needs both semantic matches and exact terms (status codes, error names).
- **Decision:** Run pgvector cosine search and PostgreSQL `ts_rank_cd` full-text search, then merge
  the rankings with RRF (k=60). Without an OpenAI key, use deterministic 256-dimensional hash
  embeddings.
- **Reasoning:** RRF combines ranks, so it doesn't assume vector and FTS scores share a scale. One
  PostgreSQL holds both indexes. The hash fallback keeps the project runnable offline.
- **Alternatives considered:** Not recorded.
- **Trade-offs:** The embedding dimension is fixed in the schema; the offline embeddings are weak
  semantically.
- **Consequences:** Changing the embedding model or dimension needs a migration and re-ingestion.
- **Status:** Accepted

## D-003: The evidence window comes from the incident, never from the model (2026-10-07)
- **Problem:** Back-to-back eval cases leaked into each other: the previous case's failing service
  still showed errors inside a fixed 5-minute window.
- **Decision:** `IncidentRequest.window_start` (default now − 300 s) is injected server-side into the
  metrics, logs and traces calls. The model's tool schema doesn't expose it.
- **Reasoning:** The model can't widen its view, and the window is recorded in every `tool_call`
  audit event, so investigations are reproducible.
- **Alternatives considered:** Waiting 5+ minutes between cases (about 2.5 h per run); restarting
  Prometheus/Jaeger per case (slow); letting the model choose the window (not reproducible).
- **Trade-offs:** MCP tools keep the fixed 5-minute default.
- **Consequences:** Real alert sources can pass their own start time.
- **Status:** Accepted

## D-004: Migrate the MCP server to mcp 2.x rather than pin `<2` (2026-10-07)
- **Problem:** The MCP server broke under the mcp 2.x API rename.
- **Decision:** Use the 2.x server class and require `mcp>=2,<3`.
- **Reasoning:** The decorator API was unchanged, so the migration was two lines. Pinning would have
  kept an old major version.
- **Alternatives considered:** Pin `mcp<2`.
- **Trade-offs:** None significant.
- **Consequences:** Future 3.x upgrades are a deliberate bump.
- **Status:** Accepted

## D-005: Role-based bearer tokens that fail closed; atomic approval (2026-10-08)
- **Problem:** The approval route trusted an approver name from the request body, two concurrent
  approvals could both execute, and write routes were open (a cost-abuse risk, and an attacker could
  plant change events).
- **Decision:** Every route except `/health` and `/evaluation/latest` requires a bearer token. Client
  tokens (`API_TOKENS`) start work; approver tokens (`APPROVER_TOKENS`) approve; either can read.
  Tokens are compared in constant time; a role with no tokens returns 503; the audited identity comes
  from the token. A decision is one conditional `UPDATE … RETURNING`, so it executes at most once
  (409 for the loser).
- **Reasoning:** Attribution and role separation without running an identity provider.
- **Alternatives considered:** One shared API key (no attribution); OAuth/OIDC (heavier than this
  project needs); open routes locally (fails open on deploy).
- **Trade-offs:** A breaking change: `.env` and the eval runner need tokens. The roles don't overlap.
- **Consequences:** Static tokens; rotation is manual.
- **Status:** Accepted

## D-006: Score structured answers, not prose (2026-10-07)
- **Problem:** Substring scoring counted "payment is failing; catalog looks healthy" as a catalog
  diagnosis and failed "processing delay" for a latency fault.
- **Decision:** The agent and the baseline both return `root_cause_service` and `failure_category`
  (`availability` / `latency` / `data_contract`). `eval/scoring.py` requires exact matches; a mixed
  fault accepts either symptom.
- **Reasoning:** Lenient graders inflate headline numbers.
- **Alternatives considered:** Keyword lists per category (kept at first; dropped after false
  negatives).
- **Trade-offs:** Correct but badly formatted answers fail (addressed in D-010).
- **Consequences:** The scorer is shared by `runner.py` and `baseline.py`.
- **Status:** Accepted

## D-007: Make the eval fair: no fault leaks, change events with decoys (2026-10-07)
- **Problem:** Services logged the literal injected fault config, and traces contained the runner's
  `/__faults` calls. Separately, no tool could see a change to undo, so remediation was never
  justified and the resolution metric couldn't be won.
- **Decision:** Services log realistic failure messages; `/__faults`, `/metrics` and `/health` are
  excluded from telemetry. A `POST /changes` endpoint and `change_events` table were added. The runner
  posts the real change at injection plus a seeded decoy change on a healthy service near the same
  moment.
- **Reasoning:** The correct answer should be reachable from evidence, but not readable straight off
  the change log.
- **Alternatives considered:** Accept `github_issue` as a resolution (makes the metric meaningless);
  drop the metric.
- **Trade-offs:** More setup per case.
- **Consequences:** The same endpoint can take real CI/CD deployment events.
- **Status:** Accepted

## D-008: Require evidence from the whole failing path before concluding (2026-10-07)
- **Problem:** The agent stopped after one round of tool calls on the alerting service and blamed the
  wrong service.
- **Decision:** The planner prompt gets the service dependency map. A deterministic check in
  `investigate_with_tools` sends **one** nudge if metrics, logs or changes are missing for any service
  on the failing path. Log search falls back to ERROR entries when a filter matches nothing.
- **Reasoning:** The prompt alone worked in single-case checks, but 7 of 30 investigations in a full
  run still tried to stop early. A code-level check makes coverage reliable.
- **Alternatives considered:** A prompt-only fix (not reliable at scale).
- **Trade-offs:** More tool calls and tokens per incident.
- **Consequences:** `SERVICE_DEPENDENCIES` must be kept in step with the real topology. The one hard
  multi-hop case (EVAL-021) is still missed, as a reasoning error rather than a coverage gap; more
  tuning for that single case would overfit.
- **Status:** Accepted

## D-009: Report results as the mean and range of three runs (2026-10-08)
- **Problem:** Resolution success varied from 33.3% to 56.7% across runs on identical code, so a
  single run could overstate it by over 14 points.
- **Decision:** Published metrics are the mean with the min–max range over three full runs, and they
  name the commit they measure. Features that were never run (vLLM, AWS deploy) are labelled as such.
- **Reasoning:** Honest variance beats a flattering single number.
- **Alternatives considered:** A single run.
- **Trade-offs:** Each published number costs three full eval runs.
- **Consequences:** New headline claims need a new 3-run eval.
- **Status:** Accepted

## D-010: Validate enum answers in the agent, not the scorer (2026-10-08)
- **Problem:** The model sometimes copied the field description into `failure_category`
  (`"availability: the origin returns errors …"`), failing correct diagnoses.
- **Decision:** The prompt asks for one bare value from a quoted list. `_enum_answer` keeps a valid
  leading word or returns `unknown`, and each repair is audited as `output_repaired`.
  `SERVICES`/`FAILURE_CATEGORIES` are defined once in `schemas.py`.
- **Reasoning:** Invalid agent output is the agent's bug; normalizing in the scorer would hide it.
- **Alternatives considered:** Normalize in the scorer; re-ask the model.
- **Trade-offs:** Only the two enum fields are validated, not the full result schema.
- **Consequences:** Repairs are visible in the audit trail.
- **Status:** Accepted
