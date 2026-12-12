# Roadmap

Status definitions:
- **Planned**: agreed, not started.
- **In progress**: work started.
- **Implemented**: code exists, not yet verified.
- **Tested**: tests ran and passed (evidence linked).
- **Completed**: tested, documented, and accepted.
- **Blocked**: cannot proceed (reason given).

Test evidence for every **Tested** row: `pytest -q` → 47 passed (Python 3.11, 2026-12-05), and CI
green on `main` at `c33c6c6`. Live-eval evidence is the 3-run eval on 2026-10-08 (README "Results"),
which measured `9f89cfe`.

## Features

| Feature | Status | Evidence / notes | Updated |
|---|---|---|---|
| Fault-injectable services (catalog, payment, checkout) | Tested | `tests/test_faults.py`; used by every live eval run | 2026-12-05 |
| Service telemetry with no fault leaks | Tested | Live check: 0 leaking lines out of 144 after `810c946` | 2026-10-08 |
| Audited tool layer with retries | Implemented | Audit events seen in live runs; the retry/exhaustion path in `tools/base.py` has no unit test | 2026-12-05 |
| Server-side evidence window | Tested | `tests/test_evidence_window.py` (log filtering); no test asserts the window is absent from `TOOL_SCHEMAS` | 2026-12-05 |
| LLM tool loop with failing-path coverage check | Tested | `tests/test_tool_agent.py` (scripted fake LLM); 7/30 live investigations used the nudge | 2026-12-05 |
| Structured reasoning with enum validation | Tested | `tests/test_reasoning_output.py`; live rerun of EVAL-010/022/027 | 2026-12-05 |
| Offline fallback reasoner | Tested | `tests/test_fallback_reason.py` | 2026-12-05 |
| Hybrid RAG (pgvector + FTS + RRF) | Implemented | Exercised in live runs; no dedicated unit test | 2026-12-05 |
| PostgreSQL checkpoints (LangGraph) | Implemented | Used in every live run; resuming an interrupted graph is not tested | 2026-12-05 |
| Bearer-token auth (client / approver, fail closed) | Tested | `tests/test_auth.py` | 2026-12-05 |
| Approval route with at-most-once execution | Tested | `tests/test_approval.py` | 2026-12-05 |
| GitHub issue creation on approval | Implemented | Simulated without credentials; never run against a real repo in recorded history | 2026-12-05 |
| `POST /changes` ingestion + decoy changes in eval | Tested | Used by every case in the 3-run eval | 2026-10-08 |
| MCP server | Tested | `tests/test_mcp_server.py` | 2026-12-05 |
| 30-case eval harness + structured scoring | Tested | `tests/test_eval_cases.py`, `tests/test_scoring.py`; 3 full live runs | 2026-10-08 |
| Alert-only baseline | Tested | 3 live runs (30.0% Top-1) | 2026-10-08 |
| Evaluation dashboard | Implemented | Screenshot in README; CI builds the image; no UI tests | 2026-12-05 |
| CI (tests, compile, image builds) | Tested | Green on `main` | 2026-11-14 |
| vLLM / open-weight model path | Implemented | Compose layer exists; **never run or evaluated** | 2026-12-05 |
| AWS (Terraform: VPC, EKS, ECR, RDS) | Implemented | `terraform validate` passes; **never applied** | 2026-12-05 |
| Kubernetes manifests + deploy workflow | Implemented | **Never deployed** | 2026-12-05 |

## Known gaps

These are not yet scheduled as work.

| Gap | Notes |
|---|---|
| EVAL-021 (catalog data-contract case) missed in all 3 runs | A reasoning error: the agent blames checkout despite having the decisive evidence. Deliberately not tuned for a single case (D-008) |
| Resolution success is unstable (33.3–56.7%) | The agent is inconsistent about choosing a remediation over a ticket. An idea, not tested: explicit criteria in the reasoning prompt |
| README results measure `9f89cfe` | PR #8 has since changed the reasoning prompt; a new 3-run eval is needed before claiming different numbers (D-009) |
| Blocking sync DB/embedding calls in async handlers | See ARCHITECTURE.md "Known limitations" |
| LLM output not validated against the full result schema | Only the enum fields are validated (D-010) |
| Prometheus pod service discovery in Kubernetes | Needed before the k8s path can collect metrics |
| FastAPI `on_event` deprecation | Move to a lifespan handler |
| End-to-end resolution benchmark | Verify service recovery after an approved remediation; needs a policy-scoped executor (D-001) |
