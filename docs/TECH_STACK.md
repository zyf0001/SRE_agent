# Technology stack

Version ranges come from `pyproject.toml`, `dashboard/package.json`, the compose files and Terraform.
The "resolved" column shows what a fresh `pip install -e '.[dev]'` on Python 3.11 resolved on
2026-12-05, and `dashboard/package-lock.json` for Next.js.

## Runtime

| Technology | Declared | Resolved | Role | Why chosen |
|---|---|---|---|---|
| Python | `>=3.11` (images: 3.12-slim, CI: 3.12) | 3.11 locally | Agent, services, eval | TODO(verify): original rationale not recorded |
| FastAPI + Uvicorn | `>=0.115,<1` / `>=0.30,<1` | 0.165.2 / 0.55.0 | Agent API and the three services | Async handlers; Pydantic request models; OpenAPI at `/docs` |
| Pydantic / pydantic-settings | `>=2.8,<3` / `>=2.4,<3` | 2.14.4 | Request schemas; env-based config (`agent/app/config.py`) | — |
| LangGraph | `>=1,<2` | 1.2.25 | `gather → reason → report` graph | Per-node durable state via a Postgres checkpointer |
| langgraph-checkpoint-postgres | `>=3.1,<4` | 3.2.1 | Checkpoints in the same PostgreSQL | Reuses the existing database |
| OpenAI SDK | `>=1.50,<3` | 2.54.0 | Chat completions, tool calling, embeddings; also talks to vLLM | vLLM exposes an OpenAI-compatible API, so one client covers both providers |
| PostgreSQL 16 + pgvector | `pgvector/pgvector:pg16`; `pgvector>=0.3,<1` | 0.5.1 | Incidents, audit, RAG vectors + FTS, change events | Vector and full-text search in one store (D-002) |
| psycopg 3 | `>=3.2,<4` | 3.3.9 | DB driver (sync, autocommit) | — |
| httpx | `>=0.27,<1` | 0.29.0 | Service-to-service calls; Prometheus, Jaeger and GitHub clients | Async client |
| tenacity | `>=9,<10` | 9.2.1 | Tool retries with exponential backoff | — |
| prometheus-client | `>=0.20,<1` | 0.26.0 | Service request/latency metrics | — |
| OpenTelemetry SDK + OTLP/HTTP exporter + FastAPI/httpx instrumentation | `>=1.27,<2` | 1.46.1 | Distributed traces to Jaeger | — |
| MCP SDK | `>=2,<3` | 2.3.0 | `agent/mcp_server.py` | D-004 |
| kubernetes client | `>=30,<40` | 37.0.3 | In-cluster log retrieval | — |
| Next.js / React | `>=15 <17` / `>=19 <20` | Next 16.3.5 | Evaluation dashboard | — |

## Infrastructure

| Technology | Version | Role |
|---|---|---|
| Docker Compose | — | Local stack (`docker-compose.yml`); `docker-compose.vllm.yml` adds a GPU vLLM server |
| Prometheus | `prom/prometheus:v3.13.0` | Metrics scrape and query |
| Jaeger | `jaegertracing/jaeger:2.20.0` | OTLP receiver (4318) and trace UI (16686) |
| Grafana | `grafana/grafana:13.2.1` | Optional dashboards over Prometheus |
| vLLM model | `Salesforce/xLAM-2-3b-fc-r` (default) | Open-weight tool-calling model. **Provided, never run** |
| Terraform | `>=1.8.0`; AWS provider `>=5.0,<7.0`; `terraform-aws-modules/vpc` `>=5,<7`, `eks` `>=21,<22` | VPC, EKS, ECR, RDS PostgreSQL. **`terraform validate` passes; never applied** |
| Kubernetes | 1.36 default (`infra/terraform/variables.tf`) | Manifests in `infra/k8s/base.yaml` |
| GitHub Actions | — | `ci.yml` (tests, compile check, image builds); `deploy.yml` (manual, OIDC to ECR/EKS) |

## Dev tooling

| Tool | Purpose | Config |
|---|---|---|
| pytest + pytest-asyncio | Unit tests (`asyncio_mode = "auto"`) | `pyproject.toml` `[tool.pytest.ini_options]` |
| ruff | Lint, line length 100 | `pyproject.toml` `[tool.ruff]` |
| py_compile | CI syntax check of `agent`, `services`, `eval` | `.github/workflows/ci.yml` |
| Make | `make up` and friends | `Makefile` |
| npm (`npm ci`) | Dashboard dependencies from the lockfile | `dashboard/package-lock.json` |
