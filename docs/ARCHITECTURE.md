# Architecture

## Overview

Rootline is an incident-investigation agent and the small distributed system it investigates. An
alert arrives at a FastAPI API. A three-node LangGraph workflow gathers evidence through audited
tools (Prometheus, structured logs, Jaeger traces, change history, hybrid RAG), asks an LLM for a
structured root cause, and writes a report. Any proposed action waits for a separately authenticated
human approval. All state (incidents, audit events, documents, change events, graph checkpoints)
lives in PostgreSQL.

The README has the system diagram. This document covers how the parts fit together in code.

```mermaid
flowchart LR
  API[POST /incidents] --> G[gather]
  G --> R[reason]
  R --> P[report]
  P --> DB[(incidents.awaiting_approval)]
  DB --> AP[POST /incidents/id/approval]
  AP --> EX{action kind}
  EX -- github_issue --> GH[GitHub API]
  EX -- other --> SIM[simulated]
```

## Components

| Component | Location | Responsibility |
|---|---|---|
| Agent API | `agent/app/main.py` | Incident, change, audit, approval and evaluation routes; ingests runbooks and incidents into RAG on startup |
| Auth | `agent/app/auth.py` | Role-based bearer tokens (client / approver), constant-time comparison, fails closed |
| Workflow | `agent/app/graph/workflow.py` | LangGraph `gather → reason → report` with PostgreSQL checkpoints; structured root-cause reasoning; offline fallback reasoner |
| Tool loop | `agent/app/graph/tool_agent.py` | LLM tool-calling loop (max 8 rounds), failing-path coverage check, server-side evidence window |
| Tools | `agent/app/tools/` | `metrics.py` (PromQL), `logs.py` (JSONL files or Kubernetes Logs API), `traces.py` (Jaeger), `changes.py` (fixtures + change events + GitHub commits/issues), `base.py` (retry + audit wrapper) |
| Hybrid RAG | `agent/app/rag/hybrid.py` | pgvector cosine + PostgreSQL FTS, merged with reciprocal-rank fusion (k=60) |
| Persistence | `agent/app/db.py` | Schema, incident lifecycle, atomic decision claim, audit log, change events |
| Schemas | `agent/app/models/schemas.py` | Request models; the single definition of `SERVICES` and `FAILURE_CATEGORIES` |
| LLM client | `agent/app/llm.py` | OpenAI or vLLM (OpenAI-compatible); omits `temperature` for reasoning models |
| MCP server | `agent/mcp_server.py` | The same tool functions exposed over MCP (`metrics`, `logs`, `traces`, `changes`, `runbooks`) |
| Services | `services/{catalog,payment,checkout}/` | The system under investigation; checkout calls catalog then payment with a 2 s timeout |
| Fault injection | `services/common/faults.py` | Per-service error rate, forced status, latency, response corruption via `/__faults` |
| Observability | `services/common/observability.py` | Prometheus counters/histograms, JSON logs, OTel traces; `/__faults`, `/metrics`, `/health` are not observed |
| Eval | `eval/runner.py`, `eval/baseline.py`, `eval/scoring.py` | 30 hidden-fault cases, alert-only baseline, shared structured scoring |
| Dashboard | `dashboard/` | Next.js page that reads `GET /evaluation/latest` |
| Infra | `infra/`, `.github/workflows/` | Prometheus/Grafana config, k8s manifests, Terraform (VPC, EKS, ECR, RDS), CI and a manual deploy workflow |

## Execution flow: `POST /incidents`

1. `authenticated_client` resolves the caller from the bearer token (`agent/app/auth.py:26`).
2. `investigate` (`agent/app/main.py:44`) creates the incident row and fixes the evidence window:
   `window_start` from the request, or now − 300 s.
3. `run_workflow` (`agent/app/graph/workflow.py:241`) opens an `AsyncPostgresSaver` and runs the graph
   with `thread_id = incident_id`.
4. **gather** → `investigate_with_tools` (`agent/app/graph/tool_agent.py:70`):
   - The planner sees the service dependency map (`SERVICE_DEPENDENCIES`, line 27) and chooses tool
     calls.
   - `_dispatch` (line 41) injects `since=window_start` itself. The model's tool schema has no window
     argument.
   - Each call goes through `audited_tool` (`agent/app/tools/base.py:18`): 3 attempts with
     exponential backoff, and every call, retry and result is written to `audit_events`. A tool that
     still fails returns `{"error": ...}` as evidence. Nothing is thrown away silently.
   - If the model stops before it has `get_metrics`, `search_logs` and `get_changes` for every
     service on the failing path, it gets **one** `coverage_nudge` listing what is missing.
   - With no LLM configured, a fixed sweep of the same tools runs instead.
5. **reason** (`workflow.py:129`) sends the evidence digest (truncated to 70k chars) and asks for
   strict JSON. `root_cause_service` and `failure_category` are cut to an allowed value or `unknown`
   by `_enum_answer` (line 119), and every repair is audited as `output_repaired`. Without an LLM,
   `_fallback_reason` (line 64) ranks services by error rate and p95 latency.
6. **report** (`workflow.py:175`) builds a timeline from deployments, logs and traces, then a Markdown
   report marked "NOT EXECUTED — human approval required".
7. `save_result` sets status `awaiting_approval` and stores the proposed action. The API returns the
   result.

Approval (`main.py:103`): `claim_decision` (`agent/app/db.py:101`) is a single conditional `UPDATE … WHERE
status IN ('awaiting_approval','action_failed') RETURNING *`. Only one concurrent decision wins; the
others get 409. Only `github_issue` actually executes (and only with GitHub credentials). Every other
kind is recorded as a simulation.

Incident status values: `investigating → awaiting_approval → rejected | executing →
action_executed | approved_simulation | action_failed`. From `action_failed` the incident can be
approved again.

## Data model

PostgreSQL schema is in `agent/app/db.py` (`SCHEMA`), applied idempotently on startup.

| Table | Purpose |
|---|---|
| `incidents` | One row per investigation: request fields, status, `result` (JSONB), `proposed_action`, `approved_by` |
| `audit_events` | Append-only log keyed by `incident_id`: `event_type` (`tool_call`, `tool_retry`, `tool_result`, `model_call`, `decision`, `approval`, `action`, `incident`), actor, input/output JSONB, ok/error |
| `documents` | RAG corpus: `vector(256)` embedding (HNSW index) and generated `tsvector` (GIN index); upserted by source path |
| `change_events` | Deployments/config changes posted to `POST /changes`; merged with `fixtures/deployments.json` by `get_changes` |
| LangGraph checkpoint tables | Created by `AsyncPostgresSaver.setup()`; per-node state keyed by thread id |

## External integrations

| Service | Purpose | Config (env var names only) |
|---|---|---|
| OpenAI | Planner/reasoner LLM; `text-embedding-3-small` embeddings (256 d) | `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `EMBEDDING_MODEL` |
| vLLM (optional, not yet run) | OpenAI-compatible open-weight model | `VLLM_BASE_URL`, `VLLM_API_KEY`, `VLLM_MODEL` |
| PostgreSQL + pgvector | All persistent state | `DATABASE_URL` |
| Prometheus | Request rate, 5xx ratio, p95 latency | `PROMETHEUS_URL` |
| Jaeger | Trace search | `JAEGER_URL` |
| Service logs | JSONL files locally; Kubernetes Logs API in cluster | `LOG_DIR`, `POD_NAMESPACE` |
| GitHub (optional) | Recent commits; issue creation on approval | `GITHUB_TOKEN`, `GITHUB_REPOSITORY` |
| Auth | Client and approver identities | `API_TOKENS`, `APPROVER_TOKENS` |
| Cost accounting | Eval cost per incident | `MODEL_INPUT_COST_PER_1M`, `MODEL_OUTPUT_COST_PER_1M` |

## Invariants and constraints

These are easy to break and each one has a reason (see [DECISIONS.md](DECISIONS.md)):

- **The evidence window is set by the server.** Don't add `since`/window parameters to
  `TOOL_SCHEMAS`. Otherwise the model can widen its view into a previous incident's telemetry (D-003).
- **The investigation graph has no mutation tools.** Approval is a separate route that checks
  persisted state; the model can't set approval (D-001).
- **One decision per incident.** Keep the decision a single conditional `UPDATE`; a read followed by
  a write reintroduces the double-execution race (D-005).
- **Auth fails closed.** A role with no configured tokens returns 503. The audited identity comes
  from the token, never the body (D-005).
- **Structured answers.** `root_cause_service` and `failure_category` must be values from
  `schemas.py`. Validate in `reason()`; don't loosen the scorer to hide invalid output (D-006, D-010).
- **Telemetry must not leak the injected fault.** Services log what a real outage would, and
  `UNOBSERVED_PATHS` keeps fault-control, scrape and health traffic out of metrics, logs and traces
  (D-007).
- **Log search fails loud.** When a `contains` filter matches nothing, `_select_entries`
  (`agent/app/tools/logs.py:31`) returns recent ERROR entries with a note. It doesn't return an empty
  list.
- **The embedding dimension (256) is fixed** in both `documents.embedding` and `hybrid.DIM`.
  Changing the model or dimension needs a schema migration and re-ingestion.

## Known limitations

- Database and embedding calls are synchronous (`psycopg.connect`, `OpenAI` embeddings) and run inside
  async handlers, so they block the event loop.
- LLM output is validated only for the two enum fields, not against the full `InvestigationResult`
  schema.
- In Kubernetes, Prometheus has no pod service discovery configured yet.
- `@app.on_event("startup")` is deprecated in FastAPI and shows up as a test warning.
