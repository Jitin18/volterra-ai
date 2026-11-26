"""Builds the normalised per-site engineering model from approved requirements + blueprint.

All assumptions applied when information is missing are recorded explicitly; any assumption that
affects sizing marks the site model (and every configuration derived from it) as provisional.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

ASSUMPTIONS = {
    "default_daily_energy_fraction": 0.7,  # of battery capacity when daily energy is missing
    "default_charging_window": ("19:00-21:00", "05:00-06:30"),
    "public_peak_window_start": "16:00",
    "public_peak_window_hours": 2,
    "public_vehicle_max_dc_kw": 150.0,
    "default_vehicle_max_ac_kw": 11.0,
    "default_vehicle_max_dc_kw": 100.0,
    "default_supply_voltage_v": 480,
}


@dataclass
class SiteModel:
    site_id: str
    name: str
    site_type: str
    location: str | None = None
    fleet_size: int | None = None
    daily_energy_kwh: float | None = None
    battery_kwh: float | None = None
    vehicle_max_ac_kw: float | None = None
    vehicle_max_dc_kw: float | None = None
    arrival_window: str | None = None
    departure_window: str | None = None
    charging_window_hours: float | None = None
    grid_capacity_kw: float | None = None
    grid_capacity_source: str = "unknown"  # rfp | rfp_ambiguous | blueprint | blueprint_unverified | unknown
    grid_verified: bool = False
    parking_bays: int | None = None
    min_simultaneous: int | None = None
    rotation_allowed: bool = True
    connector_types: list[str] = field(default_factory=list)
    connector_mode: str = "all"  # all | any
    preferred_type: str | None = None
    required_type: str | None = None
    temp_min_c: float | None = None
    temp_max_c: float | None = None
    supply_voltage_v: int | None = None
    min_ports: int | None = None
    min_power_per_port_kw: float | None = None
    peak_hour_sessions: int | None = None
    session_energy_kwh: float | None = None
    dwell_minutes: float | None = None
    # project-level requirements copied for rule evaluation
    ocpp_version: str | None = None
    network_required: list[str] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)
    payment_required: bool = False
    iso15118: str | None = None
    buy_america: bool = False
    warranty_years: int | None = None
    uptime_sla_pct: float | None = None
    delivery_deadline: str | None = None
    award_date: str | None = None
    # blueprint facts
    blueprint_id: str | None = None
    max_footprint_m2: float | None = None
    network_available: list[str] = field(default_factory=list)
    labor_cost_factor: float = 1.0
    distance_to_panel_ft: float | None = None
    transformer_upgrade_required: bool = False
    assumptions: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    provisional: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> SiteModel:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def energy_demand_kwh(self) -> float:
        if self.site_type == "public":
            return float((self.peak_hour_sessions or 0) * ASSUMPTIONS["public_peak_window_hours"] * (self.session_energy_kwh or 0))
        return float((self.fleet_size or 0) * (self.daily_energy_kwh or 0))

    @property
    def required_connectors(self) -> int:
        if self.site_type == "public":
            return int(self.min_ports or 1)
        n = self.min_simultaneous or 1
        if not self.rotation_allowed and self.fleet_size:
            n = max(n, self.fleet_size)
        return int(n)


def _val(reqs: dict, key: str):
    r = reqs.get(key)
    if r is None or r.get("status") == "MISSING":
        return None
    return r.get("value")


def build_site_model(site_id: str, name: str, site_type: str, site_reqs: dict, project_reqs: dict, blueprint: dict | None) -> SiteModel:
    """site_reqs / project_reqs: {req_key: {"value", "status", "source_text"}}."""
    m = SiteModel(site_id=site_id, name=name, site_type=site_type)
    g = lambda k: _val(site_reqs, k)  # noqa: E731
    p = lambda k: _val(project_reqs, k)  # noqa: E731

    m.location = g("location")
    m.fleet_size = g("fleet_size")
    m.daily_energy_kwh = g("daily_energy_kwh")
    m.battery_kwh = g("battery_capacity_kwh")
    m.vehicle_max_ac_kw = g("vehicle_max_ac_kw")
    m.vehicle_max_dc_kw = g("vehicle_max_dc_kw")
    m.arrival_window = g("arrival_window")
    m.departure_window = g("departure_window")
    m.charging_window_hours = g("charging_window_hours")
    m.parking_bays = g("parking_bays")
    m.min_simultaneous = g("min_simultaneous")
    rot = g("vehicle_rotation")
    m.rotation_allowed = True if rot is None else bool(rot)
    m.preferred_type = g("preferred_charger_type")
    m.required_type = g("required_charger_type")
    m.temp_min_c = g("temp_min_c")
    m.temp_max_c = g("temp_max_c")
    m.min_ports = g("min_ports")
    m.min_power_per_port_kw = g("min_power_per_port_kw")
    m.peak_hour_sessions = g("peak_hour_sessions")
    m.session_energy_kwh = g("session_energy_kwh")
    m.dwell_minutes = g("dwell_minutes")

    conn_req = site_reqs.get("connector_types") if g("connector_types") else project_reqs.get("connector_types")
    m.connector_types = list((conn_req or {}).get("value") or [])
    src = (conn_req or {}).get("source_text") or ""
    m.connector_mode = "any" if re.search(r"\bor\b", src, re.I) else "all"
    m.supply_voltage_v = g("supply_voltage_v") or p("supply_voltage_v")
    m.ocpp_version = p("ocpp_version")
    m.network_required = list(p("network_connectivity") or [])
    m.certifications = list(p("certifications") or [])
    m.payment_required = bool(p("payment_integration"))
    m.iso15118 = p("iso15118")
    m.buy_america = bool(p("buy_america"))
    m.warranty_years = p("warranty_years")
    m.uptime_sla_pct = p("uptime_sla_pct")
    m.delivery_deadline = p("delivery_deadline")
    m.award_date = p("award_date") or p("issue_date")

    sizing_assumption = False
    # Grid capacity: RFP value first; reconcile with blueprint; never invent.
    rfp_grid = site_reqs.get("grid_capacity_kw") or {}
    if g("grid_capacity_kw") is not None:
        m.grid_capacity_kw = float(g("grid_capacity_kw"))
        m.grid_capacity_source = "rfp_ambiguous" if rfp_grid.get("status") == "AMBIGUOUS" else "rfp"
        status = rfp_grid.get("status")
        # Human-edited/confirmed values count as verified; extracted values need a corroborating
        # verified blueprint (or no blueprint at all); ambiguous values are never verified.
        m.grid_verified = status in ("EDITED", "CONFIRMED") or (
            status == "EXTRACTED" and (not blueprint or bool(blueprint.get("grid_capacity_verified")))
        )
        if blueprint and blueprint.get("grid_capacity_kw") is not None:
            bp = float(blueprint["grid_capacity_kw"])
            if abs(bp - m.grid_capacity_kw) > 0.5:
                m.conflicts.append(f"RFP states {m.grid_capacity_kw:g} kW but blueprint records {bp:g} kW; the lower value is used.")
                m.grid_capacity_kw = min(bp, m.grid_capacity_kw)
                m.grid_verified = False
    elif blueprint and blueprint.get("grid_capacity_kw") is not None:
        m.grid_capacity_kw = float(blueprint["grid_capacity_kw"])
        m.grid_verified = bool(blueprint.get("grid_capacity_verified"))
        m.grid_capacity_source = "blueprint" if m.grid_verified else "blueprint_unverified"
        m.assumptions.append(
            f"Grid capacity not stated in RFP; using blueprint record of {m.grid_capacity_kw:g} kW "
            f"({blueprint.get('grid_capacity_source', 'blueprint')}). Requires customer confirmation."
        )
        sizing_assumption = True
    else:
        m.assumptions.append("Grid capacity unknown (not in RFP or blueprint). Configurations are sized without a grid limit and are provisional.")
        sizing_assumption = True

    if blueprint:
        m.blueprint_id = blueprint.get("id")
        m.max_footprint_m2 = blueprint.get("max_charger_footprint_m2")
        m.network_available = list(blueprint.get("network_availability") or [])
        m.labor_cost_factor = float(blueprint.get("labor_cost_factor") or 1)
        m.distance_to_panel_ft = blueprint.get("distance_to_panel_ft")
        m.transformer_upgrade_required = bool(blueprint.get("transformer_upgrade_required"))
        if m.parking_bays is None and blueprint.get("parking_bays"):
            m.parking_bays = int(blueprint["parking_bays"])
            m.assumptions.append(f"Parking bays taken from blueprint ({m.parking_bays}).")
        elif blueprint.get("parking_bays") and m.parking_bays and blueprint["parking_bays"] < m.parking_bays:
            m.conflicts.append(f"RFP states {m.parking_bays} bays but blueprint shows {blueprint['parking_bays']}; blueprint value used.")
            m.parking_bays = int(blueprint["parking_bays"])
        env = blueprint.get("environmental") or {}
        if m.temp_min_c is None and env.get("temp_min_c") is not None:
            m.temp_min_c = env["temp_min_c"]
            m.assumptions.append(f"Minimum ambient temperature from blueprint ({m.temp_min_c} °C).")
        if m.temp_max_c is None and env.get("temp_max_c") is not None:
            m.temp_max_c = env["temp_max_c"]
            m.assumptions.append(f"Maximum ambient temperature from blueprint ({m.temp_max_c} °C).")
        if m.supply_voltage_v is None and blueprint.get("supported_voltage_v"):
            m.supply_voltage_v = blueprint["supported_voltage_v"]
            m.assumptions.append(f"Supply voltage from blueprint ({m.supply_voltage_v} V).")

    if m.supply_voltage_v is None:
        m.supply_voltage_v = ASSUMPTIONS["default_supply_voltage_v"]
        m.assumptions.append(f"Supply voltage assumed {m.supply_voltage_v} V three-phase.")

    if site_type == "depot":
        if m.daily_energy_kwh is None:
            if m.battery_kwh:
                m.daily_energy_kwh = round(m.battery_kwh * ASSUMPTIONS["default_daily_energy_fraction"], 1)
                m.assumptions.append(f"Daily energy assumed at 70% of battery capacity ({m.daily_energy_kwh:g} kWh).")
            else:
                m.assumptions.append("Daily energy per vehicle unknown; cannot size energy delivery.")
            sizing_assumption = True
        if not m.arrival_window or not m.departure_window:
            a, d = ASSUMPTIONS["default_charging_window"]
            m.arrival_window = m.arrival_window or a
            m.departure_window = m.departure_window or d
            m.assumptions.append(f"Charging window assumed: arrivals {m.arrival_window}, departures {m.departure_window}.")
            sizing_assumption = True
        if m.vehicle_max_dc_kw is None:
            m.vehicle_max_dc_kw = ASSUMPTIONS["default_vehicle_max_dc_kw"]
            m.assumptions.append(f"Vehicle DC acceptance assumed {m.vehicle_max_dc_kw:g} kW.")
        if m.vehicle_max_ac_kw is None:
            m.vehicle_max_ac_kw = ASSUMPTIONS["default_vehicle_max_ac_kw"]
            m.assumptions.append(f"Vehicle AC onboard-charger rate assumed {m.vehicle_max_ac_kw:g} kW.")
    else:
        m.vehicle_max_dc_kw = m.vehicle_max_dc_kw or ASSUMPTIONS["public_vehicle_max_dc_kw"]
        m.vehicle_max_ac_kw = m.vehicle_max_ac_kw or ASSUMPTIONS["default_vehicle_max_ac_kw"]
        m.assumptions.append(
            f"Public-site demand modelled over a {ASSUMPTIONS['public_peak_window_hours']}-hour peak starting "
            f"{ASSUMPTIONS['public_peak_window_start']}; design vehicle DC acceptance {m.vehicle_max_dc_kw:g} kW."
        )
    m.provisional = sizing_assumption
    return m
