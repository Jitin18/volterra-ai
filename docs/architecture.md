# Volterra AI — Architecture

> Independent portfolio proof-of-concept. All products, prices, customers, sites and
> compliance rules are **synthetic demonstration data**.

## 1. System overview

```
┌──────────────────────────┐      REST + SSE       ┌──────────────────────────────────────────┐
│ Next.js 16 / TypeScript  │ ───────────────────▶  │ FastAPI (app.main)                       │
│ Tailwind v4 · shadcn/ui  │ ◀───────────────────  │  ├─ api/*            routers (OpenAPI)    │
│ Framer Motion · Recharts │   /api/workflows/:id/ │  ├─ graph/           LangGraph StateGraph │
└──────────────────────────┘        events         │  ├─ agents/          7 agent nodes        │
                                                    │  ├─ rules/           compliance engine    │
                                                    │  ├─ pricing/         Decimal pricing      │
                                                    │  ├─ services/        parser, sim, PDF, LLM│
                                                    │  └─ evaluation/      metric suites        │
                                                    └───────────────┬──────────────────────────┘
                                                                    │
                                     ┌──────────────────────────────┴───────────────┐
                                     │ SQLite: volterra.db (SQLAlchemy + Alembic)   │
                                     │ SQLite: checkpoints.db (LangGraph SqliteSaver)│
                                     └──────────────────────────────────────────────┘
```

## 2. Database schema (normalized, FK-linked)

`accounts → opportunities → rfps → sites → requirements`
`workflow_executions (rfp) → configurations → configuration_items → products`
`compliance_rules ← compliance_results → configurations`
`quotes (opportunity, workflow, parent_quote) → quote_lines (site, product)`
`approvals, proposals (quote), agent_traces, workflow_events, audit_events, evaluation_results`
`blueprints ← sites.blueprint_id`

Money columns are `Numeric(14,2)`; all arithmetic uses `decimal.Decimal`.

## 3. LangGraph state and nodes

State (`graph/state.py`): `workflow_id, opportunity_id, rfp_id, uploaded_document, parsed_document,
extracted_requirements, site_requirements, blueprint_matches, candidate_configurations,
selected_configurations, compliance_results, compliance_status, pricing_results, quote,
quote_lines, approval_status, proposal, execution_history (append reducer), validation_errors,
current_stage, revision_count, revision_context, llm_mode`.

```
START → rfp_intake → requirement_extraction → [requirements_review ⏸]
          ▲ (re-extract) ┘                         │ approve
                                                   ▼
            blueprint_matching → candidate_configuration → [configuration_selection ⏸]
                                       ▲                          │
                                       │ FAIL (auto-revise ≤2)    ▼
                                       └──────────── compliance_validation
                                       ▲ revise                   │ REVIEW → [compliance_review ⏸]
                                       └──────────────────────────┤ PASS / acknowledged
                                                                  ▼
                       pricing → quote_generation → [commercial_approval ⏸] → proposal_generation
                                                                                     │
                                                              [proposal_release ⏸] ─┴→ END
```
⏸ = `interrupt()` checkpoint, persisted by `SqliteSaver`; resumed with `Command(resume=…)`.
The pricing node prices the selected configs; the quote node writes a *draft* quote (v1) so the
commercial reviewer can inspect lines and create revisions before the commercial approval
checkpoint. Approval finalizes that quote version.

## 4. Deterministic vs. LLM boundaries

| Concern | Implementation |
|---|---|
| Requirement extraction | **Live**: LLM JSON extraction + verbatim source-quote verification. **Mock**: deterministic rule-based extractor (labelled, never presented as LLM output). |
| Configuration rationale, proposal executive summary | LLM in live mode (fact-constrained, numbers checked); deterministic templates in mock mode |
| Blueprint matching, configuration search, charging simulation | Deterministic Python |
| Compliance | Deterministic rule engine (20 rules) |
| Pricing, discounts, quote lines | Deterministic `Decimal` |
| Proposal content | Rendered only from approved quote + configurations + compliance results |

## 5. API contracts (prefix `/api`, full schema at `/docs`)

Accounts, opportunities, products, blueprints · `POST /rfps/upload`, `POST /rfps/samples/{key}/load`,
`GET /rfps/{id}/document` · `POST /workflows`, `GET /workflows/{id}`, `GET /workflows/{id}/events` (SSE),
`POST /workflows/{id}/resume`, `POST /workflows/{id}/retry` · `PATCH /requirements/{id}` ·
`GET /workflows/{id}/{requirements|sites|configurations|compliance|pricing|quotes|proposal}` ·
`POST /workflows/{id}/pricing/preview` · `POST /quotes/{id}/revisions` (Idempotency-Key) ·
`GET /quotes/{a}/compare/{b}` · `GET /proposals/{id}/download` · `GET /traces` · `GET|POST /evaluation`.

## 6. Frontend routes

`/` dashboard · `/opportunities` · `/rfp` upload & samples · `/workflows` · `/workflows/[id]` live
graph · `/workflows/[id]/{requirements,sites,configurations,compliance,pricing,quote,proposal}` ·
`/traces` · `/analytics` (incl. evaluation) · `/catalog`.

## 7. Human checkpoints

1. `requirements_review` — edit / approve / re-extract.
2. `configuration_selection` — choose one option per site.
3. `compliance_review` — only when results contain REVIEW; mandatory FAIL can never be approved.
4. `commercial_approval` — approve a quote version; discounts >10% require `commercial_manager`.
5. `proposal_release` — release (final PDF) or regenerate.

Every decision is written to `approvals`. Write paths use idempotency keys (workflow creation,
quote creation, quote revisions) so retries never duplicate quotes.
