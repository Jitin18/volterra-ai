"""Requirement extraction: real parsing, provenance, missing/ambiguous handling, file types."""
from __future__ import annotations

import pytest

from app.services.document_parser import DocumentParseError, parse_document
from app.services.extraction import extract_rule_based
from app.services.seed import sample_pdf_path


@pytest.fixture(scope="module")
def northstar():
    doc = parse_document(sample_pdf_path("northstar"))
    return doc, extract_rule_based(doc)


def test_valid_rfp_extracts_sites_and_core_fields(northstar):
    _, res = northstar
    assert [s["name"] for s in res.sites] == ["Seattle Distribution Center", "Portland Logistics Hub", "Sacramento Fleet Depot"]
    bs = res.by_site()
    assert bs[None]["customer_name"].value == "NorthStar Logistics"
    assert bs[None]["ocpp_version"].value == "2.0.1"
    assert bs[None]["delivery_deadline"].value == "2027-04-16"
    seattle = bs["Seattle Distribution Center"]
    assert seattle["fleet_size"].value == 50
    assert seattle["grid_capacity_kw"].value == 800
    assert seattle["arrival_window"].value == "18:00-20:00"
    assert seattle["vehicle_rotation"].value is True
    assert bs["Portland Logistics Hub"]["vehicle_rotation"].value is False


def test_missing_grid_capacity_is_flagged_not_fabricated(northstar):
    _, res = northstar
    r = res.by_site()["Sacramento Fleet Depot"]["grid_capacity_kw"]
    assert r.status == "MISSING"
    assert r.value is None
    assert r.clarification_question
    assert "not available" in r.source_text.lower()  # points at the statement in the document


def test_ambiguous_value_has_reduced_confidence(northstar):
    _, res = northstar
    r = res.by_site()["Portland Logistics Hub"]["grid_capacity_kw"]
    assert r.status == "AMBIGUOUS" and r.value == 500 and r.confidence < 0.7


def test_every_extracted_value_has_source_span(northstar):
    doc, res = northstar
    pages = {p["page"]: p["text"] for p in doc.pages}
    for r in res.requirements:
        if r.status == "MISSING" and r.source_page is None:
            continue
        assert r.source_page in pages
        span = pages[r.source_page][r.span_start:r.span_end]
        assert span.split(":")[0].strip() in r.source_text


def test_txt_rfp_is_parsed(tmp_path):
    p = tmp_path / "custom.txt"
    p.write_text("Customer: Test Fleet Co\nConnector Standard: CCS1\n4.1 Site 1: Alpha Depot\nFleet Size: 12 vans\n"
                 "Daily Energy per Vehicle: 50 kWh\nAvailable Grid Capacity: 300 kW\nParking Bays: 14\n")
    res = extract_rule_based(parse_document(p))
    site = res.by_site()["Alpha Depot"]
    assert site["fleet_size"].value == 12 and site["grid_capacity_kw"].value == 300
    assert site["arrival_window"].status == "MISSING"  # absent → missing, never invented


def test_docx_rfp_is_parsed(tmp_path):
    import docx

    d = docx.Document()
    for line in ["Customer: Docx Logistics", "Site 1: Beta Yard", "Fleet Size: 8 trucks", "Available Grid Capacity: 250 kW"]:
        d.add_paragraph(line)
    path = tmp_path / "rfp.docx"
    d.save(path)
    res = extract_rule_based(parse_document(path))
    assert res.by_site()["Beta Yard"]["grid_capacity_kw"].value == 250


def test_unsupported_file_type_rejected(tmp_path):
    p = tmp_path / "rfp.xlsx"
    p.write_bytes(b"x")
    with pytest.raises(DocumentParseError):
        parse_document(p)
