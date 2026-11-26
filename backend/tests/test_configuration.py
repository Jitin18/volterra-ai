"""Configuration engine and charging-schedule simulation."""
from __future__ import annotations

from app.evaluation.runner import _base_site, _sample_site_models
from app.services.charging_sim import depot_sessions, simulate
from app.services.configuration_engine import eligibility, generate


def test_energy_demand_arithmetic():
    m = _base_site(fleet_size=50, daily_energy_kwh=80)
    assert m.energy_demand_kwh == 4000  # 50 × 80 kWh
    assert abs(4000 / 10 - 400) < 1e-9  # ~400 kW average over a 10 h window before losses


def test_insufficient_charging_window_is_infeasible():
    sessions = depot_sessions(20, 150, "22:00-23:00", "03:00-03:30", 150)
    sim = simulate(sessions, n_chargers=2, connectors_per_charger=2, charger_kw=50, per_connector_kw=50, efficiency=0.95,
                   site_cap_kw=None, rotation_allowed=True)
    assert not sim.feasible and sim.completed < 20


def test_load_management_caps_grid_import():
    sessions = depot_sessions(20, 100, "18:00-19:00", "05:00-06:00", 150)
    sim = simulate(sessions, 10, 2, 180, 180, 0.95, site_cap_kw=500, rotation_allowed=False)
    assert sim.peak_grid_kw <= 500.01
    assert sim.feasible


def test_options_satisfy_hard_constraints_for_all_sample_sites(products):
    plist = list(products.values())
    for m in _sample_site_models():
        out = generate(m, plist)
        assert 1 <= len(out["options"]) <= 3
        for o in out["options"]:
            assert o["num_connectors"] >= m.required_connectors
            assert m.parking_bays is None or o["num_connectors"] <= m.parking_bays
            if m.grid_capacity_kw:
                assert o["peak_grid_load_kw"] <= m.grid_capacity_kw + 0.5


def test_incompatible_connector_products_excluded(products):
    m = _base_site(connector_types=["CHAdeMO", "NACS"])  # no catalog charger offers both
    eligible, excluded = eligibility(m, list(products.values()))
    assert eligible == []
    assert all(any("Connector" in r for r in e["reasons"]) for e in excluded)


def test_no_rotation_requires_connector_per_vehicle(products):
    m = _base_site(fleet_size=12, min_simultaneous=4, rotation_allowed=False, parking_bays=20)
    for o in generate(m, list(products.values()))["options"]:
        assert o["num_connectors"] >= 12


def test_missing_grid_capacity_marks_options_provisional(products):
    m = _base_site(grid_capacity_kw=None, provisional=True, assumptions=["Grid capacity unknown"])
    opts = generate(m, list(products.values()))["options"]
    assert opts and all(o["feasibility_status"] in ("PROVISIONAL", "INFEASIBLE") for o in opts)
