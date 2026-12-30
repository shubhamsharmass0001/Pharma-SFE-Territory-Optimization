"""Constrained territory & HCP-to-rep optimizer (Greedy, K-Means benchmark, OR-Tools CP-SAT).

Key guarantees:
- Binary HCP-to-rep assignments for eligible active pairs only.
- Respects locked relationships strictly (never quietly relaxes locks or eligibility).
- Uses integer minutes and scaled opportunity units for CP-SAT.
- First solves with FULL COVERAGE. On infeasibility, diagnoses conflicting constraints /
  capacity shortfalls and offers a separately labelled min-unserved-demand fallback.
- Provides an independent post-solve feasibility verifier decoupled from the solver.
"""

from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import OPTIMIZER_PRESETS, PlanningConfig
from .metrics import estimate_hcp_travel_hours
from .model import PlanningDataset, capacity_on, get_active_assignments_on


def verify_assignment_feasibility(
    assignments: pd.DataFrame,
    rep_capacity: pd.DataFrame,
    hcps: pd.DataFrame,
    reps: pd.DataFrame,
    locked_owners: Dict[Tuple[str, str], str],
    config: PlanningConfig,
    require_full_coverage: bool = True,
) -> Dict[str, Any]:
    """Independently verify every recommended assignment against hard constraints."""
    violations: List[str] = []

    active_reps = set(
        rep_capacity[
            rep_capacity["is_active"].fillna(True).astype(bool)
            & (rep_capacity["available_field_hours"] > 0)
        ]["rep_id"]
    )
    rep_team = rep_capacity.set_index("rep_id")["team_id"].to_dict()
    rep_cap = rep_capacity.set_index("rep_id")["available_field_hours"].to_dict()
    rep_xy = reps.set_index("rep_id")[["home_x_km", "home_y_km"]].to_dict("index")
    hcp_info = hcps.set_index("hcp_id")[
        ["x_km", "y_km", "planned_visits_qtr", "planned_service_hours_qtr", "r_tier"]
    ].to_dict("index")

    # 1. Exactly one primary owner per assigned HCP-team pair
    dups = assignments[assignments.duplicated(subset=["hcp_id", "team_id"], keep=False)]
    if not dups.empty:
        violations.append(f"Duplicate primary owners for {dups['hcp_id'].nunique()} HCP-team pairs")

    eligible = hcps[hcps["is_eligible"].fillna(True)] if "is_eligible" in hcps else hcps
    missing = set(eligible.hcp_id) - set(assignments.hcp_id)
    if missing:
        violations.append(f"Missing active assignment records for {len(missing)} providers")
    missing_locks = set(locked_owners) - set(zip(assignments.hcp_id, assignments.team_id))
    if missing_locks:
        violations.append(f"Missing {len(missing_locks)} locked provider-team pairs")

    # 2. Check active rep, team eligibility, and locked owners
    rep_wl: Dict[str, float] = {r: 0.0 for r in active_reps}
    rep_travel: Dict[str, float] = {r: 0.0 for r in active_reps}
    unserved_count = 0

    for _, row in assignments.iterrows():
        hid = row["hcp_id"]
        tid = row["team_id"]
        rid = str(row["rep_id"]) if pd.notna(row["rep_id"]) else ""
        if rid == "" or rid == "UNASSIGNED":
            unserved_count += 1
            if (hid, tid) in locked_owners:
                violations.append(f"Locked pair ({hid}, {tid}) left unassigned")
            continue
        if rid not in active_reps:
            violations.append(f"HCP {hid} assigned to inactive/zero-capacity rep {rid}")
            continue
        if rep_team.get(rid) != tid:
            violations.append(f"Team mismatch: HCP {hid} ({tid}) assigned to rep {rid} ({rep_team.get(rid)})")
        if (hid, tid) in locked_owners and locked_owners[(hid, tid)] != rid:
            violations.append(
                f"Locked owner violated for ({hid}, {tid}): expected {locked_owners[(hid, tid)]}, got {rid}"
            )
        h = hcp_info.get(hid)
        r = rep_xy.get(rid)
        if h and r:
            svc = float(h["planned_service_hours_qtr"])
            trv = estimate_hcp_travel_hours(
                float(h["x_km"]), float(h["y_km"]),
                float(r["home_x_km"]), float(r["home_y_km"]),
                float(h["planned_visits_qtr"]), config,
            )
            rep_wl[rid] = rep_wl.get(rid, 0.0) + svc + trv
            rep_travel[rid] = rep_travel.get(rid, 0.0) + trv

    if require_full_coverage and unserved_count > 0:
        violations.append(f"Full coverage required, but {unserved_count} HCP-team pairs unassigned")

    # 3. Capacity upper bound check
    over_cap_reps = []
    for rid, wl in rep_wl.items():
        cap = float(rep_cap.get(rid, 0.0))
        limit = cap * config.max_utilization_limit
        if wl > limit + 1e-3:
            over_cap_reps.append(rid)
    if over_cap_reps:
        violations.append(
            f"Capacity limit ({config.max_utilization_limit*100:.0f}%) exceeded by {len(over_cap_reps)} reps: {over_cap_reps[:5]}"
        )

    return {
        "feasible": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "unserved_pairs": unserved_count,
        "over_capacity_reps": over_cap_reps,
    }


def _apply_assignment_solution(
    dataset: PlanningDataset,
    scenario_id: str,
    team_id: str,
    solution_map: Dict[str, str],  # hcp_id -> rep_id (or "UNASSIGNED")
    effective_date: str,
    reason_code: str,
) -> None:
    """Write optimized assignment ledger rows cleanly using half-open [effective_from, effective_to)."""
    eff_ts = pd.Timestamp(effective_date)
    asgn = dataset.fact_assignments.copy()
    new_rows = []
    asgn["effective_to"] = asgn["effective_to"].astype("object")

    for idx, row in asgn[(asgn["scenario_id"] == scenario_id) & (asgn["team_id"] == team_id)].iterrows():
        hid = row["hcp_id"]
        if hid not in solution_map:
            continue
        st = pd.Timestamp(row["effective_from"])
        en = pd.Timestamp("2200-12-31") if pd.isna(row["effective_to"]) else pd.Timestamp(row["effective_to"])
        if not (st <= eff_ts < en):
            continue
        new_rep = solution_map[hid]
        if str(row["rep_id"]) == str(new_rep):
            continue
        # Changing an owner does not redraw the provider's territory.
        new_terr = row["territory_id"]
        is_forced = str(row["rep_id"]) in ("", "UNASSIGNED") or bool(row.get("is_forced", False))
        if st == eff_ts:
            asgn.loc[idx, "rep_id"] = new_rep
            asgn.loc[idx, "territory_id"] = new_terr
            asgn.loc[idx, "change_reason"] = reason_code
            asgn.loc[idx, "is_forced"] = is_forced
        else:
            asgn.loc[idx, "effective_to"] = eff_ts.strftime("%Y-%m-%d")
            new_rows.append(
                {
                    "assignment_id": f"{row['assignment_id']}_OPT_{effective_date}",
                    "scenario_id": scenario_id,
                    "hcp_id": hid,
                    "team_id": team_id,
                    "rep_id": new_rep,
                    "territory_id": new_terr,
                    "effective_from": eff_ts.strftime("%Y-%m-%d"),
                    "effective_to": row["effective_to"],
                    "is_primary": True,
                    "is_locked": bool(row.get("is_locked", False)),
                    "change_reason": reason_code,
                    "is_forced": is_forced,
                    "last_contact_date": row.get("last_contact_date", ""),
                }
            )
    if new_rows:
        asgn = pd.concat([asgn, pd.DataFrame(new_rows)], ignore_index=True)
    dataset.fact_assignments = asgn


def run_kmeans_benchmark(
    dataset: PlanningDataset,
    scenario_id: str,
    team_id: str,
    seed: int = 42,
    effective_date: str = "2025-01-01",
) -> Dict[str, Any]:
    """Geographic K-Means clustering benchmark (shows why clusters alone cannot enforce capacity)."""
    from sklearn.cluster import KMeans

    capacity = capacity_on(dataset, scenario_id, effective_date)
    cap = capacity[
        (capacity.team_id == team_id) & capacity.is_active.fillna(True)
        & (capacity.available_field_hours > 0)
    ].sort_values("rep_id").reset_index(drop=True)
    active = get_active_assignments_on(dataset.fact_assignments, effective_date, scenario_id)
    asgn = active[active.team_id == team_id].sort_values("hcp_id").reset_index(drop=True)
    if cap.empty or asgn.empty:
        return {"status": "SKIPPED", "reason": "No active reps or HCPs", "cluster_sizes": []}

    hcps = dataset.dim_hcps[dataset.dim_hcps["hcp_id"].isin(asgn["hcp_id"])].copy()
    if not {"x_km", "y_km"}.issubset(hcps.columns) or hcps[["x_km", "y_km"]].isna().any().any():
        return {"status": "SKIPPED_NO_COORDS", "reason": "Missing coordinates; fallback without coords preserved"}

    k = min(len(cap), len(hcps))
    coords = hcps[["x_km", "y_km"]].to_numpy(dtype=float)
    km = KMeans(n_clusters=k, random_state=seed, n_init=10)
    labels = km.fit_predict(coords)
    counts = pd.Series(labels).value_counts().sort_index()
    return {
        "status": "BENCHMARK_ONLY",
        "team_id": team_id,
        "k_clusters": int(k),
        "seed": seed,
        "cluster_size_min": int(counts.min()),
        "cluster_size_max": int(counts.max()),
        "cluster_size_mean": round(float(counts.mean()), 2),
        "inertia": round(float(km.inertia_), 2),
        "note": "K-Means groups HCPs geographically without enforcing rep capacity, locks, or eligibility.",
    }


def optimize_team_greedy(
    dataset: PlanningDataset,
    scenario_id: str,
    team_id: str,
    config: PlanningConfig,
    effective_date: str = "2025-01-01",
) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """Simple nearest-eligible / greedy capacity baseline under the same staffing shock."""
    capacity = capacity_on(dataset, scenario_id, effective_date)
    cap = capacity[
        (capacity.team_id == team_id) & capacity.is_active.fillna(True)
        & (capacity.available_field_hours > 0)
    ].sort_values("rep_id").reset_index(drop=True)
    active = get_active_assignments_on(dataset.fact_assignments, effective_date, scenario_id)
    asgn = active[active.team_id == team_id].sort_values("hcp_id").reset_index(drop=True)
    if asgn.empty:
        return {}, {"status": "EMPTY_TEAM", "unserved": 0}
    if cap.empty:
        return dict.fromkeys(asgn.hcp_id, "UNASSIGNED"), {"status": "NO_CAPACITY", "unserved": len(asgn)}

    reps = dataset.dim_reps.set_index("rep_id")
    hcps = dataset.dim_hcps.set_index("hcp_id")
    rep_ids = cap["rep_id"].tolist()
    rep_cap = cap.set_index("rep_id")["available_field_hours"].to_dict()
    rep_load = {r: 0.0 for r in rep_ids}

    solution: Dict[str, str] = {}
    # Assign locked HCPs first
    for _, row in asgn[asgn["is_locked"].fillna(False)].iterrows():
        hid = row["hcp_id"]
        cur = str(row["rep_id"])
        if cur in rep_load:
            solution[hid] = cur
            h = hcps.loc[hid]
            r = reps.loc[cur]
            trv = estimate_hcp_travel_hours(
                float(h["x_km"]), float(h["y_km"]), float(r["home_x_km"]), float(r["home_y_km"]),
                float(h["planned_visits_qtr"]), config,
            )
            rep_load[cur] += float(h["planned_service_hours_qtr"]) + trv

    # Greedy assign remaining (R4 first, descending service hours)
    rem = asgn[~asgn["hcp_id"].isin(solution.keys())].copy()
    rem["svc"] = rem["hcp_id"].map(hcps["planned_service_hours_qtr"])
    rem["is_r4"] = rem["hcp_id"].map(hcps["r_tier"]) == "R4"
    rem = rem.sort_values(["is_r4", "svc", "hcp_id"], ascending=[False, False, True])

    unserved = 0
    for _, row in rem.iterrows():
        hid = row["hcp_id"]
        h = hcps.loc[hid]
        best_r = None
        best_score = float("inf")
        for rid in rep_ids:
            r = reps.loc[rid]
            trv = estimate_hcp_travel_hours(
                float(h["x_km"]), float(h["y_km"]), float(r["home_x_km"]), float(r["home_y_km"]),
                float(h["planned_visits_qtr"]), config,
            )
            add_h = float(h["planned_service_hours_qtr"]) + trv
            if rep_load[rid] + add_h <= rep_cap[rid] * config.max_utilization_limit:
                # Balance-aware nearest-eligible score
                util_after = (rep_load[rid] + add_h) / rep_cap[rid]
                score = util_after * 100.0 + trv * 2.0
                if score < best_score:
                    best_score = score
                    best_r = rid
        if best_r is None:
            solution[hid] = "UNASSIGNED"
            unserved += 1
        else:
            r = reps.loc[best_r]
            trv = estimate_hcp_travel_hours(
                float(h["x_km"]), float(h["y_km"]), float(r["home_x_km"]), float(r["home_y_km"]),
                float(h["planned_visits_qtr"]), config,
            )
            rep_load[best_r] += float(h["planned_service_hours_qtr"]) + trv
            solution[hid] = best_r

    return solution, {
        "method": "GREEDY_CAPACITY",
        "team_id": team_id,
        "status": "FEASIBLE" if unserved == 0 else "PARTIAL_UNSERVED",
        "unserved": unserved,
        "assigned": len(solution) - unserved,
    }


def optimize_team_cpsat(
    dataset: PlanningDataset,
    scenario_id: str,
    team_id: str,
    config: PlanningConfig,
    preset: str = "balanced",
    allow_unserved_fallback: bool = False,
    custom_weights: Optional[Dict[str, float]] = None,
    effective_date: str = "2025-01-01",
    baseline_owner_map: Optional[Dict[Tuple[str, str], str]] = None,
) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """Solve binary HCP-to-rep assignment for one team using OR-Tools CP-SAT."""
    from ortools.sat.python import cp_model

    weights = dict(OPTIMIZER_PRESETS.get(preset, OPTIMIZER_PRESETS["balanced"]))
    if custom_weights:
        weights.update(custom_weights)

    capacity = capacity_on(dataset, scenario_id, effective_date)
    cap = capacity[
        (capacity.team_id == team_id) & capacity.is_active.fillna(True)
        & (capacity.available_field_hours > 0)
    ].sort_values("rep_id").reset_index(drop=True)
    active = get_active_assignments_on(dataset.fact_assignments, effective_date, scenario_id)
    asgn = active[active.team_id == team_id].sort_values("hcp_id").reset_index(drop=True)
    if asgn.empty:
        return {}, {"team_id": team_id, "status": "EMPTY_TEAM", "feasible": True, "unserved": 0}

    if cap.empty:
        return {h: "UNASSIGNED" for h in asgn["hcp_id"]}, {
            "team_id": team_id,
            "status": "INFEASIBLE",
            "feasible": False,
            "reason": f"No active reps with positive capacity in team {team_id}",
            "unserved": len(asgn),
        }

    reps_df = dataset.dim_reps.set_index("rep_id")
    hcps_df = dataset.dim_hcps.set_index("hcp_id")
    rep_ids = cap["rep_id"].tolist()
    hcp_ids = asgn["hcp_id"].tolist()
    n_r = len(rep_ids)
    n_h = len(hcp_ids)

    # Precompute integer minutes (service + travel) & scaled opportunity units
    cap_min = [int(round(float(c) * 60.0)) for c in cap["available_field_hours"]]
    max_cap_min = [int(round(c * config.max_utilization_limit)) for c in cap_min]
    svc_min = [int(round(float(hcps_df.loc[h, "planned_service_hours_qtr"]) * 60.0)) for h in hcp_ids]
    pot_units = [int(round(float(hcps_df.loc[h, "opportunity_score"]) * 10.0)) for h in hcp_ids]
    is_r4 = [str(hcps_df.loc[h, "r_tier"]) == "R4" for h in hcp_ids]

    total_svc = sum(svc_min)
    total_max_cap = sum(max_cap_min)
    if total_svc > total_max_cap and not allow_unserved_fallback:
        return {}, {
            "team_id": team_id,
            "status": "INFEASIBLE",
            "feasible": False,
            "reason": f"Service demand ({total_svc/60.0:.1f} h) exceeds max team capacity ({total_max_cap/60.0:.1f} h)",
            "capacity_shortfall_hours": round((total_svc - total_max_cap) / 60.0, 2),
            "unserved": 0,
        }

    trv_min: List[List[int]] = []
    for i, h in enumerate(hcp_ids):
        h_row = hcps_df.loc[h]
        row_t = []
        for j, r in enumerate(rep_ids):
            r_row = reps_df.loc[r]
            th = estimate_hcp_travel_hours(
                float(h_row["x_km"]), float(h_row["y_km"]),
                float(r_row["home_x_km"]), float(r_row["home_y_km"]),
                float(h_row["planned_visits_qtr"]), config,
            )
            row_t.append(int(round(th * 60.0)))
        trv_min.append(row_t)

    # Previous/baseline owners for lock & move cost
    b_map = baseline_owner_map or {}
    locked_idx_map: Dict[int, int] = {}
    prev_owner_idx: List[Optional[int]] = []
    for i, row in asgn.iterrows():
        hid = row["hcp_id"]
        cur = b_map.get((hid, team_id), str(row["rep_id"]))
        if cur in rep_ids:
            prev_owner_idx.append(rep_ids.index(cur))
            if bool(row.get("is_locked", False)):
                locked_idx_map[i] = rep_ids.index(cur)
        else:
            prev_owner_idx.append(None)

    # Build CP-SAT model
    model = cp_model.CpModel()
    x: Dict[Tuple[int, int], cp_model.IntVar] = {}
    for i in range(n_h):
        for j in range(n_r):
            x[(i, j)] = model.NewBoolVar(f"x_{i}_{j}")

    u: List[cp_model.IntVar] = []
    if allow_unserved_fallback:
        u = [model.NewBoolVar(f"u_{i}") for i in range(n_h)]
        for i in range(n_h):
            if i in locked_idx_map:
                model.Add(u[i] == 0)
            model.Add(sum(x[(i, j)] for j in range(n_r)) + u[i] == 1)
    else:
        for i in range(n_h):
            model.Add(sum(x[(i, j)] for j in range(n_r)) == 1)

    # Strict locked owner constraints
    for i, j_lock in locked_idx_map.items():
        model.Add(x[(i, j_lock)] == 1)

    # Rep workload (service + travel) & opportunity variables
    total_cap_sum = max(1, sum(cap_min))
    # Approximate target total demand = service + median travel estimate
    approx_trv_total = sum(min(trv_min[i]) for i in range(n_h))
    total_demand_est = total_svc + approx_trv_total
    total_pot = sum(pot_units)

    obj_terms = []
    wl_vars = []
    for j in range(n_r):
        wl_j = model.NewIntVar(0, max_cap_min[j], f"wl_{j}")
        model.Add(
            wl_j == sum((svc_min[i] + trv_min[i][j]) * x[(i, j)] for i in range(n_h))
        )
        wl_vars.append(wl_j)

        target_wl_j = int(round(total_demand_est * (cap_min[j] / total_cap_sum)))
        dev_pos = model.NewIntVar(0, max_cap_min[j] + target_wl_j, f"wld_p_{j}")
        dev_neg = model.NewIntVar(0, max_cap_min[j] + target_wl_j, f"wld_n_{j}")
        model.Add(wl_j - target_wl_j == dev_pos - dev_neg)
        obj_terms.append(int(round(weights["workload_dev"] * 10)) * (dev_pos + dev_neg))

        # Potential deviation from capacity-proportional share
        pot_j = model.NewIntVar(0, max(1, total_pot), f"pot_{j}")
        model.Add(pot_j == sum(pot_units[i] * x[(i, j)] for i in range(n_h)))
        target_pot_j = int(round(total_pot * (cap_min[j] / total_cap_sum)))
        p_pos = model.NewIntVar(0, max(1, total_pot), f"pd_p_{j}")
        p_neg = model.NewIntVar(0, max(1, total_pot), f"pd_n_{j}")
        model.Add(pot_j - target_pot_j == p_pos - p_neg)
        obj_terms.append(int(round(weights["potential_dev"] * 2)) * (p_pos + p_neg))

    # Travel & move penalties
    move_base = int(round(weights["move_cost"] * 100))
    r4_mult = weights["r4_move_multiplier"]
    trv_w = int(round(weights["travel"] * 4))
    for i in range(n_h):
        prev_j = prev_owner_idx[i]
        m_cost = int(round(move_base * (r4_mult if is_r4[i] else 1.0)))
        for j in range(n_r):
            if trv_w > 0 and trv_min[i][j] > 0:
                obj_terms.append(trv_w * trv_min[i][j] * x[(i, j)])
            if prev_j is not None and j != prev_j:
                obj_terms.append(m_cost * x[(i, j)])

    if allow_unserved_fallback:
        # Very large penalty to minimize unserved demand (higher for R4)
        for i in range(n_h):
            obj_terms.append((500000 if is_r4[i] else 200000) * u[i])

    model.Minimize(sum(obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(config.solver_time_limit_seconds)
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = int(config.seed)

    t0 = time.perf_counter()
    status = solver.Solve(model)
    elapsed_s = round(time.perf_counter() - t0, 3)

    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {}, {
            "team_id": team_id,
            "method": "ORTOOLS_CPSAT",
            "preset": preset,
            "status": status_name,
            "feasible": False,
            "solve_time_seconds": elapsed_s,
            "time_limit_seconds": config.solver_time_limit_seconds,
            "reason": "Solver could not find a feasible full-coverage solution within capacity/lock constraints.",
            "unserved": 0,
        }

    solution: Dict[str, str] = {}
    unserved = 0
    moves = 0
    r4_moves = 0
    for i, h in enumerate(hcp_ids):
        if allow_unserved_fallback and solver.Value(u[i]) == 1:
            solution[h] = "UNASSIGNED"
            unserved += 1
            continue
        chosen = None
        for j, r in enumerate(rep_ids):
            if solver.Value(x[(i, j)]) == 1:
                chosen = r
                break
        if chosen is None:
            solution[h] = "UNASSIGNED"
            unserved += 1
        else:
            solution[h] = chosen
            if prev_owner_idx[i] is not None and rep_ids[prev_owner_idx[i]] != chosen:
                moves += 1
                if is_r4[i]:
                    r4_moves += 1

    return solution, {
        "team_id": team_id,
        "method": "ORTOOLS_CPSAT_MIN_UNSERVED" if allow_unserved_fallback else "ORTOOLS_CPSAT",
        "preset": preset,
        "status": status_name,
        "feasible": True,
        "is_proven_optimal": status == cp_model.OPTIMAL,
        "objective_value": round(float(solver.ObjectiveValue()), 2),
        "best_bound": round(float(solver.BestObjectiveBound()), 2),
        "solve_time_seconds": elapsed_s,
        "time_limit_seconds": config.solver_time_limit_seconds,
        "weights_used": weights,
        "moves_count": moves,
        "r4_moves_count": r4_moves,
        "unserved": unserved,
        "assigned": len(hcp_ids) - unserved,
    }


def optimize_scenario(
    dataset: PlanningDataset,
    scenario_id: str,
    config: Optional[PlanningConfig] = None,
    preset: str = "balanced",
    method: str = "cpsat",  # "cpsat" | "greedy"
    allow_unserved_fallback: bool = False,
    effective_date: str = "2025-01-01",
    teams: Optional[List[str]] = None,
) -> Tuple[PlanningDataset, Dict[str, Any]]:
    """Run optimization across all active teams in a scenario and verify independently."""
    cfg = config or PlanningConfig()
    ds = dataset.clone()

    # Baseline owner map for move penalties & verification
    b_asgn = get_active_assignments_on(ds.fact_assignments, effective_date)
    initial = get_active_assignments_on(ds.fact_assignments, effective_date, scenario_id)
    baseline_owner_map = {
        (row["hcp_id"], row["team_id"]): str(row["rep_id"]) for _, row in b_asgn.iterrows()
    }

    # Determine teams to optimize
    scen_teams = teams or sorted(
        ds.fact_assignments[ds.fact_assignments["scenario_id"] == scenario_id]["team_id"].unique().tolist()
    )

    team_reports = []
    kmeans_reports = []
    any_infeasible = False

    for t in scen_teams:
        kmeans_reports.append(run_kmeans_benchmark(ds, scenario_id, t, seed=cfg.seed, effective_date=effective_date))
        if method.lower() == "greedy":
            sol, rep = optimize_team_greedy(ds, scenario_id, t, cfg, effective_date=effective_date)
        else:
            sol, rep = optimize_team_cpsat(
                ds,
                scenario_id=scenario_id,
                team_id=t,
                config=cfg,
                preset=preset,
                allow_unserved_fallback=allow_unserved_fallback,
                effective_date=effective_date,
                baseline_owner_map=baseline_owner_map,
            )
            if not rep.get("feasible", False):
                any_infeasible = True
        team_reports.append(rep)
        if sol:
            reason = (
                "OPT_MIN_UNSERVED"
                if allow_unserved_fallback
                else ("OPT_GREEDY" if method.lower() == "greedy" else f"OPT_CPSAT_{preset.upper()}")
            )
            _apply_assignment_solution(
                ds, scenario_id, t, sol, effective_date, reason
            )

    # Independent post-solve verification
    final_asgn = ds.fact_assignments[ds.fact_assignments.scenario_id == scenario_id]
    active_final = get_active_assignments_on(final_asgn, effective_date, scenario_id)
    scen_cap = capacity_on(ds, scenario_id, effective_date)
    # Derive obligations from the inputs, including locks on now-vacant owners.
    locked_map = {}
    for source in (b_asgn, initial):
        for row in source[source.is_locked.fillna(False)].itertuples():
            pair = (row.hcp_id, row.team_id)
            locked_map[pair] = baseline_owner_map.get(pair, row.rep_id)
    verification = verify_assignment_feasibility(
        assignments=active_final,
        rep_capacity=scen_cap,
        hcps=ds.dim_hcps,
        reps=ds.dim_reps,
        locked_owners=locked_map,
        config=cfg,
        require_full_coverage=not allow_unserved_fallback,
    )

    if final_asgn.assignment_id.duplicated().any():
        verification["violations"].append("Duplicate assignment IDs in scenario history")
    verification["violation_count"] = len(verification["violations"])
    verification["feasible"] = verification["feasible"] and not verification["violations"]
    return ds, {
        "scenario_id": scenario_id,
        "method": method,
        "preset": preset,
        "allow_unserved_fallback": allow_unserved_fallback,
        "overall_status": "INFEASIBLE" if any_infeasible else ("FEASIBLE" if verification["feasible"] else "VERIFICATION_FAILED"),
        "team_reports": team_reports,
        "kmeans_benchmarks": kmeans_reports,
        "independent_verification": verification,
    }


def plan_verified(report: Dict[str, Any]) -> bool:
    """Release a plan only after both solving and independent verification succeed."""
    return report.get("overall_status") == "FEASIBLE" and report.get(
        "independent_verification", {}
    ).get("feasible") is True
