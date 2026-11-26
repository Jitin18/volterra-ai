"""Requirement extraction.

Two strategies share one output schema (``ExtractedRequirement``):

* ``rule_based`` (mock mode): deterministic label/value extraction over the parsed document text,
  with page + character-span provenance. It reads the actual document; it is not a fixture.
* ``llm`` (live mode): the LLM proposes values plus a verbatim source quote; every quote is
  verified against the document text, and values are normalised by the same parsers.

Absent values are never invented: they are emitted as ``MISSING`` with a clarification question.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.services.document_parser import ParsedDocument
from app.services.llm import LLMClient, LLMUnavailable

HEDGES = re.compile(
    r"\b(approximately|approx\.?|about|around|estimated|to be confirmed|tbc|tbd|subject to|pending|scheduled|following the|"
    r"expected|anticipated|preliminary)\b",
    re.I,
)
NOT_AVAILABLE = re.compile(r"\b(not available|not yet determined|unknown|to be determined|will be confirmed|not provided|n/a)\b", re.I)


@dataclass
class FieldSpec:
    key: str
    labels: list[str]
    category: str
    kind: str
    unit: str | None = None
    scope: str = "site"  # project | site | both
    mandatory: bool = True
    label: str = ""


FIELDS: list[FieldSpec] = [
    FieldSpec("customer_name", ["Customer", "Issuing Agency"], "Business", "text", scope="project", label="Customer"),
    FieldSpec("project_name", ["Project Name"], "Business", "text", scope="project", label="Project name"),
    FieldSpec("rfp_reference", ["RFP Reference", "RFP No", "RFP Number"], "Business", "text", scope="project", label="RFP reference"),
    FieldSpec("issue_date", ["Issue Date"], "Business", "date", scope="project", label="Issue date"),
    FieldSpec("award_date", ["Anticipated Award Date", "Award Date"], "Business", "date", scope="project", label="Anticipated award date"),
    FieldSpec("total_fleet_size", ["Total Fleet Size"], "Business", "int", "vehicles", scope="project", label="Total fleet size"),
    FieldSpec("site_count", ["Number of Sites"], "Business", "int", "sites", scope="project", label="Number of sites"),
    FieldSpec("connector_types", ["Connector Standard", "Connector Type", "Required Connectors"], "Technical", "connectors", scope="both", label="Connector standard"),
    FieldSpec("ocpp_version", ["Communication Protocol", "OCPP"], "Technical", "ocpp", scope="project", label="OCPP version"),
    FieldSpec("network_connectivity", ["Network Connectivity"], "Technical", "network", scope="project", label="Network connectivity"),
    FieldSpec("supply_voltage_v", ["Supply Voltage", "Service Voltage"], "Technical", "voltage", "V", scope="both", label="Supply voltage"),
    FieldSpec("certifications", ["Required Certification", "Required Certifications"], "Compliance", "certs", scope="project", label="Required certification"),
    FieldSpec("buy_america", ["Buy America"], "Compliance", "required_flag", scope="project", label="Buy America"),
    FieldSpec("payment_integration", ["Payment Integration"], "Compliance", "required_flag", scope="project", label="Payment integration"),
    FieldSpec("iso15118", ["Plug and Charge"], "Compliance", "preference_flag", scope="project", mandatory=False, label="ISO 15118 Plug & Charge"),
    FieldSpec("budget_usd", ["Indicative Budget", "Budget"], "Commercial", "money", "USD", scope="project", mandatory=False, label="Indicative budget"),
    FieldSpec("target_completion", ["Target Completion"], "Commercial", "quarter", scope="project", label="Target completion"),
    FieldSpec("delivery_deadline", ["Equipment Delivery Deadline", "Delivery Deadline"], "Commercial", "date", scope="project", label="Equipment delivery deadline"),
    FieldSpec("warranty_years", ["Warranty"], "Commercial", "years", "years", scope="project", label="Warranty term"),
    FieldSpec("uptime_sla_pct", ["Uptime SLA", "Uptime Requirement"], "Commercial", "pct", "%", scope="project", label="Uptime SLA"),
    # Site scope
    FieldSpec("location", ["Location"], "Site", "text", label="Location"),
    FieldSpec("fleet_size", ["Fleet Size"], "Site", "int", "vehicles", label="Fleet size"),
    FieldSpec("vehicle_type", ["Vehicle Type"], "Site", "vehicle", label="Vehicle type"),
    FieldSpec("daily_energy_kwh", ["Daily Energy per Vehicle"], "Site", "float", "kWh", label="Daily energy per vehicle"),
    FieldSpec("vehicle_max_ac_kw", ["Vehicle Max AC Charge Rate"], "Technical", "float", "kW", mandatory=False, label="Vehicle max AC rate"),
    FieldSpec("vehicle_max_dc_kw", ["Vehicle Max DC Charge Rate"], "Technical", "float", "kW", label="Vehicle max DC rate"),
    FieldSpec("arrival_window", ["Arrival Window"], "Site", "window", label="Arrival window"),
    FieldSpec("departure_window", ["Departure Window"], "Site", "window", label="Departure window"),
    FieldSpec("charging_window_hours", ["Charging Window"], "Site", "float", "hours", label="Charging window"),
    FieldSpec("grid_capacity_kw", ["Available Grid Capacity", "Grid Capacity"], "Technical", "float", "kW", label="Available grid capacity"),
    FieldSpec("parking_bays", ["Parking Bays"], "Site", "int", "bays", label="Parking bays"),
    FieldSpec("min_simultaneous", ["Minimum Simultaneous Charging"], "Site", "int", "vehicles", label="Minimum simultaneous charging"),
    FieldSpec("vehicle_rotation", ["Vehicle Rotation"], "Site", "permit", label="Vehicle rotation"),
    FieldSpec("preferred_charger_type", ["Preferred Charger Type"], "Technical", "charger_type", mandatory=False, label="Preferred charger type"),
    FieldSpec("required_charger_type", ["Charger Type Required", "Required Charger Type"], "Technical", "charger_type", label="Required charger type"),
    FieldSpec("temperature_range", ["Ambient Temperature Range", "Operating Temperature"], "Site", "temp_range", "°C", label="Ambient temperature range"),
    FieldSpec("min_ports", ["Minimum Charging Ports"], "Site", "int", "ports", label="Minimum charging ports"),
    FieldSpec("min_power_per_port_kw", ["Minimum Power per Port"], "Technical", "float", "kW", label="Minimum power per port"),
    FieldSpec("peak_hour_sessions", ["Peak Hour Sessions"], "Site", "int", "sessions/h", label="Peak hour sessions"),
    FieldSpec("session_energy_kwh", ["Average Session Energy"], "Site", "float", "kWh", label="Average session energy"),
    FieldSpec("dwell_minutes", ["Average Dwell Time"], "Site", "float", "min", label="Average dwell time"),
]
SPEC_BY_KEY = {f.key: f for f in FIELDS}
DERIVED_SPECS = {
    "battery_capacity_kwh": FieldSpec("battery_capacity_kwh", [], "Site", "float", "kWh", label="Battery capacity"),
    "temp_min_c": FieldSpec("temp_min_c", [], "Site", "float", "°C", label="Minimum ambient temperature"),
    "temp_max_c": FieldSpec("temp_max_c", [], "Site", "float", "°C", label="Maximum ambient temperature"),
    "project_objectives": FieldSpec("project_objectives", [], "Business", "list", scope="project", mandatory=False, label="Project objectives"),
}

REQUIRED_PROJECT = ["customer_name", "connector_types", "ocpp_version", "delivery_deadline", "warranty_years", "uptime_sla_pct", "award_date"]
REQUIRED_DEPOT = ["fleet_size", "daily_energy_kwh", "arrival_window", "departure_window", "grid_capacity_kw", "parking_bays", "temp_min_c", "temp_max_c"]
REQUIRED_PUBLIC = ["min_ports", "min_power_per_port_kw", "peak_hour_sessions", "session_energy_kwh", "dwell_minutes", "grid_capacity_kw", "parking_bays", "temp_min_c", "temp_max_c"]

CLARIFICATIONS = {
    "grid_capacity_kw": "Please confirm the electrical capacity (kW) available for EV charging at this site, ideally with a utility capacity letter.",
    "daily_energy_kwh": "Please provide the average daily energy requirement per vehicle (kWh) or daily route distance.",
    "arrival_window": "Please provide the typical vehicle return (arrival) window.",
    "departure_window": "Please provide the typical vehicle departure window.",
    "delivery_deadline": "Please confirm the required equipment delivery date.",
    "warranty_years": "Please state the minimum required warranty term.",
}


@dataclass
class LogicalLine:
    page: int
    start: int
    end: int
    text: str


@dataclass
class ExtractedRequirement:
    req_key: str
    label: str
    category: str
    value: object | None
    display_value: str | None
    unit: str | None
    site: str | None
    source_page: int | None
    span_start: int | None
    span_end: int | None
    source_text: str | None
    confidence: float
    status: str  # EXTRACTED | AMBIGUOUS | MISSING
    mandatory: bool
    method: str
    clarification_question: str | None = None
    notes: str | None = None


@dataclass
class ExtractionResult:
    method: str
    requirements: list[ExtractedRequirement] = field(default_factory=list)
    sites: list[dict] = field(default_factory=list)  # [{"name", "sequence", "site_type"}]
    warnings: list[str] = field(default_factory=list)

    def by_site(self) -> dict[str | None, dict[str, ExtractedRequirement]]:
        out: dict[str | None, dict[str, ExtractedRequirement]] = {}
        for r in self.requirements:
            out.setdefault(r.site, {})[r.req_key] = r
        return out


# ----------------------------------------------------------------------------- value parsers
NUM = r"-?\d[\d,]*(?:\.\d+)?"


def _num(s: str) -> float | None:
    m = re.search(NUM, s)
    return float(m.group(0).replace(",", "")) if m else None


def _all_nums(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(NUM, s)]


def _clean_int(v: float | None) -> int | float | None:
    if v is None:
        return None
    return int(v) if float(v).is_integer() else v


MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def parse_value(kind: str, raw: str) -> tuple[object | None, str | None]:
    """Return (normalised value, note). Value None means not determinable from text."""
    s = raw.strip()
    if not s or (NOT_AVAILABLE.search(s) and not re.search(r"\d", s)):
        return None, None
    if NOT_AVAILABLE.search(s) and kind in {"float", "int"}:
        return None, None
    if kind == "text":
        return s.rstrip("."), None
    if kind == "int":
        n = _num(s)
        return (int(n) if n is not None else None), None
    if kind == "float":
        n = _num(s)
        note = None
        nums = _all_nums(s)
        if len(nums) > 1 and kind == "float":
            note = f"Multiple numeric values in source ({', '.join(f'{x:g}' for x in nums)}); first stated value used."
        return _clean_int(n), note
    if kind == "years":
        m = re.search(r"(\d+)\s*(?:-|\s)?year", s, re.I) or re.fullmatch(r"\s*(\d+)\s*", s)  # LLMs may return a bare number
        return (int(m.group(1)) if m else None), None
    if kind == "pct":
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", s) or re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", s)
        return (_clean_int(float(m.group(1))) if m else None), None
    if kind == "money":
        m = re.search(r"(?:USD|\$)\s*([\d,]+(?:\.\d+)?)\s*(million|m\b)?", s, re.I) or re.fullmatch(r"\s*([\d,]+(?:\.\d+)?)()\s*", s)
        if not m:
            return None, None
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1_000_000
        return _clean_int(v), None
    if kind == "date":
        m = re.search(rf"({MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})", s)
        if m:
            return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat(), None
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
        return (m.group(0) if m else None), None
    if kind == "quarter":
        m = re.search(r"Q([1-4])\s*(\d{4})", s, re.I)
        return (f"Q{m.group(1)} {m.group(2)}" if m else None), None
    if kind == "window":
        m = re.search(r"(\d{1,2}:\d{2})\s*(?:-|–|to)\s*(\d{1,2}:\d{2})", s)
        return (f"{m.group(1).zfill(5)}-{m.group(2).zfill(5)}" if m else None), None
    if kind == "permit":
        if re.search(r"\bnot permitted|\bno\b|prohibited|not allowed", s, re.I):
            return False, None
        if re.search(r"permitted|allowed|yes", s, re.I):
            return True, None
        return None, None
    if kind == "charger_type":
        if re.search(r"\bHPC\b|high[- ]power", s, re.I):
            return "HPC", None
        if re.search(r"\bDC\b", s):
            return "DC", None
        if re.search(r"\bAC\b|level 2", s, re.I):
            return "AC", None
        return None, None
    if kind == "connectors":
        found = [c for c in ["CCS1", "CCS2", "NACS", "J1772", "CHAdeMO"] if re.search(rf"\b{c}\b", s, re.I)]
        note = None
        if re.search(r"\bor\b", s, re.I) and len(found) > 1:
            note = "Alternatives accepted (any listed connector satisfies the requirement)."
        return (sorted(found) if found else None), note
    if kind == "ocpp":
        m = re.search(r"OCPP\s*(\d\.\d(?:\.\d)?J?)", s, re.I) or re.fullmatch(r"\s*(\d\.\d(?:\.\d)?J?)\s*", s)
        return (m.group(1) if m else None), None
    if kind == "network":
        found = [n for n in ["LTE", "Ethernet", "Wi-Fi"] if re.search(rf"\b{re.escape(n)}\b", s, re.I)]
        # Text such as "site Ethernet cannot be guaranteed" is a negation — keep only mandatory modality.
        if "LTE" in found and re.search(r"ethernet cannot|ethernet not", s, re.I):
            found = ["LTE"]
        return (found or None), None
    if kind == "voltage":
        m = re.search(r"(\d{3})\s*V", s)
        return (int(m.group(1)) if m else None), None
    if kind == "certs":
        found = sorted(set(re.findall(r"\bUL\s?\d{3,4}\b", s)))
        return ([f.replace("UL", "UL ").replace("  ", " ").strip() for f in found] or None), None
    if kind == "required_flag":
        return (True if re.search(r"mandatory|required|must|^\s*(true|yes)\s*$", s, re.I) else None), None
    if kind == "preference_flag":
        return ("preferred" if re.search(r"prefer", s, re.I) else ("required" if re.search(r"mandatory|required", s, re.I) else None)), None
    if kind == "vehicle":
        return s, None
    if kind == "temp_range":
        nums = re.findall(r"(-?\d+(?:\.\d+)?)\s*°?\s*C", s)
        if len(nums) >= 2:
            return {"min": _clean_int(float(nums[0])), "max": _clean_int(float(nums[1]))}, None
        return None, None
    return s, None


def display(value: object, unit: str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value)
    if isinstance(value, (int, float)):
        if unit == "USD":
            return f"${value:,.0f}"
        txt = f"{value:,}" if isinstance(value, int) else f"{value:g}"
        return f"{txt} {unit}" if unit else txt
    return str(value)


# ----------------------------------------------------------------------------- line model
FOOTER = re.compile(r"(SYNTHETIC DEMONSTRATION DOCUMENT|^Page \d+$)", re.I)
LABEL_LINE = re.compile(r"^([A-Z][A-Za-z0-9 /&().'\-]{1,60}?):\s*(.*)$")
SITE_HEADER = re.compile(r"^(?:\d+(?:\.\d+)*\s+)?Site\s+(\d+)\s*[:\-–]\s*(.+)$", re.I)
SECTION_HEADER = re.compile(r"^\d+\.\s+[A-Z]")


def logical_lines(doc: ParsedDocument) -> list[LogicalLine]:
    out: list[LogicalLine] = []
    for page in doc.pages:
        text = page["text"]
        pos = 0
        for raw in text.split("\n"):
            start = text.find(raw, pos)
            pos = start + len(raw)
            line = raw.strip()
            if not line or FOOTER.search(line):
                continue
            prev = out[-1] if out else None
            is_continuation = (
                prev is not None
                and prev.page == page["page"]
                and not LABEL_LINE.match(line)
                and not SITE_HEADER.match(line)
                and not SECTION_HEADER.match(line)
                and not line.startswith("•")
                and (line[0].islower() or prev.text.endswith((",", "—", "-", ";", "(")))
            )
            if is_continuation:
                prev.text = f"{prev.text} {line}"
                prev.end = start + len(raw)
            else:
                out.append(LogicalLine(page=page["page"], start=start, end=start + len(raw), text=line))
    return out


def _match_spec(label: str, scope: str) -> FieldSpec | None:
    norm = label.strip().lower().rstrip(".")
    for spec in FIELDS:
        if spec.scope not in (scope, "both"):
            continue
        for lbl in spec.labels:
            if norm == lbl.lower():
                return spec
    return None


def _confidence(spec: FieldSpec, label: str, raw: str, value: object) -> tuple[float, str]:
    if HEDGES.search(raw):
        return 0.6, "AMBIGUOUS"
    exact = label.strip().lower() == spec.labels[0].lower()
    return (0.97 if exact else 0.88), "EXTRACTED"


# ----------------------------------------------------------------------------- rule-based
def extract_rule_based(doc: ParsedDocument) -> ExtractionResult:
    result = ExtractionResult(method="rule_based")
    lines = logical_lines(doc)
    current_site: str | None = None
    in_objectives = False
    objectives: list[LogicalLine] = []

    def add(spec: FieldSpec, value, note, line: LogicalLine, raw: str, label: str, site: str | None):
        conf, status = _confidence(spec, label, raw, value)
        if note and status == "EXTRACTED" and "Multiple" in note:
            conf, status = 0.7, "AMBIGUOUS"
        if value is None:
            result.requirements.append(ExtractedRequirement(
                spec.key, spec.label, spec.category, None, None, spec.unit, site, line.page, line.start, line.end,
                line.text, 0.95, "MISSING", spec.mandatory, "rule_based",
                CLARIFICATIONS.get(spec.key, f"Please provide: {spec.label.lower()}."),
                "Requirement label present but no usable value stated in the document.",
            ))
            return
        if spec.kind == "temp_range":
            for k, v in (("temp_min_c", value["min"]), ("temp_max_c", value["max"])):
                d = DERIVED_SPECS[k]
                result.requirements.append(ExtractedRequirement(
                    k, d.label, d.category, v, display(v, "°C"), "°C", site, line.page, line.start, line.end,
                    line.text, conf, status, True, "rule_based"))
            return
        if spec.kind == "vehicle":
            bat = re.search(r"(\d+(?:\.\d+)?)\s*kWh", raw)
            if bat:
                d = DERIVED_SPECS["battery_capacity_kwh"]
                v = _clean_int(float(bat.group(1)))
                result.requirements.append(ExtractedRequirement(
                    d.key, d.label, d.category, v, display(v, "kWh"), "kWh", site, line.page, line.start, line.end,
                    line.text, 0.9, "EXTRACTED", False, "rule_based"))
        result.requirements.append(ExtractedRequirement(
            spec.key, spec.label, spec.category, value, display(value, spec.unit), spec.unit, site, line.page,
            line.start, line.end, line.text, conf, status, spec.mandatory, "rule_based",
            CLARIFICATIONS.get(spec.key) if status == "AMBIGUOUS" else None, note))

    for line in lines:
        sh = SITE_HEADER.match(line.text)
        if sh:
            current_site = sh.group(2).strip()
            result.sites.append({"name": current_site, "sequence": int(sh.group(1)), "page": line.page})
            in_objectives = False
            continue
        if SECTION_HEADER.match(line.text):
            if current_site and not re.search(r"site", line.text, re.I):
                current_site = None
            in_objectives = bool(re.search(r"objective", line.text, re.I))
            continue
        if in_objectives and line.text.startswith("•"):
            objectives.append(line)
            continue
        m = LABEL_LINE.match(line.text)
        if not m:
            continue
        label, raw = m.group(1), m.group(2)
        scope = "site" if current_site else "project"
        spec = _match_spec(label, scope)
        if not spec:
            continue
        value, note = parse_value(spec.kind, raw)
        add(spec, value, note, line, raw, label, current_site)

    if objectives:
        d = DERIVED_SPECS["project_objectives"]
        vals = [o.text.lstrip("• ").strip() for o in objectives]
        first = objectives[0]
        result.requirements.append(ExtractedRequirement(
            d.key, d.label, d.category, vals, f"{len(vals)} objectives", None, None, first.page, first.start,
            objectives[-1].end if objectives[-1].page == first.page else first.end, "\n".join(o.text for o in objectives),
            0.9, "EXTRACTED", False, "rule_based"))

    _finalize(result, doc)
    return result


def _finalize(result: ExtractionResult, doc: ParsedDocument) -> None:
    """Classify sites, add MISSING records for absent mandatory fields, dedupe."""
    seen: dict[tuple, ExtractedRequirement] = {}
    for r in result.requirements:
        k = (r.site, r.req_key)
        if k not in seen or (seen[k].status == "MISSING" and r.status != "MISSING"):
            seen[k] = r
    result.requirements = list(seen.values())
    by_site = result.by_site()
    project = by_site.get(None, {})

    for key in REQUIRED_PROJECT:
        if key not in project:
            spec = SPEC_BY_KEY[key]
            result.requirements.append(_missing(spec, None, result.method))

    for s in result.sites:
        fields = by_site.get(s["name"], {})
        s["site_type"] = "public" if "min_ports" in fields and "fleet_size" not in fields else "depot"
        required = REQUIRED_PUBLIC if s["site_type"] == "public" else REQUIRED_DEPOT
        for key in required:
            if key not in fields:
                spec = SPEC_BY_KEY.get(key) or DERIVED_SPECS[key]
                result.requirements.append(_missing(spec, s["name"], result.method))
        loc = fields.get("location")
        s["location"] = loc.value if loc else None

    if not result.sites:
        result.warnings.append("No deployment sites were identified in the document.")


def _missing(spec: FieldSpec, site: str | None, method: str) -> ExtractedRequirement:
    return ExtractedRequirement(
        spec.key, spec.label, spec.category, None, None, spec.unit, site, None, None, None, None, 0.9, "MISSING",
        spec.mandatory, method, CLARIFICATIONS.get(spec.key, f"Please provide: {spec.label.lower()}."),
        "Not stated anywhere in the document.",
    )


# ----------------------------------------------------------------------------- LLM
LLM_SYSTEM = """You extract structured requirements from EV charging RFP documents.
Return ONLY JSON: {"project": {<key>: {"value": <string|null>, "quote": <verbatim text from document|null>}},
"sites": [{"name": <site name>, "sequence": <int>, "fields": {<key>: {"value": ..., "quote": ...}}}]}.
Rules: copy "quote" verbatim from the document (the full line containing the value). If a value is not stated,
set value null and quote to the sentence saying it is unavailable (or null). Never guess or infer numbers."""


def extract_with_llm(doc: ParsedDocument, llm: LLMClient) -> ExtractionResult:
    keys_project = [f.key for f in FIELDS if f.scope in ("project", "both")]
    keys_site = [f.key for f in FIELDS if f.scope in ("site", "both")]
    user = (
        f"Project keys: {keys_project}\nSite keys: {keys_site}\n"
        "temperature_range value format: '<min>°C to <max>°C'.\n\nDOCUMENT:\n"
        + "\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in doc.pages)
    )
    data = llm.complete_json("requirement_extraction", LLM_SYSTEM, user, max_tokens=12000)
    result = ExtractionResult(method="llm")
    lines = logical_lines(doc)

    def locate(quote: str | None) -> LogicalLine | None:
        if not quote:
            return None
        q = re.sub(r"\s+", " ", quote).strip().lower()
        for ln in lines:
            if q[:60] and q[:60] in ln.text.lower():
                return ln
        return None

    def ingest(key: str, payload: dict, site: str | None):
        spec = SPEC_BY_KEY.get(key)
        if not spec or not isinstance(payload, dict):
            return
        raw = str(payload.get("value")) if payload.get("value") is not None else ""
        line = locate(payload.get("quote"))
        value, note = parse_value(spec.kind, raw) if raw else (None, None)
        if line is None:
            line = LogicalLine(page=None, start=None, end=None, text=payload.get("quote") or "")  # type: ignore[arg-type]
        elif value is None and ":" in line.text:
            # The model's value didn't normalise (e.g. "2.0.1" or "true"); re-parse the verified source line instead.
            value, note = parse_value(spec.kind, line.text.split(":", 1)[1])
        if value is None:
            if line.page is None:
                # Model returned null with no verifiable statement in the document: the field simply doesn't apply.
                # Required-but-absent fields are added as MISSING by _finalize().
                return
            result.requirements.append(ExtractedRequirement(
                key, spec.label, spec.category, None, None, spec.unit, site, line.page, line.start, line.end,
                line.text or None, 0.8, "MISSING", spec.mandatory, "llm",
                CLARIFICATIONS.get(key, f"Please provide: {spec.label.lower()}.")))
            return
        verified = line.page is not None
        conf, status = (0.9, "EXTRACTED") if verified else (0.45, "AMBIGUOUS")
        if verified and HEDGES.search(line.text.split(":", 1)[-1]):  # hedge words in the value, not the label
            conf, status = 0.6, "AMBIGUOUS"
        if not verified:
            note = "LLM source quote could not be verified against the document text."
        if spec.kind == "temp_range":
            for k, v in (("temp_min_c", value["min"]), ("temp_max_c", value["max"])):
                d = DERIVED_SPECS[k]
                result.requirements.append(ExtractedRequirement(k, d.label, d.category, v, display(v, "°C"), "°C", site,
                                                                line.page, line.start, line.end, line.text, conf, status, True, "llm", None, note))
            return
        result.requirements.append(ExtractedRequirement(key, spec.label, spec.category, value, display(value, spec.unit), spec.unit,
                                                        site, line.page, line.start, line.end, line.text, conf, status,
                                                        spec.mandatory, "llm", None, note))
        if spec.kind == "vehicle":
            bat = re.search(r"(\d+(?:\.\d+)?)\s*kWh", raw)
            if bat:
                d = DERIVED_SPECS["battery_capacity_kwh"]
                v = _clean_int(float(bat.group(1)))
                result.requirements.append(ExtractedRequirement(d.key, d.label, d.category, v, display(v, "kWh"), "kWh", site,
                                                                line.page, line.start, line.end, line.text, conf, status, False, "llm"))

    for key, payload in (data.get("project") or {}).items():
        ingest(key, payload, None)
    for i, s in enumerate(data.get("sites") or []):
        name = str(s.get("name") or f"Site {i + 1}").strip()
        result.sites.append({"name": name, "sequence": int(s.get("sequence") or i + 1)})
        for key, payload in (s.get("fields") or {}).items():
            ingest(key, payload, name)
    _finalize(result, doc)
    return result


def extract_requirements(doc: ParsedDocument, llm: LLMClient) -> ExtractionResult:
    if llm.is_live:
        try:
            return extract_with_llm(doc, llm)
        except (LLMUnavailable, ValueError, KeyError, TypeError) as exc:
            res = extract_rule_based(doc)
            res.warnings.append(f"LLM extraction failed ({exc}); deterministic rule-based extraction used instead.")
            return res
    return extract_rule_based(doc)
