"""Baseline & scenario KPI calculations (shared across CLI, API, notebook, and Streamlit UI).

All formulas follow exact requirements:
- Required service hours = sum(planned_visits * minutes_per_visit / 60).
- Estimated travel hours added once, kept separate from observed travel.
- Available field hours = (working_days - leave_days) * hours_per_day - non_field_hours (no double deductions).
- Utilization = planned_workload_hours / available_field_hours (zero capacity flagged explicitly).
- Workload Index = 100 * unit_workload / peer_mean_workload (same team & period).
- Potential Index = 100 * unit_opportunity / peer_mean_opportunity (additive HCP opportunity).
- Population std & CV (ddof=0) so workloads [80, 120] yield indices [80, 120] and CV = 0.20.
- R4 disruption rate = distinct eligible baseline R4 HCP-team pairs experiencing any owner change
  or coverage loss during window / distinct eligible baseline R4 pairs (includes intermediate changes
  even if final owner matches baseline).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import PlanningConfig
from .model import PlanningDataset


def estimate_hcp_travel_hours(
    hcp_x: float,
    hcp_y: float,
    rep_x: float,
    rep_y: float,
    planned_visits_qtr: float,
    config: PlanningConfig,
) -> float:
    """Estimate quarterly travel hours for one rep-HCP pair using fictional planar coordinates.

    Formula:
        one_way_km = hypot(hcp_x - rep_x, hcp_y - rep_y) * detour_factor
        round_trips = planned_visits_qtr * trips_per_visit_ratio
        travel_hours = (2 * one_way_km * round_trips) / travel_speed_kmh
    """
    if config.travel_speed_kmh <= 0 or planned_visits_qtr <= 0:
        return 0.0
    one_way_km = math.hypot(hcp_x - rep_x, hcp_y - rep_y) * config.travel_detour_factor
    round_trips = planned_visits_qtr * config.trips_per_visit_ratio
    return (2.0 * one_way_km * round_trips) / config.travel_speed_kmh


def compute_index_and_spread(values: pd.Series) -> Dict[str, Any]:
    """Compute peer mean, population std (ddof=0), population CV, p90-p10 gap, and 100-based indices."""
    s = pd.to_numeric(values, errors="coerce").dropna().to_numpy(dtype=float)
    if len(s) == 0:
        return {
            "count": 0,
            "mean": None,
            "pop_std": None,
            "pop_cv": None,
            "p10": None,
            "p90": None,
            "p90_p10_gap": None,
            "indices": [],
        }
    mean_val = float(np.mean(s))
    pop_std = float(np.std(s, ddof=0))
    pop_cv = (pop_std / mean_val) if mean_val > 0 else None
    p10 = float(np.percentile(s, 10))
    p90 = float(np.percentile(s, 90))
    indices = [round(100.0 * float(v) / mean_val, 4) if mean_val > 0 else None for v in s]
    return {
        "count": int(len(s)),
        "mean": round(mean_val, 4),
        "pop_std": round(pop_std, 4),
        "pop_cv": round(pop_cv, 6) if pop_cv is not None else None,
        "p10": round(p10, 4),
        "p90": round(p90, 4),
        "p90_p10_gap": round(p90 - p10, 4),
        "indices": indices,
    }


def compute_available_field_hours(
    working_days: float,
    leave_days: float,
    hours_per_day: float,
    non_field_hours: float,
    fte: float = 1.0,
    ramp_factor: float = 1.0,
) -> float:
    """Compute net available field hours with NO double deductions."""
    net_days = max(0.0, float(working_days) - float(leave_days))
    base_hours = max(0.0, net_days * float(hours_per_day) - float(non_field_hours))
    return round(base_hours * max(0.0, float(fte)) * max(0.0, float(ramp_factor)), 2)


def compute_rep_metrics(
    dataset: PlanningDataset,
    scenario_id: str = "BASELINE",
    as_of_date: Optional[str] = None,
    config: Optional[PlanningConfig] = None,
) -> pd.DataFrame:
    """Compute rep-level workload, travel, capacity, utilization, and peer indices."""
    cfg = config or PlanningConfig()
    eval_date = pd.Timestamp(as_of_date or cfg.planning_quarter)

    # Rep capacity for scenario (fallback to BASELINE if scenario rows not present)
    cap = dataset.fact_rep_capacity.copy()
    if (cap["scenario_id"] == scenario_id).any():
        cap = cap[cap["scenario_id"] == scenario_id]
    else:
        cap = cap[cap["scenario_id"] == "BASELINE"]

    reps = dataset.dim_reps.copy()
    rep_df = reps.merge(
        cap[
            [
                "rep_id", "team_id", "territory_id", "working_days", "leave_days",
                "hours_per_day", "non_field_hours", "fte", "ramp_factor",
                "available_field_hours", "is_active",
            ]
        ],
        on="rep_id",
        how="left",
        suffixes=("_dim", ""),
    )
    rep_df["team_id"] = rep_df["team_id"].fillna(rep_df.get("team_id_dim"))
    rep_df["territory_id"] = rep_df["territory_id"].fillna(rep_df.get("territory_id_dim"))
    rep_df["available_field_hours"] = rep_df["available_field_hours"].fillna(0.0)
    rep_df["is_active"] = rep_df["is_active"].fillna(True).astype(bool)
    rep_df["fte"] = rep_df["fte"].fillna(1.0).astype(float)

    # Active primary assignments on eval_date
    asgn = dataset.fact_assignments.copy()
    asgn = asgn[asgn["scenario_id"] == scenario_id].copy()
    if "is_primary" in asgn.columns:
        asgn = asgn[asgn["is_primary"].fillna(True).astype(bool)]
    start = pd.to_datetime(asgn["effective_from"])
    end = pd.to_datetime(asgn["effective_to"].fillna("2200-12-31"))
    asgn = asgn[(start <= eval_date) & (eval_date < end)].copy()
    asgn = asgn[asgn["rep_id"].notna() & (asgn["rep_id"].astype(str) != "") & (asgn["rep_id"].astype(str) != "UNASSIGNED")]

    # Merge HCP demand & coordinates + rep coordinates
    hcp_cols = [
        "hcp_id", "r_tier", "opportunity_score", "opportunity_usd_qtr",
        "planned_visits_qtr", "planned_service_hours_qtr", "x_km", "y_km",
    ]
    asgn = asgn.merge(dataset.dim_hcps[hcp_cols], on="hcp_id", how="left")
    asgn = asgn.merge(
        reps[["rep_id", "home_x_km", "home_y_km"]], on="rep_id", how="left"
    )

    if not asgn.empty:
        asgn["est_travel_hours_qtr"] = asgn.apply(
            lambda r: estimate_hcp_travel_hours(
                float(r["x_km"]),
                float(r["y_km"]),
                float(r["home_x_km"]),
                float(r["home_y_km"]),
                float(r["planned_visits_qtr"]),
                cfg,
            ),
            axis=1,
        )
        asgn["est_distance_km"] = np.hypot(
            asgn["x_km"] - asgn["home_x_km"], asgn["y_km"] - asgn["home_y_km"]
        )
        agg = (
            asgn.groupby(["rep_id", "team_id"], as_index=False)
            .agg(
                assigned_hcps=("hcp_id", "nunique"),
                assigned_r4_hcps=("r_tier", lambda s: int((s == "R4").sum())),
                planned_visits_qtr=("planned_visits_qtr", "sum"),
                service_hours_qtr=("planned_service_hours_qtr", "sum"),
                estimated_travel_hours_qtr=("est_travel_hours_qtr", "sum"),
                avg_distance_km=("est_distance_km", "mean"),
                opportunity_score_sum=("opportunity_score", "sum"),
                opportunity_usd_qtr=("opportunity_usd_qtr", "sum"),
            )
        )
    else:
        agg = pd.DataFrame(
            columns=[
                "rep_id", "team_id", "assigned_hcps", "assigned_r4_hcps",
                "planned_visits_qtr", "service_hours_qtr", "estimated_travel_hours_qtr",
                "avg_distance_km", "opportunity_score_sum", "opportunity_usd_qtr",
            ]
        )

    out = rep_df.merge(agg, on=["rep_id", "team_id"], how="left")
    fill_zero = [
        "assigned_hcps", "assigned_r4_hcps", "planned_visits_qtr",
        "service_hours_qtr", "estimated_travel_hours_qtr",
        "avg_distance_km", "opportunity_score_sum", "opportunity_usd_qtr",
    ]
    for col in fill_zero:
        out[col] = out[col].fillna(0.0)
    out["assigned_hcps"] = out["assigned_hcps"].astype(int)
    out["assigned_r4_hcps"] = out["assigned_r4_hcps"].astype(int)
    out["planned_visits_qtr"] = out["planned_visits_qtr"].astype(int)

    # Observed travel is explicitly separate (not available in bundled data)
    out["observed_travel_hours_qtr"] = np.nan
    out["planned_workload_hours"] = np.round(
        out["service_hours_qtr"] + out["estimated_travel_hours_qtr"], 2
    )
    out["service_hours_qtr"] = np.round(out["service_hours_qtr"], 2)
    out["estimated_travel_hours_qtr"] = np.round(out["estimated_travel_hours_qtr"], 2)
    out["avg_distance_km"] = np.round(out["avg_distance_km"], 2)
    out["opportunity_usd_qtr"] = np.round(out["opportunity_usd_qtr"], 2)

    # Zero-capacity flag & safe utilization
    out["zero_capacity_flag"] = out["available_field_hours"] <= 0
    out["utilization"] = np.where(
        out["available_field_hours"] > 0,
        np.round(out["planned_workload_hours"] / out["available_field_hours"], 4),
        np.nan,
    )
    out["potential_per_fte"] = np.where(
        out["fte"] > 0,
        np.round(out["opportunity_usd_qtr"] / out["fte"], 2),
        np.nan,
    )
    out["travel_share"] = np.where(
        out["planned_workload_hours"] > 0,
        np.round(out["estimated_travel_hours_qtr"] / out["planned_workload_hours"], 4),
        0.0,
    )

    # Load status flags (editable thresholds)
    out["load_status"] = "Balanced"
    out.loc[out["zero_capacity_flag"], "load_status"] = "Zero Capacity"
    out.loc[
        (~out["zero_capacity_flag"]) & (out["utilization"] > cfg.overload_utilization_threshold),
        "load_status",
    ] = "Overloaded"
    out.loc[
        (~out["zero_capacity_flag"]) & (out["utilization"] < cfg.underload_utilization_threshold),
        "load_status",
    ] = "Underloaded"

    # Peer indices within team (comparable peers: active reps with same team)
    out["peer_mean_workload_hours"] = np.nan
    out["peer_mean_opportunity_usd"] = np.nan
    out["workload_index"] = np.nan
    out["potential_index"] = np.nan
    out["peer_count"] = 0

    for team, idx in out.groupby("team_id").groups.items():
        active_mask = out.loc[idx, "is_active"] & (~out.loc[idx, "zero_capacity_flag"])
        peers = out.loc[idx][active_mask]
        if peers.empty:
            continue
        mean_wl = float(peers["planned_workload_hours"].mean())
        mean_pot = float(peers["opportunity_usd_qtr"].mean())
        out.loc[idx, "peer_count"] = len(peers)
        out.loc[idx, "peer_mean_workload_hours"] = round(mean_wl, 2)
        out.loc[idx, "peer_mean_opportunity_usd"] = round(mean_pot, 2)
        out.loc[idx, "workload_index"] = np.where(
            mean_wl > 0, np.round(100.0 * out.loc[idx, "planned_workload_hours"] / mean_wl, 2), np.nan
        )
        out.loc[idx, "potential_index"] = np.where(
            mean_pot > 0, np.round(100.0 * out.loc[idx, "opportunity_usd_qtr"] / mean_pot, 2), np.nan
        )

    keep_cols = [
        "rep_id", "team_id", "territory_id", "region", "is_active", "fte", "ramp_factor",
        "working_days", "leave_days", "hours_per_day", "non_field_hours",
        "available_field_hours", "zero_capacity_flag",
        "assigned_hcps", "assigned_r4_hcps", "planned_visits_qtr",
        "service_hours_qtr", "estimated_travel_hours_qtr", "observed_travel_hours_qtr",
        "planned_workload_hours", "avg_distance_km", "travel_share",
        "utilization", "load_status", "peer_count",
        "peer_mean_workload_hours", "workload_index",
        "opportunity_score_sum", "opportunity_usd_qtr", "potential_per_fte",
        "peer_mean_opportunity_usd", "potential_index",
    ]
    return out[[c for c in keep_cols if c in out.columns]].sort_values(["team_id", "rep_id"]).reset_index(drop=True)


def compute_territory_metrics(
    dataset: PlanningDataset,
    scenario_id: str = "BASELINE",
    as_of_date: Optional[str] = None,
    config: Optional[PlanningConfig] = None,
) -> pd.DataFrame:
    """Compute territory-level workload, capacity, additive HCP potential, and observed sales."""
    cfg = config or PlanningConfig()
    eval_date = pd.Timestamp(as_of_date or cfg.planning_quarter)

    terr = dataset.dim_territories.copy()
    rep_m = compute_rep_metrics(dataset, scenario_id=scenario_id, as_of_date=as_of_date, config=cfg)

    rep_terr = (
        rep_m.groupby("territory_id", as_index=False)
        .agg(
            active_reps=("is_active", lambda s: int(s.sum())),
            total_fte=("fte", "sum"),
            capacity_hours=("available_field_hours", "sum"),
            rep_planned_workload_hours=("planned_workload_hours", "sum"),
            service_hours=("service_hours_qtr", "sum"),
            estimated_travel_hours=("estimated_travel_hours_qtr", "sum"),
        )
    )

    # Additive HCP potential at territory grain (no repeated territory totals)
    hcp_terr = (
        dataset.dim_hcps.groupby("territory_id", as_index=False)
        .agg(
            hcp_count=("hcp_id", "nunique"),
            r4_hcp_count=("r_tier", lambda s: int((s == "R4").sum())),
            additive_opportunity_usd_qtr=("opportunity_usd_qtr", "sum"),
            planned_service_hours_qtr=("planned_service_hours_qtr", "sum"),
        )
    )

    # Unassigned HCPs per territory
    asgn = dataset.fact_assignments[dataset.fact_assignments["scenario_id"] == scenario_id].copy()
    if not asgn.empty:
        start = pd.to_datetime(asgn["effective_from"])
        end = pd.to_datetime(asgn["effective_to"].fillna("2200-12-31"))
        asgn = asgn[(start <= eval_date) & (eval_date < end)]
        assigned_hcp_ids = set(
            asgn[asgn["rep_id"].notna() & (asgn["rep_id"].astype(str) != "") & (asgn["rep_id"].astype(str) != "UNASSIGNED")]["hcp_id"]
        )
    else:
        assigned_hcp_ids = set()

    unassigned_df = dataset.dim_hcps[~dataset.dim_hcps["hcp_id"].isin(assigned_hcp_ids)]
    unassigned_terr = (
        unassigned_df.groupby("territory_id", as_index=False)
        .agg(unassigned_hcps=("hcp_id", "nunique"))
    )

    # Observed sales reconciled directly from fact_sales (FY2024 latest full year)
    sales_2024 = (
        dataset.fact_sales[dataset.fact_sales["year"] == 2024]
        .groupby("territory_id", as_index=False)
        .agg(observed_sales_2024_usd=("revenue_usd", "sum"))
    )

    out = (
        terr.merge(rep_terr, on="territory_id", how="left")
        .merge(hcp_terr, on="territory_id", how="left")
        .merge(unassigned_terr, on="territory_id", how="left")
        .merge(sales_2024, on="territory_id", how="left")
    )
    for col in [
        "active_reps", "total_fte", "capacity_hours", "rep_planned_workload_hours",
        "service_hours", "estimated_travel_hours", "hcp_count", "r4_hcp_count",
        "additive_opportunity_usd_qtr", "planned_service_hours_qtr", "unassigned_hcps",
        "observed_sales_2024_usd",
    ]:
        out[col] = out[col].fillna(0.0)
    out["active_reps"] = out["active_reps"].astype(int)
    out["hcp_count"] = out["hcp_count"].astype(int)
    out["r4_hcp_count"] = out["r4_hcp_count"].astype(int)
    out["unassigned_hcps"] = out["unassigned_hcps"].astype(int)
    out["zero_capacity_flag"] = out["capacity_hours"] <= 0
    out["utilization"] = np.where(
        out["capacity_hours"] > 0,
        np.round(out["rep_planned_workload_hours"] / out["capacity_hours"], 4),
        np.nan,
    )
    out["potential_per_fte"] = np.where(
        out["total_fte"] > 0,
        np.round(out["additive_opportunity_usd_qtr"] / out["total_fte"], 2),
        np.nan,
    )
    mean_wl = float(out["rep_planned_workload_hours"].mean()) if len(out) else 0.0
    mean_pot = float(out["additive_opportunity_usd_qtr"].mean()) if len(out) else 0.0
    out["workload_index"] = np.where(mean_wl > 0, np.round(100.0 * out["rep_planned_workload_hours"] / mean_wl, 2), np.nan)
    out["potential_index"] = np.where(mean_pot > 0, np.round(100.0 * out["additive_opportunity_usd_qtr"] / mean_pot, 2), np.nan)
    return out.sort_values("territory_id").reset_index(drop=True)


def compute_r4_disruption(
    baseline_assignments: pd.DataFrame,
    scenario_assignments: pd.DataFrame,
    hcps: pd.DataFrame,
    window_start: str,
    window_end: str,
    visit_logs: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Compute R4 HCP-team continuity & disruption metrics with intermediate changes & censoring.

    R4 disruption rate = distinct eligible baseline R4 HCP-team pairs experiencing an owner change
    or coverage loss during [window_start, window_end) / distinct eligible baseline R4 pairs.
    """
    w_start = pd.Timestamp(window_start)
    w_end = pd.Timestamp(window_end)

    r4_hcps = hcps[hcps["r_tier"] == "R4"].copy()
    if "is_eligible" in r4_hcps.columns:
        r4_hcps = r4_hcps[r4_hcps["is_eligible"].fillna(True).astype(bool)]
    r4_ids = set(r4_hcps["hcp_id"])

    if baseline_assignments.empty or len(r4_ids) == 0:
        return {
            "baseline_r4_pairs": 0,
            "affected_r4_pairs": 0,
            "r4_disruption_rate_pct": None,
            "repeat_switch_pairs": 0,
            "coverage_loss_pairs": 0,
            "return_to_original_pairs": 0,
            "forced_moves": 0,
            "avoidable_moves": 0,
            "new_entrant_r4_pairs": 0,
            "total_days_without_coverage": 0,
            "censored_first_visits": 0,
            "details": [],
        }

    # Baseline pairs active right at w_start (or last known before w_start)
    b = baseline_assignments.copy()
    if "is_primary" in b.columns:
        b = b[b["is_primary"].fillna(True).astype(bool)]
    b = b[b["hcp_id"].isin(r4_ids)].copy()
    b["_start"] = pd.to_datetime(b["effective_from"])
    b["_end"] = pd.to_datetime(b["effective_to"].fillna("2200-12-31"))
    b_active = b[(b["_start"] <= w_start) & (w_start < b["_end"])]
    baseline_owner: Dict[Tuple[str, str], str] = {}
    for _, row in b_active.sort_values("_start").iterrows():
        rep_val = "" if pd.isna(row["rep_id"]) else str(row["rep_id"])
        if rep_val and rep_val != "UNASSIGNED":
            baseline_owner[(row["hcp_id"], row["team_id"])] = rep_val

    baseline_pairs = set(baseline_owner.keys())
    if not baseline_pairs:
        return {
            "baseline_r4_pairs": 0,
            "affected_r4_pairs": 0,
            "r4_disruption_rate_pct": None,
            "repeat_switch_pairs": 0,
            "coverage_loss_pairs": 0,
            "return_to_original_pairs": 0,
            "forced_moves": 0,
            "avoidable_moves": 0,
            "new_entrant_r4_pairs": 0,
            "total_days_without_coverage": 0,
            "censored_first_visits": 0,
            "details": [],
        }

    s = scenario_assignments.copy()
    if "is_primary" in s.columns:
        s = s[s["is_primary"].fillna(True).astype(bool)]
    s = s[s["hcp_id"].isin(r4_ids)].copy()
    s["_start"] = pd.to_datetime(s["effective_from"])
    s["_end"] = pd.to_datetime(s["effective_to"].fillna("2200-12-31"))

    # New entrants: R4 pairs in scenario overlapping window that were NOT in baseline
    s_in_window = s[(s["_start"] < w_end) & (s["_end"] > w_start)]
    scenario_pairs = set(zip(s_in_window["hcp_id"], s_in_window["team_id"]))
    new_entrants = scenario_pairs - baseline_pairs

    affected_pairs = 0
    repeat_switches = 0
    coverage_losses = 0
    return_to_orig = 0
    forced_moves = 0
    avoidable_moves = 0
    total_gap_days = 0
    censored_first_visits = 0
    details: List[Dict[str, Any]] = []

    for pair in sorted(baseline_pairs):
        hcp_id, team_id = pair
        orig_rep = baseline_owner[pair]
        grp = s_in_window[
            (s_in_window["hcp_id"] == hcp_id) & (s_in_window["team_id"] == team_id)
        ].sort_values("_start")

        if grp.empty:
            # Complete coverage loss across window
            affected_pairs += 1
            coverage_losses += 1
            gap = max(0, (w_end - w_start).days)
            total_gap_days += gap
            details.append(
                {
                    "hcp_id": hcp_id,
                    "team_id": team_id,
                    "baseline_owner": orig_rep,
                    "final_owner": "UNASSIGNED",
                    "owner_changes": 1,
                    "coverage_gap_days": gap,
                    "returned_to_original": False,
                    "move_type": "FORCED_LOSS",
                    "time_to_first_visit_days": None,
                    "first_visit_censored": True,
                }
            )
            censored_first_visits += 1
            continue

        # Walk timeline inside [w_start, w_end)
        owners_seq: List[str] = []
        covered_intervals: List[Tuple[pd.Timestamp, pd.Timestamp]] = []
        pair_forced = False
        pair_avoidable = False
        first_change_date: Optional[pd.Timestamp] = None
        new_owner_at_end = ""

        for _, row in grp.iterrows():
            rep_val = "" if pd.isna(row["rep_id"]) else str(row["rep_id"])
            if rep_val == "UNASSIGNED":
                rep_val = ""
            seg_start = max(row["_start"], w_start)
            seg_end = min(row["_end"], w_end)
            if rep_val:
                covered_intervals.append((seg_start, seg_end))
                if not owners_seq or owners_seq[-1] != rep_val:
                    owners_seq.append(rep_val)
                    if rep_val != orig_rep and first_change_date is None:
                        first_change_date = seg_start
                        if bool(row.get("is_forced", False)):
                            pair_forced = True
                        else:
                            pair_avoidable = True
                new_owner_at_end = rep_val

        # Calculate uncovered days within [w_start, w_end)
        gap_days = 0
        cursor = w_start
        for cs, ce in sorted(covered_intervals):
            if cs > cursor:
                gap_days += (cs - cursor).days
            cursor = max(cursor, ce)
        if cursor < w_end:
            gap_days += (w_end - cursor).days

        # Count transitions from baseline owner (even if returning later)
        full_seq = [orig_rep] + [o for o in owners_seq]
        transitions = 0
        for i in range(1, len(full_seq)):
            if full_seq[i] != full_seq[i - 1]:
                transitions += 1

        had_change = (transitions > 0) or (gap_days > 0)
        if had_change:
            affected_pairs += 1
            if transitions >= 2:
                repeat_switches += 1
            if gap_days > 0:
                coverage_losses += 1
                total_gap_days += gap_days
            returned = (transitions > 0) and (new_owner_at_end == orig_rep)
            if returned:
                return_to_orig += 1
            if pair_forced:
                forced_moves += 1
            elif pair_avoidable:
                avoidable_moves += 1

            # Time to first visit with new owner (censored if no logged visit in window)
            ttv: Optional[int] = None
            censored = False
            if new_owner_at_end and new_owner_at_end != orig_rep and first_change_date is not None:
                if visit_logs is not None and not visit_logs.empty:
                    vl = visit_logs[
                        (visit_logs["hcp_id"] == hcp_id)
                        & (visit_logs["rep_id"] == new_owner_at_end)
                    ]
                    if not vl.empty:
                        vdates = pd.to_datetime(vl["call_date"])
                        after = vdates[(vdates >= first_change_date) & (vdates < w_end)]
                        if not after.empty:
                            ttv = int((after.min() - first_change_date).days)
                        else:
                            censored = True
                    else:
                        censored = True
                else:
                    censored = True
                if censored:
                    censored_first_visits += 1

            details.append(
                {
                    "hcp_id": hcp_id,
                    "team_id": team_id,
                    "baseline_owner": orig_rep,
                    "final_owner": new_owner_at_end or "UNASSIGNED",
                    "owner_changes": transitions,
                    "coverage_gap_days": gap_days,
                    "returned_to_original": returned,
                    "move_type": "FORCED" if pair_forced else ("AVOIDABLE" if pair_avoidable else "COVERAGE_LOSS"),
                    "time_to_first_visit_days": ttv,
                    "first_visit_censored": censored,
                }
            )

    rate_pct = round(100.0 * affected_pairs / len(baseline_pairs), 2)
    return {
        "baseline_r4_pairs": len(baseline_pairs),
        "affected_r4_pairs": affected_pairs,
        "r4_disruption_rate_pct": rate_pct,
        "repeat_switch_pairs": repeat_switches,
        "coverage_loss_pairs": coverage_losses,
        "return_to_original_pairs": return_to_orig,
        "forced_moves": forced_moves,
        "avoidable_moves": avoidable_moves,
        "new_entrant_r4_pairs": len(new_entrants),
        "total_days_without_coverage": total_gap_days,
        "censored_first_visits": censored_first_visits,
        "details": details,
    }


def summarize_scenario_kpis(
    dataset: PlanningDataset,
    scenario_id: str = "BASELINE",
    as_of_date: Optional[str] = None,
    config: Optional[PlanningConfig] = None,
    window_start: Optional[str] = None,
    window_end: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute full summary KPI dictionary for API, CLI, reports, and Streamlit UI."""
    cfg = config or PlanningConfig()
    eval_date = as_of_date or cfg.planning_quarter
    w_start = window_start or eval_date
    w_end = window_end or (pd.Timestamp(w_start) + pd.offsets.QuarterEnd(0) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")

    rep_m = compute_rep_metrics(dataset, scenario_id=scenario_id, as_of_date=eval_date, config=cfg)
    active_reps = rep_m[rep_m["is_active"]]
    active_non_zero = active_reps[~active_reps["zero_capacity_flag"]]

    wl_stats = compute_index_and_spread(active_non_zero["planned_workload_hours"])
    util_stats = compute_index_and_spread(active_non_zero["utilization"])
    pot_stats = compute_index_and_spread(active_non_zero["opportunity_usd_qtr"])

    # Unassigned HCPs
    asgn_s = dataset.fact_assignments[dataset.fact_assignments["scenario_id"] == scenario_id]
    eval_ts = pd.Timestamp(eval_date)
    if not asgn_s.empty:
        st = pd.to_datetime(asgn_s["effective_from"])
        en = pd.to_datetime(asgn_s["effective_to"].fillna("2200-12-31"))
        active_asgn = asgn_s[(st <= eval_ts) & (eval_ts < en)]
        assigned_hcps = set(
            active_asgn[
                active_asgn["rep_id"].notna()
                & (active_asgn["rep_id"].astype(str) != "")
                & (active_asgn["rep_id"].astype(str) != "UNASSIGNED")
            ]["hcp_id"]
        )
    else:
        assigned_hcps = set()

    all_eligible = set(dataset.dim_hcps[dataset.dim_hcps["is_eligible"].fillna(True)]["hcp_id"])
    unassigned_ids = all_eligible - assigned_hcps
    unassigned_r4_hcps = dataset.dim_hcps[
        dataset.dim_hcps["hcp_id"].isin(unassigned_ids) & (dataset.dim_hcps["r_tier"] == "R4")
    ]
    missed_r4_visits = int(unassigned_r4_hcps["planned_visits_qtr"].sum())
    coverage_pct = round(100.0 * len(assigned_hcps & all_eligible) / len(all_eligible), 2) if all_eligible else 0.0

    # R4 disruption vs BASELINE
    b_asgn = dataset.fact_assignments[dataset.fact_assignments["scenario_id"] == "BASELINE"]
    disruption = compute_r4_disruption(
        baseline_assignments=b_asgn,
        scenario_assignments=asgn_s,
        hcps=dataset.dim_hcps,
        window_start=w_start,
        window_end=w_end,
        visit_logs=dataset.fact_visit_logs,
    )

    # Team breakdown
    team_summary = []
    for team, grp in rep_m.groupby("team_id"):
        g_act = grp[grp["is_active"] & (~grp["zero_capacity_flag"])]
        t_wl = compute_index_and_spread(g_act["planned_workload_hours"])
        team_summary.append(
            {
                "team_id": team,
                "active_reps": int(grp["is_active"].sum()),
                "total_fte": round(float(grp["fte"].sum()), 2),
                "total_capacity_hours": round(float(grp["available_field_hours"].sum()), 2),
                "assigned_hcps": int(grp["assigned_hcps"].sum()),
                "assigned_r4_hcps": int(grp["assigned_r4_hcps"].sum()),
                "total_workload_hours": round(float(grp["planned_workload_hours"].sum()), 2),
                "total_service_hours": round(float(grp["service_hours_qtr"].sum()), 2),
                "total_travel_hours": round(float(grp["estimated_travel_hours_qtr"].sum()), 2),
                "workload_cv": t_wl["pop_cv"],
                "overloaded_reps": int((grp["load_status"] == "Overloaded").sum()),
                "underloaded_reps": int((grp["load_status"] == "Underloaded").sum()),
            }
        )

    return {
        "scenario_id": scenario_id,
        "evaluation_date": eval_date,
        "total_reps": int(len(rep_m)),
        "active_reps": int(len(active_reps)),
        "zero_capacity_reps": int(rep_m["zero_capacity_flag"].sum()),
        "total_capacity_hours": round(float(rep_m["available_field_hours"].sum()), 2),
        "total_service_hours": round(float(rep_m["service_hours_qtr"].sum()), 2),
        "total_estimated_travel_hours": round(float(rep_m["estimated_travel_hours_qtr"].sum()), 2),
        "total_planned_workload_hours": round(float(rep_m["planned_workload_hours"].sum()), 2),
        "total_opportunity_usd_qtr": round(float(rep_m["opportunity_usd_qtr"].sum()), 2),
        "workload_mean": wl_stats["mean"],
        "workload_pop_std": wl_stats["pop_std"],
        "workload_cv": wl_stats["pop_cv"],
        "workload_p90_p10_gap": wl_stats["p90_p10_gap"],
        "utilization_mean": util_stats["mean"],
        "utilization_cv": util_stats["pop_cv"],
        "potential_mean": pot_stats["mean"],
        "potential_cv": pot_stats["pop_cv"],
        "overloaded_reps": int((rep_m["load_status"] == "Overloaded").sum()),
        "underloaded_reps": int((rep_m["load_status"] == "Underloaded").sum()),
        "eligible_hcps": int(len(all_eligible)),
        "assigned_hcps": int(len(assigned_hcps & all_eligible)),
        "unassigned_hcps": int(len(unassigned_ids)),
        "hcp_coverage_pct": coverage_pct,
        "missed_r4_visits": missed_r4_visits,
        "r4_disruption": disruption,
        "team_summary": team_summary,
    }
