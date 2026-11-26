# Evaluation

`backend/app/evaluation/runner.py` implements five suites. Run them from the Analytics page ("Run evaluation suite"),
`POST /api/evaluation/run`, or `make eval`. Results are stored in `evaluation_results`; pytest
(`tests/test_evaluation.py`) enforces the quality gates.

| Suite | Metric | How it is computed | Gate |
|---|---|---|---|
| Extraction | field precision / recall / exact-match accuracy | Extractor output vs hand-written `ground_truth.json` for 3 RFPs (~95 fields) | ≥ 0.9 |
| | missing-requirement detection | Expected-missing fields reported as `MISSING` | 100 % |
| | ambiguity detection | Expected-ambiguous fields reported as `AMBIGUOUS` | 100 % |
| | source attribution accuracy | Stored span on the stored page matches the source line | 100 % |
| Configuration | constraint satisfaction | Every option over 9 sites: connectors ≥ required, ≤ bays, peak ≤ grid, compatible | 100 % |
| | grid compliance, charging feasibility, product compatibility | per option | 100 % / ≥ 90 % / 100 % |
| Compliance | rule execution accuracy | 24 labelled cases (valid, incompatible connector, unsupported voltage, exceeded / missing / unverified grid, insufficient window, End-of-Sale, limited, lead time, temperature, bays, footprint, warranty, payment, SLA, Buy America, certification) | 100 % |
| | mandatory failure detection, false-pass rate | over labelled FAIL/REVIEW cases | 100 %, 0 % |
| Pricing | calculation accuracy | Engine vs an independent hand calculation of a golden case | exact |
| | quote-line reconciliation, discount rule accuracy | Σ lines = total; threshold flag; >20 % rejected | 100 % |
| Proposal | data consistency, section coverage, pricing consistency, unsupported-claim-free rate | Over all generated proposals' consistency checks | 100 % |
| | unsupported-claim detector | Detector flags "guaranteed" and accepts neutral wording | pass |

## Reading the results honestly
- **Extraction = 100 %** because the sample RFPs present requirements as labelled lines that the rule-based
  extractor was written to parse. It shows the extractor is correct on these documents and that missing/ambiguous
  handling works; it does not show generalisation to arbitrary RFP prose. Live LLM mode (verified with Groq `openai/gpt-oss-120b`: 165/165 fields, exact
  missing/ambiguous detection) is the path for that and should be evaluated with additional, unseen documents.
- The extraction suite evaluates whichever mode is active; the result's `method` detail records `llm` or `rule_based`.
- The compliance and pricing cases are author-labelled; they verify the implemented rules behave as specified.
- Configuration metrics check hard constraints, not optimality.

## Automated tests (57)
`test_extraction` (7) · `test_configuration` (7) · `test_compliance` (24 parametrised + 2) · `test_pricing` (6) ·
`test_workflow` (7: full run, resume after restart, FAIL→revision loop, failed compliance cannot be approved,
duplicate quote request, proposal data mismatch, API errors) · `test_evaluation` (4 quality gates).
