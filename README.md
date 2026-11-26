# Volterra AI — Agentic RFP-to-Proposal Automation

A proof-of-concept that takes an EV-charging-infrastructure **RFP** (Request for Proposal) from upload to a released
proposal PDF using a **LangGraph multi-agent workflow**, **deterministic engineering, compliance and pricing
engines**, and **five human-in-the-loop checkpoints**.

It runs locally in mock mode with no API key.

> **Disclaimer.** This is an independent portfolio demonstration. The product catalog ("Volterra"), prices, lead times,
> certifications, customers, sites, blueprints and compliance rules are **synthetic demonstration data**, and nothing
> here describes any real manufacturer or its products. Compliance results indicate consistency with RFP requirements
> against synthetic data — they are not regulatory certification, and site assessments do not replace site surveys or
> licensed electrical engineering.

![Live agent workflow](docs/screenshots/1_live_agent_workflow.png)

---

## The business problem

EV-charging vendors win large deals by answering RFPs from fleet operators, transit agencies and property owners.
Each RFP mixes four kinds of information that a sales engineer has to untangle:

| In the RFP | Examples |
|---|---|
| Site data | number of sites, fleet size, vehicle energy needs, arrival and departure windows, parking bays |
| Electrical constraints | available grid capacity (often missing or "to be confirmed"), supply voltage, transformer upgrades |
| Technical mandates | connector standards, OCPP version, network connectivity, certifications, payment |
| Commercial terms | warranty, uptime SLA, delivery deadline, budget, pricing structure |

Today the engineer reads the document, re-types requirements into a spreadsheet, picks chargers from a catalog,
sanity-checks grid capacity, checks compliance line by line, builds a quote and writes the proposal. That takes days
per RFP and is easy to get wrong:

| Pain point | Consequence | How this POC addresses it |
|---|---|---|
| Requirements re-keyed by hand, gaps silently assumed | Wrong sizing, rework after clarification | Every extracted value links to its page and source line; absent values are flagged `MISSING`, hedged ones `AMBIGUOUS` |
| Average-power arithmetic used as proof of feasibility | Designs that cannot charge every vehicle on schedule | A vehicle-level charging simulation (5-minute steps) decides feasibility |
| Grid limits checked late | Proposals that exceed site capacity, late redesigns | Site import limit and load management are modelled during configuration |
| Compliance checked from memory | Missed mandatory items such as lead time, listing or SLA | 20 deterministic rules; a mandatory failure cannot be approved |
| Pricing in spreadsheets | Arithmetic errors, inconsistent discounts | `Decimal` pricing engine; quote lines reconcile to the cent |
| Narrative written from scratch | Days of effort, unsupported claims | Proposal built only from approved records, with consistency checks before release |

**Design principle:** agents read, size and draft; deterministic engines do the maths and apply the rules; people make
the decisions. The LLM never does arithmetic.

The analytics page compares agent processing time with an **illustrative** manual baseline of about 36 hours per RFP.
That baseline is an assumption for discussion, not a measurement, so no time savings are claimed.
More detail: [docs/business_problem.md](docs/business_problem.md).

---

## Architecture

### System overview

```mermaid
flowchart LR
  U([Sales engineer /<br/>approver]) --> FE

  subgraph FE[Frontend: Next.js 16 + TypeScript]
    UI[Workflow, review and<br/>approval screens]
  end

  subgraph BE[Backend: FastAPI]
    API[REST API + SSE events]
    ORCH[LangGraph StateGraph<br/>runner + checkpoints]
    AG[Agent nodes]
    ENG[Deterministic engines<br/>simulation, compliance, pricing]
    LLM[LLM client<br/>with guardrails]
    PDF[Proposal builder<br/>+ ReportLab PDF]
    API --> ORCH --> AG
    AG --> ENG
    AG --> LLM
    AG --> PDF
  end

  FE <-->|REST + SSE| API
  AG --> DB[(SQLite: app data<br/>SQLAlchemy + Alembic)]
  ORCH --> CP[(SQLite: LangGraph<br/>checkpoints)]
  DATA[/Synthetic catalog, blueprints,<br/>rules, pricing, RFPs/] --> DB
  LLM -.->|live mode only| EXT[OpenAI-compatible<br/>endpoint]
```

### Agent workflow

```mermaid
flowchart TD
  S([RFP upload]) --> I[RFP intake] --> E[Requirement extraction] --> R{{Requirements review}}
  R -- re-extract --> E
  R -- approve --> B[Blueprint matching] --> C[Candidate configuration] --> SEL{{Configuration selection}}
  SEL --> V[Compliance validation]
  V -- "FAIL, auto-revise" --> C
  V -- "REVIEW, or revisions exhausted" --> CR{{Compliance review}}
  V -- PASS --> P[Pricing]
  CR -- revise --> C
  CR -- approve --> P
  P --> Q[Quote generation] --> CA{{Commercial approval}}
  CA -- request changes --> P
  CA -- approve --> G[Proposal generation] --> PR{{Proposal release}}
  PR -- regenerate --> G
  PR -- approve --> PDF([Proposal PDF])
```

Hexagons are human checkpoints: the graph calls `interrupt()`, persists its state, and resumes when a decision
arrives, including after a process restart. Reject paths are omitted here; see [docs/workflow.md](docs/workflow.md).

### Where the LLM is used

| Concern | Mock mode (default) | Live mode |
|---|---|---|
| Requirement extraction | Rule-based extractor | LLM, with each source quote checked against the document |
| Configuration rationale, executive summary | Templates | LLM, with numbers checked against computed facts |
| Blueprint matching, sizing, simulation | Deterministic | Deterministic |
| Compliance, pricing, quotes | Deterministic | Deterministic |

### Tech stack

| Layer | Technology |
|---|---|
| Orchestration | LangGraph, SQLite checkpointer |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic, ReportLab, pypdf, python-docx |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind v4, shadcn/ui, TanStack Query, Recharts, Framer Motion |
| Quality | pytest, built-in evaluation suites, per-agent traces |

More detail: [docs/architecture.md](docs/architecture.md).

---

## Screenshots

| Requirement review with source provenance | Configuration comparison |
|---|---|
| ![Requirements](docs/screenshots/2_requirement_extraction.png) | ![Configurations](docs/screenshots/3_configuration_comparison.png) |
| **Compliance validation** | **Pricing workbench** |
| ![Compliance](docs/screenshots/4_compliance_validation.png) | ![Pricing](docs/screenshots/5_pricing_workbench.png) |
| **Proposal studio** | **Generated proposal** |
| ![Proposal](docs/screenshots/6_proposal_studio.png) | [Sample PDF](docs/screenshots/7_sample_proposal_NorthStar.pdf) |

---

## What is implemented

| Area | Implementation |
|---|---|
| Orchestration | LangGraph `StateGraph` with 13 nodes, conditional edges (re-extract loop, compliance FAIL → revision loop, request-changes loop, regenerate loop), `interrupt()` checkpoints, durable `SqliteSaver` checkpointing, resume after process restart, retry from last checkpoint |
| Agent 1 — Intake & extraction | PDF/DOCX/TXT parsing with page provenance. **Live:** OpenAI-compatible LLM extraction with verbatim source-quote verification. **Mock:** deterministic rule-based extractor that reads the real document. Missing values → `MISSING` + clarification question; hedged values → `AMBIGUOUS` |
| Agent 2 — Blueprint matching | Fuzzy blueprint match, RFP vs blueprint reconciliation (conservative value wins), demand vs capacity, unmanaged-peak screen, compatibility score, warnings, missing info, next steps; SVG site layout generated from data |
| Agent 3 — Configuration | Constraint engine: catalog filters → quantity search → **vehicle-level charging schedule simulation** (5-min steps, per-charger power sharing, site load-management cap) → Cost / Balanced / Performance selection; deterministic rationale (LLM-written in live mode, numbers verified) |
| Agent 4 — Compliance | 20 deterministic rules (18 mandatory, 2 preference); PASS / FAIL / REVIEW / NOT_APPLICABLE with observed, expected, evidence, severity, recommended action. Missing evidence ⇒ REVIEW. Mandatory FAIL blocks approval and routes back to configuration |
| Agent 5 — Pricing | `Decimal` engine with a published calculation order: volume tiers, multi-site discount, PM fee, contingency, customer + negotiated discount, 10% approval threshold, 20% hard cap, ARR; lines must reconcile to the cent |
| Agent 6 — Quotes | Versioned quotes with quote lines per site, idempotency keys, revisions, comparison, submission, approval, audit trail |
| Agent 7 — Proposal | 13-section proposal assembled only from approved records, automated consistency checks (pricing, configuration ↔ quote, catalog specs, section coverage, unsupported-claim scan), draft and final PDFs (ReportLab) |
| Human-in-the-loop | Requirements review (edit / re-extract), configuration selection, technical & compliance review, commercial approval (role-gated), proposal release — every decision stored in `approvals` |
| Observability | Per-agent traces (schemas, tool calls, validation, errors, retries, tokens, cost), SSE event stream, timeline view |
| Evaluation | 5 suites / 21 metrics against ground truth and labelled cases; dashboard + pytest quality gates |
| Frontend | Next.js 16, TypeScript, Tailwind v4, shadcn/ui (Base UI), Framer Motion, Recharts, TanStack Query — 15 routes |

## Quick start (local, no API key)

Prerequisites: Python 3.12 (via [`uv`](https://docs.astral.sh/uv/) or system), Node.js 20+.

```bash
cp .env.example .env            # LLM_MODE=mock by default
make setup                      # backend venv + frontend node_modules
make backend                    # http://localhost:8000  (docs at /docs) — migrates + seeds on start
make frontend                   # http://localhost:3000  (in a second terminal)
```

Without `make`:

```bash
cd backend && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
cd frontend && npm install && npm run dev
```

Docker (not tested in the build environment — Docker was unavailable there): `docker compose up --build`.

### Live LLM mode

Set `LLM_MODE=live`, `LLM_API_KEY`, and optionally `LLM_BASE_URL` / `LLM_MODEL` (any OpenAI-compatible
chat-completions endpoint supporting JSON responses). Verified configuration (Groq):

```
LLM_MODE=live
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
LLM_REASONING_EFFORT=low
LLM_API_KEY=<your key>
```

The LLM is used only for requirement extraction,
configuration rationale and the executive summary; every LLM output is validated (source quotes must exist in the
document; narrative numbers must appear in the computed facts) and falls back to the deterministic path on failure.
All arithmetic, sizing, compliance and pricing stay deterministic. The UI shows "Demo Mode · Mock LLM" whenever no
LLM is in use, and mock output is labelled as deterministic, never as LLM reasoning.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LLM_MODE` | `mock` | `mock` or `live` |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible endpoint |
| `LLM_API_KEY` | — | required for live mode |
| `LLM_MODEL` | `gpt-4o-mini` | model name |
| `LLM_REASONING_EFFORT` | — | `low`/`medium`/`high` for reasoning models that support it |
| `LLM_INPUT_COST_PER_1K` / `LLM_OUTPUT_COST_PER_1K` | small defaults | trace cost estimates |
| `DATABASE_URL` | `sqlite:///backend/storage/volterra.db` | application database |
| `CHECKPOINT_DB_PATH` | `backend/storage/checkpoints.db` | LangGraph checkpoints |
| `STORAGE_DIR` | `backend/storage` | uploads + proposal PDFs |
| `CORS_ORIGINS` | `http://localhost:3000,…` | allowed frontend origins |
| `MAX_AUTO_REVISIONS` | `2` | automatic compliance-driven revision rounds |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | frontend → API base URL |

## Tests and evaluation

```bash
make test     # 57 pytest tests (unit + integration + API), ~4 s
make eval     # evaluation framework, results also visible on /analytics
make smoke    # full NorthStar run over HTTP against a running backend
```

Latest results: **57 passed**; evaluation **21/21 metrics at quality gate**
(see [docs/evaluation.md](docs/evaluation.md) for what those numbers do and do not mean).

Never commit `.env`; it is listed in `.gitignore`. Only `.env.example`, which has no secrets, belongs in the repository.

## Repository layout

```
volterra-ai/
├─ backend/
│  ├─ app/
│  │  ├─ agents/        7 agent nodes (intake, extraction, blueprint, configuration, compliance, pricing+quote, proposal)
│  │  ├─ graph/         LangGraph state, workflow, human checkpoints, runner, tracing wrapper
│  │  ├─ rules/         deterministic compliance engine
│  │  ├─ pricing/       Decimal pricing engine
│  │  ├─ services/      parser, extraction, site model, charging simulation, configuration engine,
│  │  │                 quoting, proposal builder + PDF, LLM client, seed, events
│  │  ├─ evaluation/    evaluation suites
│  │  ├─ api/           FastAPI routers        schemas/  Pydantic API + agent contracts
│  │  └─ models/        SQLAlchemy models      database/ engine & sessions
│  ├─ alembic/          migrations             tests/    pytest suite      scripts/ smoke test
├─ frontend/            Next.js app (app/, components/, features/, hooks/, lib/)
├─ data/                synthetic products, customers, RFP sources/PDFs + ground truth, blueprints, rules, pricing
└─ docs/                architecture, business problem, agents, data model, workflow, evaluation, demo script, deployment
```

## Documentation

- [Architecture](docs/architecture.md) · [Business problem](docs/business_problem.md) · [Agent design](docs/agent_design.md)
- [Data model](docs/data_model.md) · [Workflow](docs/workflow.md) · [Evaluation](docs/evaluation.md)
- [Five-minute demo script](docs/demo_script.md) · [Deployment guide](docs/deployment_guide.md)

## Known limitations

- The mock-mode extractor is a label/value parser. It extracts the three sample RFPs perfectly because they use
  "Label: value" requirement lines; free-form narrative RFPs need live LLM mode. Both modes score 100% on these three
  documents, which shows correctness on them, not general extraction quality on unseen RFPs.
- Live LLM mode was verified with Groq (`openai/gpt-oss-120b`, `LLM_REASONING_EFFORT=low`): 165/165 ground-truth
  fields, exact missing/ambiguous detection, and a full workflow to a released proposal for under $0.01 in LLM cost.
  A live workflow takes ~40–80 s of agent time (vs <1 s in mock mode) because of provider latency and free-tier rate
  limits; 429s are retried with backoff and any LLM failure falls back to the deterministic path. LLM outputs vary
  between runs; guardrails reject narratives with unsupported numbers (a few rationales typically fall back to the
  template).
- The charging simulation ignores battery taper, vehicle-swap latency beyond one 5-minute step, and stochastic
  arrivals; public-site demand uses a 2-hour peak model.
- One charger model per site configuration (plus accessories); mixed-fleet configurations are not generated.
- SQLite and an in-process thread pool are POC choices; production would use Postgres, a durable task queue and a
  Postgres checkpointer. There is no authentication; approver identity/role is self-declared in the UI.
- Docker files are provided but were not built in the development environment.

## License

[MIT](LICENSE)
