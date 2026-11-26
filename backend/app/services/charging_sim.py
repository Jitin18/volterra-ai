"""Discrete-time charging schedule simulation (deterministic).

Models individual vehicles (or public sessions) with arrival/departure times and energy needs,
a set of chargers with shared power across connectors, per-connector limits, vehicle acceptance
limits, and an optional site import cap enforced by load management (water-filling allocation).

Documented simplifications:
* Arrivals/departures are spread uniformly across their windows; departure order is a fixed
  deterministic permutation (not correlated with arrival order).
* When rotation is permitted, a completed vehicle is unplugged and the next queued vehicle is
  connected within one time step. When not permitted, vehicles occupy a connector until departure.
* Charger conversion efficiency is applied to grid-side power. Battery taper is not modelled.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

STEP_MIN = 5
TOL = 0.995  # a vehicle is "complete" at >= 99.5% of its required energy


def hhmm_to_min(s: str) -> int:
    """Minutes after 12:00 on day 0 (so overnight windows are monotonic)."""
    h, m = (int(x) for x in s.split(":"))
    t = h * 60 + m - 720
    return t + 1440 if t < 0 else t


def min_to_hhmm(t: float) -> str:
    total = int(round(t)) + 720
    return f"{(total // 60) % 24:02d}:{total % 60:02d}"


@dataclass
class Session:
    id: int
    arrival: int
    departure: int
    energy_kwh: float
    max_kw: float


@dataclass
class SimResult:
    vehicles: int
    completed: int
    completion_pct: float
    energy_required_kwh: float
    energy_delivered_kwh: float
    grid_energy_kwh: float
    peak_grid_kw: float
    avg_grid_kw: float
    fleet_ready: str | None
    min_margin_min: float | None
    connector_utilization_pct: float
    max_queue: int
    feasible: bool
    load_profile: list[dict] = field(default_factory=list)
    shortfall_vehicles: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def depot_sessions(fleet: int, energy: float, arrival_window: str, departure_window: str, max_kw: float) -> list[Session]:
    a0, a1 = (hhmm_to_min(x) for x in arrival_window.split("-"))
    d0, d1 = (hhmm_to_min(x) for x in departure_window.split("-"))
    if d0 <= a1:  # same-day departure windows (e.g. day shift) — shift a day
        d0, d1 = d0 + 1440, d1 + 1440
    out = []
    for i in range(fleet):
        frac = i / max(fleet - 1, 1)
        arr = a0 + (a1 - a0) * frac
        j = (i * 7 + 3) % fleet  # deterministic permutation for departure order
        dep = d0 + (d1 - d0) * (j / max(fleet - 1, 1))
        out.append(Session(i, int(arr // STEP_MIN * STEP_MIN), int(dep // STEP_MIN * STEP_MIN), energy, max_kw))
    return out


def public_sessions(per_hour: int, hours: int, start: str, energy: float, dwell_min: float, max_kw: float) -> list[Session]:
    n = per_hour * hours
    t0 = hhmm_to_min(start)
    span = hours * 60
    out = []
    for i in range(n):
        arr = t0 + span * i / max(n, 1)
        arr = int(arr // STEP_MIN * STEP_MIN)
        out.append(Session(i, arr, arr + int(math.ceil(dwell_min / STEP_MIN) * STEP_MIN), energy, max_kw))
    return out


def _water_fill(cap: float, demands: list[float]) -> list[float]:
    """Max-min fair allocation of ``cap`` across ``demands``."""
    alloc = [0.0] * len(demands)
    remaining = cap
    active = [i for i, d in enumerate(demands) if d > 1e-9]
    while active and remaining > 1e-9:
        share = remaining / len(active)
        nxt = []
        for i in active:
            need = demands[i] - alloc[i]
            give = min(share, need)
            alloc[i] += give
            remaining -= give
            if demands[i] - alloc[i] > 1e-9:
                nxt.append(i)
        if len(nxt) == len(active):
            break
        active = nxt
    return alloc


def simulate(
    sessions: list[Session],
    n_chargers: int,
    connectors_per_charger: int,
    charger_kw: float,
    per_connector_kw: float,
    efficiency: float,
    site_cap_kw: float | None,
    rotation_allowed: bool,
    public: bool = False,
) -> SimResult:
    n_conn = n_chargers * connectors_per_charger
    if not sessions or n_conn == 0:
        return SimResult(len(sessions), 0, 0.0, 0, 0, 0, 0, 0, None, None, 0, 0, False)
    t_start = min(s.arrival for s in sessions)
    t_end = max(s.departure for s in sessions)
    dt_h = STEP_MIN / 60
    remaining = {s.id: s.energy_kwh for s in sessions}
    done_at: dict[int, int] = {}
    plugged: list[int | None] = [None] * n_conn
    queue: list[int] = []
    by_id = {s.id: s for s in sessions}
    arrivals: dict[int, list[int]] = {}
    for s in sessions:
        arrivals.setdefault(s.arrival, []).append(s.id)
    peak = 0.0
    grid_energy = 0.0
    busy_steps = 0
    max_queue = 0
    profile: list[dict] = []
    steps = 0

    t = t_start
    while t < t_end:
        steps += 1
        queue.extend(arrivals.get(t, []))
        # departures / unplugging
        for c, vid in enumerate(plugged):
            if vid is None:
                continue
            s = by_id[vid]
            if t >= s.departure or (rotation_allowed and vid in done_at):
                plugged[c] = None
        queue = [v for v in queue if by_id[v].departure > t and v not in done_at]
        for c in range(n_conn):
            if plugged[c] is None and queue:
                plugged[c] = queue.pop(0)
        max_queue = max(max_queue, len(queue))

        demand = [0.0] * n_conn
        for c, vid in enumerate(plugged):
            if vid is not None and remaining[vid] > 1e-6:
                s = by_id[vid]
                demand[c] = min(s.max_kw, per_connector_kw, remaining[vid] / dt_h)
        # charger-level power sharing
        alloc = [0.0] * n_conn
        for ch in range(n_chargers):
            idx = list(range(ch * connectors_per_charger, (ch + 1) * connectors_per_charger))
            sub = _water_fill(charger_kw, [demand[i] for i in idx])
            for i, a in zip(idx, sub):
                alloc[i] = a
        # site-level load management cap (grid side)
        total_grid = sum(alloc) / efficiency
        if site_cap_kw is not None and total_grid > site_cap_kw:
            alloc = _water_fill(site_cap_kw * efficiency, alloc)
            total_grid = sum(alloc) / efficiency
        for c, vid in enumerate(plugged):
            if vid is None:
                continue
            busy_steps += 1 if alloc[c] > 0 else 0
            remaining[vid] -= alloc[c] * dt_h
            if remaining[vid] <= by_id[vid].energy_kwh * (1 - TOL) and vid not in done_at:
                done_at[vid] = t + STEP_MIN
        peak = max(peak, total_grid)
        grid_energy += total_grid * dt_h
        if (t - t_start) % 30 == 0:
            profile.append({"t": min_to_hhmm(t), "kw": round(total_grid, 1), "plugged": sum(1 for p in plugged if p is not None), "queued": len(queue)})
        t += STEP_MIN

    required = sum(s.energy_kwh for s in sessions)
    delivered = sum(s.energy_kwh - max(remaining[s.id], 0) for s in sessions)
    completed = len(done_at)
    margins = [by_id[v].departure - done_at[v] for v in done_at]
    all_done = completed == len(sessions)
    pct = completed / len(sessions) * 100
    feasible = pct >= 95.0 if public else all_done
    return SimResult(
        vehicles=len(sessions),
        completed=completed,
        completion_pct=round(pct, 1),
        energy_required_kwh=round(required, 1),
        energy_delivered_kwh=round(delivered, 1),
        grid_energy_kwh=round(grid_energy, 1),
        peak_grid_kw=round(peak, 1),
        avg_grid_kw=round(grid_energy / max(steps * dt_h, 1e-9), 1),
        fleet_ready=min_to_hhmm(max(done_at.values())) if all_done and done_at else None,
        min_margin_min=(min(margins) if all_done and margins else None),
        connector_utilization_pct=round(busy_steps / max(steps * n_conn, 1) * 100, 1),
        max_queue=max_queue,
        feasible=feasible,
        load_profile=profile,
        shortfall_vehicles=[s.id for s in sessions if s.id not in done_at][:20],
    )
