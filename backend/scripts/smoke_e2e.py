"""End-to-end smoke test over HTTP: NorthStar RFP from upload to released proposal PDF.

Usage: python scripts/smoke_e2e.py [--api http://localhost:8000] [--strategy balanced]
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--sample", default="northstar")
    ap.add_argument("--strategy", default="balanced", choices=["cost_optimized", "balanced", "performance"])
    a = ap.parse_args()
    c = httpx.Client(base_url=a.api, timeout=60)

    def wait(wf):
        for _ in range(1200):  # up to 5 min (live LLM mode)
            d = c.get(f"/api/workflows/{wf}").json()
            if not d["is_running"] and d["status"] != "running":
                return d
            time.sleep(0.25)
        raise TimeoutError("workflow did not settle")

    def resume(wf, **p):
        r = c.post(f"/api/workflows/{wf}/resume", json=p)
        r.raise_for_status()
        d = wait(wf)
        print(f"  ✓ {p['checkpoint']:<24} → {d['status']} {d['pending_checkpoint'] or ''}")
        return d

    rfp = c.post(f"/api/rfps/samples/{a.sample}/load").json()
    wf = c.post("/api/workflows", json={"rfp_id": rfp["id"], "idempotency_key": str(uuid.uuid4())}).json()["id"]
    print(f"workflow {wf}")
    d = wait(wf)
    resume(wf, checkpoint="requirements_review", decision="approve", approver="smoke")
    d = resume(wf, checkpoint="configuration_selection", strategy=a.strategy)
    while d["pending_checkpoint"] == "configuration_selection":  # compliance FAIL → revised options
        d = resume(wf, checkpoint="configuration_selection", strategy=a.strategy)
    if d["pending_checkpoint"] == "compliance_review":
        d = resume(wf, checkpoint="compliance_review", decision="approve", acknowledge_review_items=True, approver="smoke", approver_role="engineering_lead")
    q = c.get(f"/api/workflows/{wf}/quotes").json()[0]
    print(f"  quote {q['quote_number']} v{q['version']} total ${float(q['total']):,.2f}")
    resume(wf, checkpoint="commercial_approval", decision="approve", quote_id=q["id"], approver="smoke", approver_role="sales_manager")
    resume(wf, checkpoint="proposal_release", decision="approve", approver="smoke", approver_role="director")
    p = c.get(f"/api/workflows/{wf}/proposal").json()
    pdf = c.get(f"/api/proposals/{p['id']}/download")
    ok = p["status"] == "Released" and pdf.content[:4] == b"%PDF" and p["consistency_check"]["passed"]
    print(f"proposal {p['id']} {p['status']} · {len(pdf.content):,} bytes · consistency {'passed' if p['consistency_check']['passed'] else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
