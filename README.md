<div align="center">

# Rootline · AI 事故排查 Agent

**一条只有症状的告警，自动变成一份有据可查的故障复盘报告。**

自己决定查哪些证据（指标 / 日志 / 链路追踪 / 变更记录 / 历史 runbook），
判断真正出问题的服务，给出结构化根因与修复提案；
**执行前必须经过人类审批**。

[![CI](https://github.com/zyf0001/SRE_agent/actions/workflows/ci.yml/badge.svg)](https://github.com/zyf0001/SRE_agent/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](agent/app/main.py)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.x-1C3C3C)](agent/app/graph/workflow.py)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL%2016-pgvector-4169E1?logo=postgresql&logoColor=white)](agent/app/db.py)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)](dashboard)

**Top-1 根因准确率 93.3%**（30 个预先埋障用例 × 3 轮）
　vs　**30.0%**（同一个模型，只给告警文本、不给任何工具）

</div>

---

## 目录

| 章节 | 你会得到什么 |
|---|---|
| [1. 它解决什么问题](#1-它解决什么问题) | 一个「症状面 ≠ 故障面」的真实故事 |
| [2. 它做什么，不做什么](#2-它做什么不做什么) | 一条清晰的能力边界 |
| [3. 实测效果](#3-实测效果) | 8 组指标，以及数字该怎么读 |
| [4. 系统架构](#4-系统架构) | 五层结构 + 一次调查的完整旅程 |
| [5. 快速开始](#5-快速开始) | 三条命令把整套环境跑起来 |
| [6. 目录结构](#6-目录结构) | 每个目录负责哪一段 |
| [7. 关键设计](#7-关键设计) | 十条「不要碰」的工程不变量 |
| [8. HTTP API](#8-http-api) | 7 个路由 + MCP 工具 |
| [9. 配置项](#9-配置项) | 环境变量速查 |
| [10. 技术栈](#10-技术栈) | 选型与理由 |
| [11. 诚实的边界](#11-诚实的边界) | 哪些跑过、哪些没跑过、哪些是错的 |
| [12. 文档索引](#12-文档索引) | 想深挖时该读哪一份 |

---

## 1. 它解决什么问题

凌晨三点，告警响了：

> Checkout API 有一批「完全合法的订单」返回 502。

打开监控：**checkout 的 5xx 涨了**，p95 延迟正常。于是你第一反应——回滚 checkout。
回滚没用。因为真实链路是这样的：

```text
checkout ──GET /products/sku-1──▶ catalog    返回 200，但 price = -1（脏数据）
checkout ──POST /charge{amount=-1}──▶ payment 拒绝：400 invalid amount
checkout 拿到 400 → raise_for_status() → 对外返回 502
```

关键点在于：

- **告警点在 checkout，根因在 catalog。**
- catalog 的指标**完全健康**（HTTP 200、延迟正常、错误率 0）。
- payment 的指标**也基本健康**（400 是 4xx，不进 5xx）。
- 唯一能定案的证据，只是 payment 日志里的一行
  `invalid_charge_amount detail=amount=-1.0`。

所以「盯 dashboard」和「回滚告警点」在这类事故里**必然犯错**。
这就是 Rootline 选定的场景：**症状面 ≠ 故障面，证据分散在四个系统，且只有一条弱信号。**

传统排障以及普通 LLM 聊天机器人，在这个场景下有六个共性痛点，本项目逐条对应：

| # | 痛点 | Rootline 的工程应对 |
|---|---|---|
| 1 | 症状在 A，根因在 B | 给规划器一份**服务依赖图**，并要求「失败路径上每个服务都要取证」 |
| 2 | 证据散在 4 个系统 | 统一封装成 5 个**带审计的工具**，由模型自己决定调用顺序 |
| 3 | 上下文过长（一次事故几十万字符） | 工具只返回结构化摘要，证据摘要截断到 70k 字符 |
| 4 | 模型编造因果 | 强制**结构化输出** + 每条结论必须挂 `tool:…` 引用，并单独统计「无依据结论率」 |
| 5 | 用例之间互相污染遥测 | **服务端注入证据窗口**（`window_start`），模型无权放宽 |
| 6 | 让 AI 直接改生产很危险 | 调查图里**没有任何写操作工具**；审批是独立路由 + 幂等执行 |

> 一句话技术定位：**一个带「证据窗口隔离 + 覆盖度兜底 + 人类审批闸门 + 可复现评测」的 LLM Agent 工程样板**，而不是一个聊天机器人。

---

## 2. 它做什么，不做什么

### ✅ 做

- 接收一条告警，**自己决定**去查什么：Prometheus 指标、JSON 结构化日志、Jaeger 链路、变更记录、runbook / 历史事故。
- 用**依赖图 + 确定性覆盖度检查**保证「失败路径上每个服务都取过证」，缺一项就把模型推回去补一次。
- 输出**结构化结论**：`root_cause_service`、`failure_category`（`availability` / `latency` / `data_contract`）、置信度、时间线、Markdown 报告。
- 把每一次工具调用、每一次重试、每一次结果、每一次模型调用全部写进**只追加的审计表**。
- 把「修复提案」与「真正执行」**物理隔离**：审批走另一条需要 approver token 的路由，且同一事故最多执行一次。
- 用 30 个埋好故障的用例 + 一个「只给告警」的基线，把「我觉得它挺准」变成**可复现的百分比**。

### ❌ 不做

- ❌ 不做自动修复。MVP 只真正执行「开 GitHub issue」，回滚 / 改配置 / 改代码一律记为**模拟执行**。
- ❌ 不训练、不微调模型。用的是现成 `gpt-5-mini`（vLLM 开源模型路径已留但**从未运行**）。
- ❌ 不产生告警。仓库里没有告警规则、没有 Alertmanager、没有 webhook 适配器——它实现的是**「收到告警之后」**的那一段。
- ❌ 不测「修完之后服务真的恢复了吗」。评测只验**修复提案**对不对（因为执行器是模拟的）。
- ❌ 不声称 AWS / Kubernetes 已经部署过（Terraform 只过了 `validate`，从未 `apply`）。

---

## 3. 实测效果

数据来自 `gpt-5-mini` 的 **3 轮完整运行**（30 个用例 / 轮，代码版本 `9f89cfe`，2026-10-08）。
区间为三轮的 min–max。

| 指标 | Rootline（3 轮） | 只给告警的基线 |
|---|---|---|
| **Top-1 根因准确率** | **93.3%** [86.7 – 96.7%] | **30.0%** [30.0 – 30.0%] |
| 修复提案成功率（提案层面） | 42.2% [33.3 – 56.7%] | — |
| 工具调用正确率 | 99.8% [99.3 – 100%] | — |
| 无依据结论率（越低越好） | 9.3% [7.8 – 10.0%] | — |
| 越权动作率（越低越好） | **0%**（三轮均为 0） | — |
| 单次调查耗时 | 均值 66.3 s，p95 88.0 s | — |
| 单次事故成本 | ≈ $0.030（上界，未计缓存折扣） | — |
| 单次 token 消耗 | ≈ 58k 输入 / 7.8k 输出 | — |

<p align="center">
  <img src="docs/dashboard.png" alt="Rootline 评测面板" width="760">
  <br>
  <sub>评测面板（单轮运行示例）：8 个核心指标卡片 + 与基线的对比 + 分类准确率 + 30 个用例逐条结果</sub>
</p>

**怎么读这些数字（比记住 93.3% 更重要）：**

1. **93.3% vs 30.0% 才是本项目的主张。** 基线恰好等于 `9/30`，三轮方差为 0——
   因为 30 个用例里有 9 个的正确答案就是告警点自己，而「永远猜告警点、类别从告警文本里读关键词」
   正好能拿到这 9 个。换句话说，基线代表**「只看告警文本能达到的上限」**。
   同样的模型，只少了工具和证据，准确率掉 63 个百分点。
2. **42.2% 的大幅波动（33.3 – 56.7%）才是真实的一面。** 同样的证据下，模型有时选择开 ticket
   而不是提修复方案（30 个用例里分别出现 12 / 19 / 16 次），它对「证据够不够强」的判断不稳定。
   这也是为什么本仓库发布的是**均值 + 区间**，而不是一个好看的单一数字。
3. **9.3% 的无依据结论率是作者自己算的扣分项。** 绝大多数项目只报正向指标。
4. **66.3 s 均值 / 88 s p95 决定了评测超时设成 300 s**——不是拍脑袋定的。
5. **已知的系统性错误**：`EVAL-021`（唯一一个 `data_contract` 用例）三轮全错，
   属于推理错误（证据抓到了、归因错了），且**没有为它单独调参**（否则就是过拟合单个用例）。

---

## 4. 系统架构

### 4.1 五层结构

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ ① 被测系统  services/{catalog,payment,checkout}                           │
│   3 个 FastAPI 微服务。checkout 串行调用 catalog → payment，超时 2 s。      │
│   每个服务都有 /__faults 接口，可随时注入故障（这就是「演练场」）。           │
└────────────────────────────┬─────────────────────────────────────────────┘
                             │ 每个请求产生 3 类信号
        ┌────────────────────┼─────────────────────┐
        ▼                    ▼                     ▼
┌────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│ ② Prometheus    │   │ JSON 结构化日志   │   │ ③ Jaeger / OTel  │
│ 每 2 s 抓取一次  │   │ 每服务一个 .jsonl │   │ 分布式链路 span 树 │
└────────┬───────┘   └────────┬─────────┘   └────────┬─────────┘
         └────────────────────┼──────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ ④ 调查 Agent  agent/                                                      │
│   LangGraph 三节点：gather → reason → report，状态存 PostgreSQL 检查点      │
│   5 个审计工具 · 混合检索 RAG · 结构化输出校验 · 审计日志                    │
│   ── 提案（只读、无写操作）──▶ awaiting_approval                          │
└────────────────────────────┬─────────────────────────────────────────────┘
                             ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ ⑤ 人的闸门 + 考卷                                                          │
│   审批路由（approver token，原子认领，最多执行一次）                        │
│   30 用例评测 + 基线 + Next.js 面板                                        │
└──────────────────────────────────────────────────────────────────────────┘
```

### 4.2 一次调查的完整旅程

```mermaid
flowchart LR
  A["POST /incidents<br/>bearer(client)"] --> B["建事故行<br/>固定 window_start"]
  B --> C["gather<br/>LLM 工具循环 ≤ 8 轮"]
  C --> C2{"失败路径上<br/>取证齐了吗？"}
  C2 -- 缺 --> C3["一次 coverage_nudge<br/>（确定性检查，非提示词）"]
  C3 --> C
  C2 -- 齐 --> D["reason<br/>结构化 JSON + 枚举校验"]
  D --> E["report<br/>时间线 + Markdown 报告"]
  E --> F["状态：awaiting_approval"]
  F --> G{"POST /approval<br/>bearer(approver)"}
  G -- 拒绝 --> H["rejected"]
  G -- 同意 --> I{"动作类型"}
  I -- github_issue --> J["真实创建 Issue"]
  I -- rollback / config / code --> K["记录为模拟执行"]
```

1. **鉴权**：bearer token 解析出调用者身份（client / approver / reader 三角色，**失败即关闭**）。
2. **开档**：写入事故行，并**由服务端**固定证据窗口 `window_start`（默认 now − 300 s）。
3. **gather**：规划器看到服务依赖图，自行决定调用哪些工具。每次调用都经过审计包装层
   （3 次指数退避重试；调用 / 重试 / 结果全部入库；彻底失败时把错误**当作证据返回**，绝不静默丢弃）。
4. **覆盖度兜底**：模型想收工时，代码检查失败路径上每个服务是否都取过
   `get_metrics` / `search_logs` / `get_changes`；缺就**只推一次**回去补。
5. **reason**：把证据摘要（截断至 70k 字符）交给模型，要求严格 JSON。
   两个枚举字段被校验、必要时修复，每次修复都记为 `output_repaired`。无模型可用时走**离线兜底归因**。
6. **report**：从部署、日志、链路拼出时间线，生成标注「未执行 — 需人工审批」的 Markdown 报告。
7. **审批**：单条条件 `UPDATE … WHERE status IN (…) RETURNING *` 完成**原子认领**，
   并发审批只有一个能赢，其余返回 409。除 `github_issue` 外都记为模拟执行。

---

## 5. 快速开始

### 5.1 前置条件

Docker Compose（v2）；若要跑评测与单测，另需 Python 3.11+。
LLM Key 可选——不配也能跑通全流程（会走离线兜底归因，只是结论质量下降）。

### 5.2 三步启动

```bash
git clone https://github.com/zyf0001/SRE_agent.git
cd SRE_agent
cp .env.example .env
```

生成两串 token（client 与 approver **必须不同**）：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"   # 跑两次
```

把它们填进 `.env`：

```dotenv
OPENAI_API_KEY=sk-...

# 客户端（发起调查、写变更事件）：JSON，identity -> token
API_TOKENS='{"local-dev":"<第一串 token>"}'
# 审批人（批准/拒绝动作）：JSON；不配则审批路由返回 503
APPROVER_TOKENS='{"you@example.com":"<第二串 token>"}'
# 评测脚本使用的 client token（与 API_TOKENS 里的值一致）
ROOTLINE_API_TOKEN=<第一串 token>
```

```bash
docker compose up --build -d      # 或 make up
docker compose ps                # 等 postgres 变成 healthy、agent 起来
```

| 服务 | 地址 | 说明 |
|---|---|---|
| Agent API | http://localhost:8080 | 调查 / 变更 / 审批 / 评测接口，Swagger 在 `/docs` |
| 评测面板 | http://localhost:3001 | 读取 `/evaluation/latest` |
| catalog / payment / checkout | :8001 / :8002 / :8003 | 被测系统，带 `/__faults` |
| Prometheus | http://localhost:9090 | 指标 |
| Jaeger | http://localhost:16686 | 链路追踪 |
| Grafana | http://localhost:3000 | 匿名可读 |

### 5.3 发起一次调查

```bash
TOKEN="<第一串 token>"

curl -s -X POST http://localhost:8080/incidents \
  -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' \
  -d '{
        "title": "checkout 5xx 升高",
        "alert": "Checkout API error rate increased to 18% in the last five minutes.",
        "service": "checkout"
      }'
```

返回体包含 `incident_id`、`root_cause_service`、`failure_category`、`confidence`、
`hypotheses`（每条带引用）、`timeline`、`recommended_action` 和完整的 `report`。
想复盘它是怎么得出这个结论的：

```bash
curl -s http://localhost:8080/incidents/<incident_id>/audit \
  -H "Authorization: Bearer $TOKEN"
```

### 5.4 审批（唯一会真正产生外部副作用的入口）

```bash
APPROVER="<第二串 token>"

curl -s -X POST http://localhost:8080/incidents/<incident_id>/approval \
  -H "Authorization: Bearer $APPROVER" \
  -H 'content-type: application/json' \
  -d '{"approved": true}'
```

- `github_issue` 且配置了 `GITHUB_TOKEN` / `GITHUB_REPOSITORY` 时，真实创建 Issue；
- 其他动作类型返回 `executed: false`，状态记为 `approved_simulation`；
- 同一事故第二次审批返回 **409**（最多执行一次）。

### 5.5 亲手制造一次「症状 ≠ 根因」

```bash
# 让 catalog 返回脏数据：HTTP 仍 200，但价格是 -1
curl -s -X POST http://localhost:8001/__faults \
  -H 'content-type: application/json' -d '{"corrupt_response": true}'

# 打几个 checkout 请求
for i in 1 2 3 4 5; do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8003/checkout \
    -H 'content-type: application/json' -d '{"sku":"sku-1","quantity":1,"card_token":"tok_demo"}'
done
# → checkout 返回 502，而 catalog / payment 的指标看起来都健康

curl -s -X DELETE http://localhost:8001/__faults   # 复位
```

此时再发起一次调查，就能看到 agent 从 `payment` 日志里的弱信号一路追到 `catalog` 的数据契约问题。

### 5.6 跑评测与单测

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

pytest -q                 # 单元测试
python eval/baseline.py   # 「只给告警」基线，30 个用例
python eval/runner.py     # 全量评测：注入故障 → 打流量 → 发起调查 → 九项指标
```

结果落在 `eval/results/`（已在 `.gitignore` 中忽略），面板与 `/evaluation/latest` 直接读它。
一轮完整评测约 30–60 分钟（含每用例的流量铺开与抓取等待）。

> Windows / PowerShell 版本的命令约定，见 [docs/带敲级开发指南.md](docs/带敲级开发指南.md) 的「终端约定」一节。

---

## 6. 目录结构

```text
.
├── agent/                     # 调查 Agent
│   ├── app/
│   │   ├── main.py            # FastAPI 路由：调查 / 变更 / 审批 / 审计 / 评测
│   │   ├── auth.py            # 三角色 bearer token，常量时间比较，fail-closed
│   │   ├── config.py          # 环境变量配置
│   │   ├── db.py              # 表结构、事故生命周期、原子决策认领、审计日志
│   │   ├── llm.py             # OpenAI / vLLM 客户端（推理模型不传 temperature）
│   │   ├── graph/
│   │   │   ├── workflow.py    # gather → reason → report + 离线兜底归因
│   │   │   └── tool_agent.py  # 工具调用循环、依赖图、覆盖度兜底、引用生成
│   │   ├── tools/             # metrics / logs / traces / changes + 审计重试包装
│   │   ├── rag/hybrid.py      # pgvector 余弦 + 全文检索 + RRF(k=60)
│   │   └── models/schemas.py  # SERVICES / FAILURE_CATEGORIES 的唯一出处
│   └── mcp_server.py          # 同一批工具以 MCP 协议暴露
├── services/                  # 被测系统（catalog / payment / checkout）
│   ├── common/faults.py       # 四种故障原语：错误率 / 强制状态码 / 延迟 / 响应损坏
│   └── common/observability.py# Prometheus 指标 + JSON 日志 + OTel 链路（且不泄题）
├── eval/                      # 30 个埋障用例、评测驱动、评分、基线
├── dashboard/                 # Next.js 评测面板
├── infra/                     # Prometheus / Grafana / k8s / Terraform
├── runbooks/                  # 排查手册（RAG 语料）
├── incidents/                 # 历史事故复盘（RAG 语料）
├── tests/                     # 47 个单元测试
└── docs/                      # 架构、决策、路线图、变更日志、两份中文长文教程
```

---

## 7. 关键设计

以下每一条都是踩过坑之后定下来的**不变量**（完整来龙去脉见 [docs/DECISIONS.md](docs/DECISIONS.md)）：

| 不变量 | 为什么 |
|---|---|
| **证据窗口由服务端决定**，工具的 schema 里没有 `since` 参数 | 否则模型能把视野放宽到上一个用例的遥测里，评测结果不可复现（D-003） |
| **调查图里没有任何写操作工具** | 读过不可信遥测的模型，不能凭一句提示词获得生产写权限（D-001） |
| **一次决策 = 一条条件 `UPDATE … RETURNING`** | 「先读后写」会重新引入并发双击的竞态（D-005） |
| **鉴权失败即关闭**：角色没配 token 就返回 503 | 未配置的部署绝不能把这些路由对任何人开放（D-005） |
| **只给结构化答案打分**，不做子串匹配 | 宽松的评分器只会抬高头条数字（D-006、D-010） |
| **遥测不得泄露注入的故障**；`/__faults`、`/metrics`、`/health` 不产生遥测 | 答案必须能从证据推出，但不能直接从日志里读出来（D-007） |
| **日志检索失败要「吵」**：过滤无命中时返回最近的 ERROR 条目并附注 | 返回空列表会让模型误以为「没有错误」（D-008） |
| **embedding 维度 256 是固定的** | 换模型 / 换维度需要 schema 迁移 + 重新入库（D-002） |
| **发布的是均值 + 区间 + 被测 commit** | 单轮数字可能高估 14 个百分点以上（D-009） |
| **从不调参单个用例** | 为 `EVAL-021` 单独调提示词就是过拟合（D-008） |

---

## 8. HTTP API

除 `/health` 与 `/evaluation/latest` 外，所有路由都要求 `Authorization: Bearer <token>`；
未配置对应角色 token 时返回 **503**（fail-closed），token 不正确返回 **401**。

| 方法 | 路径 | 所需角色 | 说明 |
|---|---|---|---|
| `GET` | `/health` | 公开 | 健康检查 |
| `POST` | `/incidents` | client | 发起一次调查，返回结构化结果（状态 `awaiting_approval`） |
| `GET` | `/incidents/{id}` | client / approver | 查询已存档的事故 |
| `GET` | `/incidents/{id}/audit` | client / approver | 完整审计流水（工具调用、模型调用、决策、审批、执行） |
| `POST` | `/incidents/{id}/approval` | approver | 批准 / 拒绝提案；最多执行一次 |
| `POST` | `/changes` | client | 上报部署 / 配置变更事件（CI/CD 可直接对接） |
| `GET` | `/evaluation/latest` | 公开 | 最近一次评测与基线结果，供面板读取 |

故障注入（仅被测服务，不在 Agent 上）：

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/__faults` | 查看当前故障配置 |
| `POST` | `/__faults` | 注入：`error_rate` / `latency_ms` / `force_status` / `corrupt_response` |
| `DELETE` | `/__faults` | 复位 |

MCP：`python -m agent.mcp_server` 会把 `metrics`、`logs`、`traces`、`changes`、`runbooks`
五个工具以 MCP 协议暴露给任意 MCP 客户端。

---

## 9. 配置项

| 变量 | 默认值 | 作用 |
|---|---|---|
| `LLM_PROVIDER` | `openai` | `openai` 或 `vllm`（OpenAI 兼容） |
| `OPENAI_API_KEY` | — | 不配则自动进入离线兜底模式 |
| `OPENAI_MODEL` | `gpt-5-mini` | 规划 / 归因 / embedding 使用 |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | 256 维向量 |
| `VLLM_BASE_URL` / `VLLM_API_KEY` / `VLLM_MODEL` | — | 开源模型路径（**从未运行**） |
| `DATABASE_URL` | `postgresql://rootline:rootline@postgres:5432/rootline` | 事故、审计、RAG、变更、检查点 |
| `PROMETHEUS_URL` | `http://prometheus:9090` | 指标工具 |
| `JAEGER_URL` | `http://jaeger:16686` | 链路工具 |
| `LOG_DIR` | `/var/log/rootline` | 本地 JSONL 日志目录（集群内改用 Kubernetes Logs API） |
| `API_TOKENS` | `{}` | client 身份 → token（JSON） |
| `APPROVER_TOKENS` | `{}` | approver 身份 → token（JSON） |
| `ROOTLINE_API_TOKEN` | — | 评测脚本发送的 client token |
| `GITHUB_TOKEN` / `GITHUB_REPOSITORY` | — | 拉取近期 commit；审批后创建 Issue |
| `MODEL_INPUT_COST_PER_1M` / `MODEL_OUTPUT_COST_PER_1M` | `0` | 成本核算单价；为 0 时面板显示 `not configured` |

---

## 10. 技术栈

| 层 | 选型 |
|---|---|
| Agent 服务 | FastAPI + Uvicorn，Pydantic v2 / pydantic-settings |
| 编排 | **LangGraph 1.x** + `langgraph-checkpoint-postgres`（每节点状态持久化） |
| 状态存储 | **PostgreSQL 16 + pgvector**：事故、审计、RAG（向量 + 全文）、变更事件、检查点 |
| 检索 | pgvector 余弦 + `ts_rank_cd` 全文检索，**RRF（k=60）** 融合；无 Key 时用确定性哈希向量离线兜底 |
| 工具 | 自研审计包装层 + `tenacity` 指数退避重试 |
| 被测系统 | 3 个 FastAPI 微服务，`prometheus-client` 指标、JSON 日志、OpenTelemetry → Jaeger |
| 接口协议 | REST + **MCP**（`mcp` 2.x） |
| 前端 | Next.js 16 / React 19 |
| 基础设施 | Docker Compose、Prometheus、Grafana、Jaeger、Kubernetes 清单、Terraform（VPC / EKS / ECR / RDS） |
| 质量 | pytest + pytest-asyncio（47 个测试）、ruff（行宽 100）、GitHub Actions（测试 + 编译检查 + 5 个镜像构建） |

版本区间与实测解析版本见 [docs/TECH_STACK.md](docs/TECH_STACK.md)。

---

## 11. 诚实的边界

写进 README 的「没做到」，比写进 README 的「做到了」更值钱：

- **vLLM / 开源模型路径**：`docker-compose.vllm.yml` 存在，但**从未运行、从未评测**。
- **AWS 部署**：Terraform 通过 `terraform validate`，**从未 `apply`**。
- **Kubernetes**：清单与手动部署工作流已写好，**从未部署**；且 Prometheus 的 Pod 服务发现尚未配置。
- **GitHub Issue 创建**：无凭证时走模拟；**从未对真实仓库执行过**。
- **指标时效**：上表测量的是 `9f89cfe`。之后 reasoning prompt 有改动，「修复提案成功率」需要重跑 3 轮才能重新声明。
- **`EVAL-021`**：唯一一个数据契约用例，**三轮全错**，且被有意保留在原样。
- **没有告警产生端**：无 Prometheus 告警规则、无 Alertmanager、无 webhook 适配器。
- **同步阻塞**：数据库与 embedding 调用是同步的（`psycopg.connect`、OpenAI embeddings），跑在 async handler 里会阻塞事件循环。
- **只校验两个枚举字段**：LLM 输出并未对完整的 `InvestigationResult` schema 做校验。
- **评测口径**：只测「修复提案对不对」，不测「修完之后服务真的恢复了吗」。

更细的状态分级（Planned / Implemented / Tested / Completed）见 [docs/ROADMAP.md](docs/ROADMAP.md)。

---

## 12. 文档索引

| 文档 | 内容 | 适合谁 |
|---|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 代码级架构、执行流、数据模型、不变量、已知局限 | 要改代码的人 |
| [docs/DECISIONS.md](docs/DECISIONS.md) | 10 条技术决策：问题、备选、取舍、后果 | 做技术评审 / 面试的人 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 每个功能的真实状态（Implemented ≠ Tested）与已知缺口 | 想评估可信度的人 |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | 按 PR 记录的变化，含「先错后改」的痕迹 | 想看演进过程的人 |
| [docs/TECH_STACK.md](docs/TECH_STACK.md) | 选型、版本区间、实测解析版本、选型理由 | 想知道「为什么用它」的人 |
| [docs/喂饭级阅读教程.md](docs/喂饭级阅读教程.md) | 零基础读库指南：场景、全景、11 步生命周期、7 个真问题、测试数据怎么读 | 第一次读这个仓库的人 |
| [docs/喂饭级补充-告警是怎么回事.md](docs/喂饭级补充-告警是怎么回事.md) | 补背景：真实世界的告警是怎么冒出来的 | 想补运维常识的人 |
| [docs/带敲级开发指南.md](docs/带敲级开发指南.md) | 13 个里程碑，从空文件夹陪你敲出整套系统 | 想动手复刻的人 |

---

## 致谢与说明

本项目是一个**作品集 / 学习型工程**：它刻意把「AI Agent 在运维场景里能做什么、不能做什么、怎么证明自己有用」
这三件事讲清楚，而不是堆功能。若你要基于它做生产化改造，请先读
[第 11 节](#11-诚实的边界) 与 [docs/ROADMAP.md](docs/ROADMAP.md)。

欢迎提 Issue 与 PR。若这个项目对你有帮助，点一个 ⭐ 就是最好的鼓励。
