# Business Problem

## Context
Enterprise EV-charging vendors sell to fleet operators, municipal transit agencies, logistics companies and
commercial real-estate owners. Deals arrive as RFPs that combine:

- **Site data** — number of sites, fleet size per site, vehicle energy needs, arrival/departure windows, parking bays.
- **Electrical constraints** — available grid capacity (often missing or "to be confirmed"), supply voltage, transformer upgrades.
- **Technical mandates** — connector standards, OCPP version, network connectivity, listings/certifications, payment.
- **Commercial terms** — warranty, uptime SLA, delivery deadline, budget, pricing structure.

## Today's manual process
A sales engineer reads the document, re-types requirements into a spreadsheet, looks up site drawings, picks charger
models from the catalog, sanity-checks grid capacity, checks compliance line by line, requests pricing, builds a quote
in a CPQ system and writes a proposal. Typical pain points:

| Pain point | Consequence |
|---|---|
| Requirements re-keyed by hand, missing data silently assumed | Wrong sizing, rework after customer clarification |
| Average-power arithmetic used as "proof" of feasibility | Configurations that cannot charge every vehicle in the real schedule |
| Grid limits checked late | Proposals that exceed site capacity, or expensive late redesigns |
| Compliance checked from memory | Missed mandatory items (lead time, listing, SLA) |
| Pricing in spreadsheets | Arithmetic errors, inconsistent discounts, quote ≠ proposal |
| Narrative written from scratch | Days of effort; unsupported claims slip in |

## What Volterra AI demonstrates
1. **Extraction with provenance** — every value links to a page and line; absent values are flagged, never invented.
2. **Engineering-grade sizing** — a vehicle-level schedule simulation, not average power, decides feasibility; load
   management is modelled explicitly against the site's import limit.
3. **Deterministic guardrails** — compliance and pricing are rule-based and reproducible; an LLM never does arithmetic.
4. **Human control at the right points** — five checkpoints where a person reviews, edits, selects or approves; a
   mandatory compliance failure cannot be approved.
5. **One source of truth** — the proposal is rendered from the approved quote and configuration and is checked for
   consistency before release.

## Expected value (illustrative, not measured)
The analytics page compares measured agent processing time with an **illustrative** manual baseline of ~36 hours per
RFP. The baseline is an assumption for discussion, not an observation; the app never presents savings as verified
business results.
