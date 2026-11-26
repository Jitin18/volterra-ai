# Five-Minute Demo Script

**Setup (before the call):** `make backend` and `make frontend`, open http://localhost:3000. For a clean slate run
`make reset` first. Mock mode is fine — say so up front.

### 0:00 — Framing (30 s)
"RFPs for EV charging mix site engineering, compliance and commercial terms. This is a portfolio POC — synthetic
catalog and customers — showing how agentic AI can take an RFP to a proposal while engineers keep control. The LLM is
only used where interpretation is needed; sizing, compliance and pricing are deterministic."
Point at the **Demo Mode · Mock LLM** badge.

### 0:30 — Dashboard → RFP (30 s)
Overview: KPIs, pipeline (synthetic history vs live, clearly split). Click **Process New RFP**, select
**NorthStar Logistics** (3 depots, 150 vehicles), scroll the parsed preview, click **Launch Agentic Workflow**.

### 1:00 — Live workflow (30 s)
Watch nodes complete from real SSE events; the Agent Intelligence panel shows "Extracted 69 requirements across 3
sites… 1 missing, 1 ambiguous". The graph pauses at **Requirements Review**.

### 1:30 — Requirements (45 s)
Two-column view: click a requirement to highlight its source line. Show **Sacramento grid capacity: Missing** (the RFP
says it isn't available — nothing was invented) and **Portland 500 kW: Ambiguous** ("to be confirmed").
Optionally edit a value. **Approve Requirements**.

### 2:15 — Site intelligence (30 s)
Seattle: 4,000 kWh/night vs 800 kW. Warning: 16 connectors at full rate ≈ 2 MW would exceed capacity → needs power
sharing or load management. Show the generated layout and the "illustrative" label.

### 2:45 — Configurations (45 s)
Three options per site from ~36 simulated candidates. Balanced (8 × DC 90) fits under 800 kW without curtailment;
Performance (8 × DC 180) relies on load management. Hover cards to change the load-profile chart (grid cap line).
Mention: "If you pick Performance, compliance fails on lead time and the graph loops back to revise automatically."
Click **All balanced → Confirm**.

### 3:30 — Compliance (30 s)
Overall **REVIEW**: no mandatory failures; Portland and Sacramento capacity is unverified. Expand a rule: observed,
expected, evidence, action. A FAIL would block the approve button. Acknowledge and continue.

### 4:00 — Pricing & quote (40 s)
Pricing workbench: hardware / installation / infrastructure / software / maintenance, by-site chart. Drag the discount
to 9 % → total recalculated by the server and a "commercial manager approval required" warning appears. Reset it,
**Generate Quote**. In the Quote builder show lines grouped by site, versions, audit trail. **Approve quotation**.

### 4:40 — Proposal & traces (20 s)
Proposal studio: document preview, consistency checks all pass. **Generate Final Proposal**, then **Download PDF**.
Close on **Agent Traces** (timeline, tool calls, schema-validated outputs) and **Analytics** (evaluation 21/21; manual
baseline clearly labelled illustrative).

**Takeaway line:** "Agents do the reading, sizing and drafting; deterministic engines do the maths and the rules; people
make the decisions — and every step is traceable."
