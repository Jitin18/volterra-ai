# Agent Design

Every agent node is wrapped by `graph/tracing.agent_node`, which:
emits `agent_started` / `agent_completed` / `agent_failed` events (streamed over SSE), validates the structured output
against a Pydantic schema (`schemas/agents.py`), retries `TransientAgentError` up to twice, and persists an
`agent_traces` row (input summary, output, tool calls, validation results, warnings, errors, retries, token usage,
estimated cost, LLM mode). Traces never contain secrets or raw document text.

| # | Node | Responsibility | Deterministic? | Input → Output schema |
|---|---|---|---|---|
| 1a | `rfp_intake` | Parse PDF/DOCX/TXT into pages with offsets | yes | `IntakeInput` → `IntakeOutput` |
| 1b | `requirement_extraction` | Extract ~40 requirement types per project/site, with page + span, confidence, status | LLM in live mode, rule-based in mock | `ExtractionInput` → `ExtractionOutput` |
| 2 | `blueprint_matching` | Match sites to blueprints, build the normalised `SiteModel`, assess capacity/bays/constraints | yes | state → `BlueprintOutput` |
| 3 | `candidate_configuration` | Filter catalog, search quantities, simulate schedules, choose 3 options, write rationale | engine yes; rationale LLM in live mode | state → `ConfigurationOutput` |
| 4 | `compliance_validation` | Run 20 rules per selected configuration, decide PASS / REVIEW / FAIL, build revision context | yes | state → `ComplianceOutput` |
| 5 | `pricing` | Price the selected configurations with the Decimal engine | yes | state → `PricingOutput` |
| 6 | `quote_generation` | Persist a draft quote version + lines (idempotent) | yes | state → `QuoteOutput` |
| 7 | `proposal_generation` | Assemble 13 sections from approved records, consistency checks, draft PDF | yes; executive summary LLM in live mode | state → `ProposalOutput` |

## Extraction
- **Rule-based (mock):** logical-line reconstruction (handles wrapped lines and footers), site-section detection,
  label → field mapping, typed value parsers (numbers, dates, quarters, time windows, connector sets, OCPP versions,
  temperature ranges, money). Hedge words ("approximately", "to be confirmed", "scheduled") ⇒ `AMBIGUOUS` (0.6
  confidence). A label with no usable value, or a required field that never appears ⇒ `MISSING` with a clarification
  question.
- **LLM (live):** the model returns `{value, quote}` per field. Values are normalised by the same parsers; quotes are
  located in the document to recover page/span. Unverifiable quotes ⇒ `AMBIGUOUS` at 0.45 confidence. Any LLM failure
  falls back to the rule-based extractor and is recorded as a trace warning.

## Site model and assumptions (`services/site_model.py`)
Merges approved requirements with the blueprint. RFP vs blueprint conflicts keep the lower (conservative) capacity and
are reported. Missing inputs are replaced only by documented assumptions (e.g. blueprint capacity, 70 % of battery as
daily energy, default windows); any sizing assumption marks the site **provisional**, which carries into configurations
(`PROVISIONAL`) and compliance (`REVIEW`).

## Configuration engine (`services/configuration_engine.py`, `services/charging_sim.py`)
1. Hard filters: connector set (all-of / any-of), voltage, mandatory charger type, per-port power, temperature range,
   footprint, payment support, OCPP, network, orderability.
2. Quantity search from the minimum connector count (min simultaneous, ports, or one per vehicle when rotation is not
   allowed) up to the bay limit. If nameplate import exceeds the grid limit, a load-management controller is added and
   the simulation enforces the cap; products without load-management support are rejected.
3. Simulation: vehicles arrive/depart across their windows; each charger shares its rated power across its connectors
   (max-min fair water-filling) subject to per-connector and vehicle acceptance limits; the site cap is applied the same
   way. Output: vehicles served, energy, peak import, fleet-ready time, worst-case margin, queue depth, load profile.
4. Selection: **Cost** = cheapest feasible; **Performance** = best readiness margin / per-port power within a
   plausibility band (≤2.5× cost, ≤2× grid nameplate); **Balanced** = weighted cost/margin score with penalties for
   load-management dependence, preference mismatch and thin margins. Labels are kept monotonic in cost.

Commercial supply constraints (lead time, warranty, listing evidence) are intentionally checked by the compliance
agent, not the engine. A compliance FAIL on a product-level rule excludes that product in the next revision round.

## Compliance engine (`rules/engine.py`)
Pure functions per rule; a rule that throws yields REVIEW, never PASS. Overall status = FAIL if any mandatory rule
fails, else REVIEW if any mandatory rule needs review, else PASS. Preference rules (CR-019, CR-020) never block.

## Pricing (`pricing/engine.py`)
See the calculation order in `data/pricing/pricing_rules.json`. All values are `Decimal`, each line rounded half-up to
cents, and the engine raises if Σ lines ≠ total.

## Proposal (`services/proposal_builder.py`, `services/proposal_pdf.py`)
Built from the approved quote, its configuration IDs, the latest compliance round, blueprint assessments and the
catalog. Consistency checks: 13/13 sections, proposal total = quote total = Σ lines, charger quantities per product
match the quote, technical specs equal catalog values, per-site totals reconcile, no unsupported claims
("guaranteed", "fully certified", …), no failed mandatory rules. Release is blocked if any check fails.
