# Data Model

SQLAlchemy 2.x models in `backend/app/models/models.py`; schema managed by Alembic (`backend/alembic`). The app runs
`alembic upgrade head` and an idempotent seed on startup.

```
accounts ─< opportunities ─< rfps ─< sites ─< requirements
                │             │        └─> blueprints
                │             └─< workflow_executions ─< configurations ─< configuration_items >─ products
                │                          │                 └─< compliance_results >─ compliance_rules
                └─< quotes ─< quote_lines  │
                     └─< proposals         ├─< approvals
                                           ├─< agent_traces
                                           ├─< workflow_events
                                           └─< audit_events (quotes, requirement edits)
evaluation_results (independent)
```

| Table | Key columns |
|---|---|
| `accounts` | name, industry, region, customer_discount_pct |
| `opportunities` | account_id, stage, value_usd (set from the approved quote), is_synthetic_history |
| `rfps` | opportunity_id, version, file_path, file_type, pages (JSON with page text), status |
| `sites` | opportunity_id, rfp_id, blueprint_id, sequence, site_type (depot/public), match_assessment |
| `requirements` | rfp_id, site_id, req_key, category, value, unit, source_page, span_start/end, source_text, confidence, status, mandatory, extraction_method, clarification_question, edited_by |
| `blueprints` | grid_capacity_kw (+verified, source), voltage, bays, footprint, distance to panel, constraints, environment, permitting, labor factor, layout |
| `products` | full synthetic spec incl. power sharing, voltages, OCPP, network, warranty, prices, lead time, temperature range, availability, certifications |
| `workflow_executions` | rfp_id, idempotency_key (unique), status, current_stage, pending_checkpoint, llm_mode, revision_count, error |
| `configurations` | workflow_id, site_id, option_key, revision, primary product, counts, power, energy, peak import, utilization, costs, feasibility, metrics (simulation), assumptions, advantages, trade-offs, rationale + source, is_recommended/selected/superseded |
| `configuration_items` | configuration_id, product_id, quantity, role (charger, load_management, payment, connectivity, software) |
| `compliance_rules` / `compliance_results` | rule metadata; per-round results with observed, expected, status, explanation, evidence, severity, mandatory, recommended action |
| `quotes` | quote_number, version (unique per workflow), parent_quote_id, idempotency_key (unique), status, totals, pricing_inputs, pricing_snapshot |
| `quote_lines` | line_number, site_id, product_id, category, quantity, unit_price, discount_pct, line_total, recurring, optional |
| `approvals` | workflow_id, approval_type (checkpoint), decision, approver, approver_role, comments, payload |
| `proposals` | quote_id, version, status (Draft/Released/Rejected), file_path, content (JSON), consistency_check |
| `agent_traces` | per agent run: schemas, summaries, tool calls, validation, errors, warnings, retries, tokens, cost |
| `workflow_events` | append-only event log consumed by the SSE endpoint |
| `evaluation_results` | run_id, suite, metric, value, passed, details |

Money columns are `Numeric(14,2)`. LangGraph checkpoints live in a separate SQLite file (`checkpoints.db`).

## Synthetic datasets (`data/`)
- `products/catalog.json` — 14 chargers (AC, DC, HPC, a fleet power cabinet, an End-of-Sale legacy unit, a Limited
  unit) + accessories, software and service SKUs.
- `customers/accounts.json` — 6 accounts, 10 opportunities (7 flagged as synthetic history).
- `rfps/{northstar,metrotransit,urbancharge}/` — source markup, generated PDF, and hand-written `ground_truth.json`.
- `blueprints/blueprints.json` — 9 site blueprints (one per RFP site).
- `compliance/rules.json`, `pricing/pricing_rules.json`.
