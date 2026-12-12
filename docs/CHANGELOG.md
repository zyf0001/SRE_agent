# Changelog

All notable changes to this project. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
No releases have been tagged; `pyproject.toml` is at 0.1.0. Entries below were rebuilt from the
merged pull requests.

## [Unreleased]

### Added
- Project docs in `docs/`: architecture, tech stack, roadmap, decisions, changelog.

## [0.1.0] - 2026-10-08 (untagged)

### Added
- Initial system: three fault-injectable FastAPI services with Prometheus metrics, JSON logs and
  OpenTelemetry traces; a LangGraph investigation agent with audited tools, hybrid RAG, PostgreSQL
  checkpoints and an approval route; an MCP server; a 30-case eval with a no-tools baseline; a Next.js
  dashboard; CI; Kubernetes manifests; and Terraform for AWS.
- `window_start` on incidents, so tools ignore telemetry older than the incident (#1).
- Structured `root_cause_service` and shared scoring in `eval/scoring.py` (#1).
- `POST /changes` and a `change_events` table; the eval records a real change and a decoy for each
  case (#2).
- Structured `failure_category` (`availability`, `latency`, `data_contract`) in the agent and
  baseline (#2).
- A failing-path coverage check in the tool loop, and the service dependency map in the planner
  prompt (#3).
- Measured results and a dashboard screenshot in the README (#4).
- Bearer-token authentication with separate client and approver roles; fails closed when
  unconfigured (#5, #6).
- Results reported as the mean and range over three runs (#7).
- Validation of the reasoning step's `root_cause_service` and `failure_category`, with repairs
  audited as `output_repaired` (#8).

### Changed
- MCP server migrated to mcp 2.x (#1).
- The baseline omits `temperature` for reasoning models, matching the agent (#1).
- Dashboard image installs with `npm ci` (#1).
- Eval runner timeout raised to 300 s; failed cases no longer record invented latencies (#2).
- The approver identity comes from the token, not the request body (#5).
- README no longer presents the vLLM and AWS paths as run (#7).

### Fixed
- Invalid Terraform HCL, the EKS module v21 rename and the Next.js tsconfig (initial fixes).
- Back-to-back eval cases leaking telemetry into each other (#1).
- Substring scoring that accepted wrong diagnoses (#1).
- `.env` copied into Docker images; a `.dockerignore` was added (#1).
- Injected fault details appearing in service logs and traces; fault-control, scrape and health
  traffic excluded from telemetry (#2).
- Log searches whose filter matched nothing now return recent ERROR entries instead of an empty
  result (#3).
- Concurrent approvals could execute an action twice; a decision is now an atomic claim (#5).
