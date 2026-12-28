"""Required acceptance tests for Pharma SFE Territory Alignment & Workload Balancing."""

from __future__ import annotations

import pandas as pd
import pytest

from src.sfe.config import PlanningConfig
from src.sfe.data_gen import build_planning_dataset
from src.sfe.exporter import export_sfe_v1, validate_sfe_v1_frames
from src.sfe.metrics import (
    compute_available_field_hours,
    compute_index_and_spread,
    compute_r4_disruption,
    compute_rep_metrics,
    summarize_scenario_kpis,
)
from src.sfe.model import PlanningDataset, find_overlapping_assignments, reconcile_sales
from src.sfe.optimizer import optimize_scenario, optimize_team_cpsat, verify_assignment_feasibility
from src.sfe.scenarios import ScenarioSpec, apply_scenario


def test_hand_calculated_workload_index_and_pop_cv():
    """Workloads 80 and 120 must yield indices 80 and 120 and population CV 0.20."""
    res = compute_index_and_spread(pd.Series([80.0, 120.0]))
    assert res["mean"] == 100.0
    assert res["pop_std"] == 20.0
    assert res["pop_cv"] == pytest.approx(0.20, abs=1e-6)
    assert res["indices"] == [80.0, 120.0]


def test_r4_disruption_two_of_ten_with_repeat_switch_and_return_to_original():
    """Two affected R4 pairs out of ten must yield 20% even when one changes twice & returns."""
    hcps = pd.DataFrame(
        {
            "hcp_id": [f"H{i:02d}" for i in range(1, 11)],
            "r_tier": ["R4"] * 10,
            "is_eligible": [True] * 10,
        }
    )
    base_asgn = pd.DataFrame(
        {
            "hcp_id": [f"H{i:02d}" for i in range(1, 11)],
            "team_id": ["PAIN-1"] * 10,
            "rep_id": [f"R{(i % 2) + 1}" for i in range(1, 11)],
            "effective_from": ["2024-01-01"] * 10,
            "effective_to": [pd.NA] * 10,
            "is_primary": [True] * 10,
            "is_forced": [False] * 10,
        }
    )
    # H01 stays R2 -> R1 -> R2 (changes twice, returns to original owner!)
    # H02 changes R1 -> R3 (once)
    # H03..H10 unchanged
    scen_rows = []
    for _, r in base_asgn.iterrows():
        if r["hcp_id"] == "H01":
            scen_rows.append({**r.to_dict(), "rep_id": "R2", "effective_from": "2025-01-01", "effective_to": "2025-01-15"})
            scen_rows.append({**r.to_dict(), "rep_id": "R1", "effective_from": "2025-01-15", "effective_to": "2025-02-01", "is_forced": False})
            scen_rows.append({**r.to_dict(), "rep_id": "R2", "effective_from": "2025-02-01", "effective_to": pd.NA, "is_forced": False})
        elif r["hcp_id"] == "H02":
            scen_rows.append({**r.to_dict(), "rep_id": "R3", "effective_from": "2025-01-01", "effective_to": pd.NA, "is_forced": True})
        else:
            scen_rows.append({**r.to_dict(), "effective_from": "2025-01-01", "effective_to": pd.NA})

    scen_asgn = pd.DataFrame(scen_rows)
    res = compute_r4_disruption(base_asgn, scen_asgn, hcps, "2025-01-01", "2025-04-01")
    assert res["baseline_r4_pairs"] == 10
    assert res["affected_r4_pairs"] == 2
    assert res["r4_disruption_rate_pct"] == 20.0
    assert res["repeat_switch_pairs"] == 1
    assert res["return_to_original_pairs"] == 1
    assert res["forced_moves"] == 1
    assert res["avoidable_moves"] == 1


def test_r4_disruption_no_r4s():
    """No R4 HCPs must return None rate cleanly without division by zero."""
    hcps = pd.DataFrame({"hcp_id": ["H01"], "r_tier": ["R1"], "is_eligible": [True]})
    asgn = pd.DataFrame(
        {"hcp_id": ["H01"], "team_id": ["PAIN-1"], "rep_id": ["R1"], "effective_from": ["2024-01-01"], "effective_to": [pd.NA], "is_primary": [True]}
    )
    res = compute_r4_disruption(asgn, asgn, hcps, "2025-01-01", "2025-04-01")
    assert res["baseline_r4_pairs"] == 0
    assert res["r4_disruption_rate_pct"] is None


def test_overlapping_assignments_detected():
    """Half-open interval overlap must be flagged; adjacent intervals must pass."""
    ok_df = pd.DataFrame(
        [
            {"scenario_id": "S1", "hcp_id": "H1", "team_id": "T1", "rep_id": "R1", "effective_from": "2025-01-01", "effective_to": "2025-02-01", "is_primary": True},
            {"scenario_id": "S1", "hcp_id": "H1", "team_id": "T1", "rep_id": "R2", "effective_from": "2025-02-01", "effective_to": pd.NA, "is_primary": True},
        ]
    )
    assert find_overlapping_assignments(ok_df).empty

    bad_df = pd.DataFrame(
        [
            {"scenario_id": "S1", "hcp_id": "H1", "team_id": "T1", "rep_id": "R1", "effective_from": "2025-01-01", "effective_to": "2025-02-05", "is_primary": True},
            {"scenario_id": "S1", "hcp_id": "H1", "team_id": "T1", "rep_id": "R2", "effective_from": "2025-02-01", "effective_to": pd.NA, "is_primary": True},
        ]
    )
    assert len(find_overlapping_assignments(bad_df)) == 1


def test_zero_capacity_flagged_explicitly():
    """Zero available field hours must set zero_capacity_flag=True and utilization=NaN."""
    cfg = PlanningConfig(seed=42)
    ds = build_planning_dataset(config=cfg, save_to=None)
    ds.fact_rep_capacity.loc[0, "available_field_hours"] = 0.0
    rep_m = compute_rep_metrics(ds, scenario_id="BASELINE", config=cfg)
    z_row = rep_m[rep_m["zero_capacity_flag"]]
    assert len(z_row) >= 1
    assert z_row["utilization"].isna().all()
    assert (z_row["load_status"] == "Zero Capacity").all()


def test_new_joiner_ramp_up_and_no_double_deduction():
    """Available field hours uses (working_days - leave_days)*hours_per_day - non_field_hours * ramp."""
    full = compute_available_field_hours(62, 2, 7.5, 48, fte=1.0, ramp_factor=1.0)
    half = compute_available_field_hours(62, 2, 7.5, 48, fte=1.0, ramp_factor=0.5)
    assert full == 402.0
    assert half == 201.0


def test_vacancy_on_effective_date_boundary():
    """Vacancy starting exactly on effective_from must produce no overlaps and mark rep inactive."""
    cfg = PlanningConfig(seed=42)
    base = build_planning_dataset(config=cfg, save_to=None)
    target_rep = base.fact_assignments["rep_id"].iloc[0]
    spec = ScenarioSpec(
        scenario_id="SCEN_BNDRY",
        scenario_type="RESIGNATION",
        name="Boundary Vacancy",
        effective_date="2024-01-01",
        selected_reps=[target_rep],
    )
    scen_ds, info = apply_scenario(base, spec, config=cfg)
    assert info["vacated_hcp_count"] > 0
    assert find_overlapping_assignments(scen_ds.fact_assignments, scenario_id="SCEN_BNDRY").empty
    cap_row = scen_ds.fact_rep_capacity[
        (scen_ds.fact_rep_capacity["scenario_id"] == "SCEN_BNDRY")
        & (scen_ds.fact_rep_capacity["rep_id"] == target_rep)
    ].iloc[0]
    assert not bool(cap_row["is_active"])
    assert float(cap_row["available_field_hours"]) == 0.0


def test_vertex_conservation_and_immutable_baseline():
    """Vertex carve-out must conserve headcount, capacity, and HCPs with baseline untouched."""
    cfg = PlanningConfig(seed=42)
    base = build_planning_dataset(config=cfg, save_to=None)
    base_snapshot = base.fact_assignments.copy(deep=True)
    spec = ScenarioSpec(
        scenario_id="SCEN_VX_TEST",
        scenario_type="VERTEX_REDEPLOYMENT",
        name="Vertex Carve-out Test",
        effective_date="2025-01-01",
        vertex_reps_from_otc1=3,
        vertex_reps_from_otc_gen=3,
        vertex_hcps_from_otc1=20,
        vertex_hcps_from_otc_gen=20,
    )
    scen_ds, info = apply_scenario(base, spec, config=cfg)
    vr = info["vertex_reconciliation"]
    assert vr["conserved"] is True
    assert vr["duplicate_rep_team_capacity_count"] == 0
    assert vr["donor_teams_retain_coverage"] is True
    # Baseline must be completely untouched
    pd.testing.assert_frame_equal(base.fact_assignments, base_snapshot)


def test_reproducible_seed():
    """Same seed produces identical baseline tables and KPIs."""
    cfg = PlanningConfig(seed=42)
    d1 = build_planning_dataset(config=cfg, save_to=None)
    d2 = build_planning_dataset(config=cfg, save_to=None)
    k1 = summarize_scenario_kpis(d1, "BASELINE", config=cfg)
    k2 = summarize_scenario_kpis(d2, "BASELINE", config=cfg)
    assert k1["workload_mean"] == k2["workload_mean"]
    assert k1["workload_cv"] == k2["workload_cv"]
    pd.testing.assert_frame_equal(d1.dim_hcps, d2.dim_hcps)


def _make_toy_dataset(rep_cap_hours: float, hcp_count: int = 8, lock_first: bool = True) -> PlanningDataset:
    """Deliberately imbalanced toy case: all HCPs start on R1, R2 is idle."""
    cfg = PlanningConfig(seed=7, max_utilization_limit=1.0)
    terr = pd.DataFrame([{"territory_id": "T01", "region": "West", "market_potential_index": 50.0, "x_km": 10.0, "y_km": 10.0}])
    teams = pd.DataFrame([{"team_id": "PAIN-1"}])
    reps = pd.DataFrame(
        [
            {"rep_id": "R1", "team_id": "PAIN-1", "territory_id": "T01", "region": "West", "home_x_km": 10.0, "home_y_km": 10.0, "is_active": True, "fte": 1.0},
            {"rep_id": "R2", "team_id": "PAIN-1", "territory_id": "T01", "region": "West", "home_x_km": 12.0, "home_y_km": 10.0, "is_active": True, "fte": 1.0},
        ]
    )
    hcps = pd.DataFrame(
        [
            {
                "hcp_id": f"H{i:02d}",
                "territory_id": "T01",
                "team_id": "PAIN-1",
                "r_tier": "R4" if i <= 2 else "R3",
                "opportunity_score": 80.0 if i <= 2 else 50.0,
                "opportunity_usd_qtr": 30000.0 if i <= 2 else 15000.0,
                "planned_visits_qtr": 4,
                "planned_service_hours_qtr": 5.0,
                "x_km": 10.0 + i * 0.5,
                "y_km": 10.0,
                "is_eligible": True,
                "is_locked": lock_first and i == 1,
            }
            for i in range(1, hcp_count + 1)
        ]
    )
    cap = pd.DataFrame(
        [
            {"scenario_id": "BASELINE", "rep_id": "R1", "team_id": "PAIN-1", "territory_id": "T01", "quarter_start": "2025-01-01", "working_days": 60, "leave_days": 0, "hours_per_day": 7.5, "non_field_hours": 0, "fte": 1.0, "ramp_factor": 1.0, "available_field_hours": rep_cap_hours, "is_active": True},
            {"scenario_id": "BASELINE", "rep_id": "R2", "team_id": "PAIN-1", "territory_id": "T01", "quarter_start": "2025-01-01", "working_days": 60, "leave_days": 0, "hours_per_day": 7.5, "non_field_hours": 0, "fte": 1.0, "ramp_factor": 1.0, "available_field_hours": rep_cap_hours, "is_active": True},
        ]
    )
    asgn = pd.DataFrame(
        [
            {
                "assignment_id": f"A{i:02d}",
                "scenario_id": "BASELINE",
                "hcp_id": f"H{i:02d}",
                "team_id": "PAIN-1",
                "rep_id": "R1",
                "territory_id": "T01",
                "effective_from": "2024-01-01",
                "effective_to": pd.NA,
                "is_primary": True,
                "is_locked": lock_first and i == 1,
                "change_reason": "BASELINE",
                "is_forced": False,
            }
            for i in range(1, hcp_count + 1)
        ]
    )
    return PlanningDataset(
        dim_territories=terr,
        dim_teams=teams,
        dim_reps=reps,
        dim_hcps=hcps,
        dim_products=pd.DataFrame(),
        fact_rep_capacity=cap,
        fact_assignments=asgn,
        fact_temp_cover=pd.DataFrame(),
        fact_vacancy_events=pd.DataFrame(),
        fact_visit_logs=pd.DataFrame(),
        fact_sales=pd.DataFrame(columns=["territory_id", "quarter_start", "revenue_usd", "net_revenue_usd", "units_sold", "year"]),
        fact_territory_period=pd.DataFrame(),
    )


def test_toy_feasible_improvement_and_lock_respected():
    """OR-Tools CP-SAT balances imbalanced toy case while strictly preserving locked owner H01 -> R1."""
    cfg = PlanningConfig(seed=7, max_utilization_limit=1.0, solver_time_limit_seconds=5.0)
    ds = _make_toy_dataset(rep_cap_hours=30.0, hcp_count=8, lock_first=True)
    # Give scenario copy
    scen_ds = ds.clone()
    cap_s = scen_ds.fact_rep_capacity.copy()
    cap_s["scenario_id"] = "TOY_OPT"
    asgn_s = scen_ds.fact_assignments.copy()
    asgn_s["scenario_id"] = "TOY_OPT"
    scen_ds.fact_rep_capacity = pd.concat([scen_ds.fact_rep_capacity, cap_s], ignore_index=True)
    scen_ds.fact_assignments = pd.concat([scen_ds.fact_assignments, asgn_s], ignore_index=True)

    base_cv = summarize_scenario_kpis(scen_ds, "BASELINE", config=cfg)["workload_cv"]
    opt_ds, report = optimize_scenario(scen_ds, "TOY_OPT", config=cfg, preset="workload_first", method="cpsat")
    assert report["overall_status"] == "FEASIBLE"
    assert report["independent_verification"]["feasible"] is True
    # Locked H01 stays with R1
    h1_owner = opt_ds.fact_assignments[
        (opt_ds.fact_assignments["scenario_id"] == "TOY_OPT")
        & (opt_ds.fact_assignments["hcp_id"] == "H01")
        & (opt_ds.fact_assignments["effective_to"].isna())
    ]["rep_id"].iloc[0]
    assert h1_owner == "R1"
    opt_cv = summarize_scenario_kpis(opt_ds, "TOY_OPT", config=cfg)["workload_cv"]
    assert opt_cv < base_cv


def test_impossible_demand_infeasible_then_min_unserved_fallback():
    """Tiny capacity yields INFEASIBLE on full coverage; fallback reports unserved explicitly."""
    cfg = PlanningConfig(seed=7, max_utilization_limit=1.0, solver_time_limit_seconds=5.0)
    ds = _make_toy_dataset(rep_cap_hours=10.0, hcp_count=8, lock_first=True)
    sol, rep = optimize_team_cpsat(ds, "BASELINE", "PAIN-1", cfg, allow_unserved_fallback=False)
    assert rep["status"] == "INFEASIBLE"
    assert rep["feasible"] is False

    sol_fb, rep_fb = optimize_team_cpsat(ds, "BASELINE", "PAIN-1", cfg, allow_unserved_fallback=True)
    assert rep_fb["feasible"] is True
    assert rep_fb["unserved"] > 0
    assert sol_fb["H01"] == "R1"  # Locked HCP never dropped


def test_sales_reconciliation_and_sfe_v1_schema(tmp_path):
    """Sales view must match raw totals without fan-out, and sfe_v1 must validate cleanly."""
    cfg = PlanningConfig(seed=42)
    ds = build_planning_dataset(config=cfg, save_to=None)
    raw_sales = pd.read_csv("Data/raw/sales.csv")
    recon = reconcile_sales(ds, raw_sales_df=raw_sales)
    assert recon["reconciled"] is True

    exp = export_sfe_v1(ds, out_dir=tmp_path / "sfe_v1", scenario_id="BASELINE", config=cfg)
    assert exp["validation"]["valid"] is True
    assert exp["validation"]["quarters_count"] == 16
    assert exp["validation"]["assigned_target_null_pct"] == 100.0

