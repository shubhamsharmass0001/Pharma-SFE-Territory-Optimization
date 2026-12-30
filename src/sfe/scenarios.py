"""Scenario simulator: immutable baseline + isolated copies for staffing shocks & Vertex carve-out.

Supported scenario types:
- RESIGNATION
- TEMPORARY_VACANCY
- NEW_JOINER (with configurable ramp-up curve)
- REDUCED_HEADCOUNT
- TERRITORY_REDISTRIBUTION (boundary change)
- VERTEX_REDEPLOYMENT (carve-out from OTC-1 & OTC GEN into Vertex with strict reconciliation)
- PAIN1_ATTRITION (ready-to-run PAIN-1 attrition example)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from .config import PlanningConfig
from .metrics import compute_available_field_hours
from .model import PlanningDataset, get_active_assignments_on


@dataclass
class ScenarioSpec:
    scenario_id: str
    scenario_type: str
    name: str
    effective_date: str = "2025-01-01"
    end_date: Optional[str] = None
    selected_reps: List[str] = field(default_factory=list)
    team_id: Optional[str] = None
    new_joiner_count: int = 1
    ramp_factor: float = 0.50
    ramp_curve: List[float] = field(default_factory=lambda: [0.25, 0.50, 0.75, 1.00])
    locked_hcps: List[str] = field(default_factory=list)
    max_utilization_limit: Optional[float] = None
    max_travel_share: Optional[float] = None
    vertex_reps_from_otc1: int = 4
    vertex_reps_from_otc_gen: int = 4
    vertex_hcps_from_otc1: int = 28
    vertex_hcps_from_otc_gen: int = 28
    boundary_changes: Dict[str, str] = field(default_factory=dict)  # hcp_id -> new territory_id
    notes: str = ""


def _clone_baseline_rows(dataset: PlanningDataset, scenario_id: str) -> None:
    """Create isolated scenario copies of fact_rep_capacity and fact_assignments from BASELINE."""
    # Remove any prior rows for this scenario_id to ensure isolation
    dataset.fact_rep_capacity = dataset.fact_rep_capacity[
        dataset.fact_rep_capacity["scenario_id"] != scenario_id
    ].copy()
    dataset.fact_assignments = dataset.fact_assignments[
        dataset.fact_assignments["scenario_id"] != scenario_id
    ].copy()
    dataset.fact_vacancy_events = dataset.fact_vacancy_events[
        dataset.fact_vacancy_events["scenario_id"] != scenario_id
    ].copy()
    dataset.fact_temp_cover = dataset.fact_temp_cover[
        dataset.fact_temp_cover["scenario_id"] != scenario_id
    ].copy()

    cap_b = dataset.fact_rep_capacity[dataset.fact_rep_capacity["scenario_id"] == "BASELINE"].copy()
    cap_b["scenario_id"] = scenario_id
    dataset.fact_rep_capacity = pd.concat([dataset.fact_rep_capacity, cap_b], ignore_index=True)

    asgn_b = dataset.fact_assignments[dataset.fact_assignments["scenario_id"] == "BASELINE"].copy()
    asgn_b["scenario_id"] = scenario_id
    asgn_b["assignment_id"] = scenario_id + "_BASE_" + asgn_b["assignment_id"].astype(str)
    dataset.fact_assignments = pd.concat([dataset.fact_assignments, asgn_b], ignore_index=True)
    dataset.fact_assignments["effective_to"] = dataset.fact_assignments["effective_to"].astype("object")


def _vacate_reps(
    dataset: PlanningDataset,
    scenario_id: str,
    rep_ids: List[str],
    effective_date: str,
    event_type: str,
    end_date: Optional[str] = None,
    notes: str = "",
) -> List[str]:
    """Mark selected reps inactive on effective_date and unassign their active HCPs (closing intervals cleanly)."""
    eff_ts = pd.Timestamp(effective_date)
    vacated_hcps: List[str] = []

    # 1. Update scenario capacity (zero out capacity for inactive rep)
    cap_mask = (dataset.fact_rep_capacity["scenario_id"] == scenario_id) & (
        dataset.fact_rep_capacity["rep_id"].isin(rep_ids)
    )
    dataset.fact_rep_capacity.loc[cap_mask, "is_active"] = False
    dataset.fact_rep_capacity.loc[cap_mask, "available_field_hours"] = 0.0
    dataset.fact_rep_capacity.loc[cap_mask, "fte"] = 0.0

    # Split each affected interval into original, vacancy and return segments.
    asgn = dataset.fact_assignments.copy()
    new_rows = []
    affected = asgn[(asgn.scenario_id == scenario_id) & asgn.rep_id.isin(rep_ids)]
    for idx, row in affected.iterrows():
        start = pd.Timestamp(row.effective_from)
        stop = pd.Timestamp(row.effective_to) if pd.notna(row.effective_to) else pd.Timestamp.max
        vacancy_start = max(start, eff_ts)
        vacancy_end = min(stop, pd.Timestamp(end_date)) if end_date else stop
        if vacancy_start >= vacancy_end:
            continue
        vacated_hcps.append(row.hcp_id)
        vacancy = dict(row, rep_id="UNASSIGNED", is_forced=True, change_reason=event_type,
                       effective_from=vacancy_start.date().isoformat(),
                       effective_to=end_date if vacancy_end < stop else row.effective_to)
        if start < vacancy_start:
            asgn.at[idx, "effective_to"] = vacancy["effective_from"]
            new_rows.append(dict(vacancy, assignment_id=f"{row.assignment_id}_VAC"))
        else:
            asgn.loc[idx] = vacancy
        if vacancy_end < stop:
            new_rows.append(dict(row, assignment_id=f"{row.assignment_id}_RETURN",
                                 effective_from=end_date, change_reason="RETURN_FROM_VACANCY"))
    if new_rows:
        asgn = pd.concat([asgn, pd.DataFrame(new_rows)], ignore_index=True)
    dataset.fact_assignments = asgn

    # 3. Record vacancy events
    rep_teams = dataset.dim_reps.set_index("rep_id")["team_id"].to_dict()
    ev_rows = [
        {
            "event_id": f"EV_{scenario_id}_{i+1:03d}",
            "scenario_id": scenario_id,
            "rep_id": r,
            "team_id": rep_teams.get(r, ""),
            "event_type": event_type,
            "effective_date": effective_date,
            "end_date": end_date or pd.NA,
            "ramp_curve": "",
            "notes": notes,
        }
        for i, r in enumerate(rep_ids)
    ]
    dataset.fact_vacancy_events = pd.concat(
        [dataset.fact_vacancy_events, pd.DataFrame(ev_rows)], ignore_index=True
    )
    return vacated_hcps


def _reconcile_vertex_carveout(
    pre_cap: pd.DataFrame,
    post_cap: pd.DataFrame,
    pre_asgn: pd.DataFrame,
    post_asgn: pd.DataFrame,
    eval_date: str,
) -> Dict[str, Any]:
    """Verify conservation of headcount, capacity, and HCPs across OTC-1, OTC GEN, and Vertex."""
    teams = ["OTC-1", "OTC GEN", "Vertex"]
    eff_ts = pd.Timestamp(eval_date)

    def _active(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        st = pd.to_datetime(df["effective_from"])
        en = pd.to_datetime(df["effective_to"].fillna("2200-12-31"))
        return df[(st <= eff_ts) & (eff_ts < en)]

    pre_a = _active(pre_asgn)
    post_a = _active(post_asgn)

    team_breakdown = []
    for t in teams:
        pc = pre_cap[pre_cap["team_id"] == t]
        qc = post_cap[post_cap["team_id"] == t]
        pa = pre_a[pre_a["team_id"] == t]
        qa = post_a[post_a["team_id"] == t]
        team_breakdown.append(
            {
                "team_id": t,
                "pre_reps": int(pc["is_active"].sum()) if not pc.empty else 0,
                "post_reps": int(qc["is_active"].sum()) if not qc.empty else 0,
                "pre_capacity_hours": round(float(pc["available_field_hours"].sum()), 2) if not pc.empty else 0.0,
                "post_capacity_hours": round(float(qc["available_field_hours"].sum()), 2) if not qc.empty else 0.0,
                "pre_hcps": int(pa["hcp_id"].nunique()) if not pa.empty else 0,
                "post_hcps": int(qa["hcp_id"].nunique()) if not qa.empty else 0,
            }
        )

    pre_reps_tot = sum(r["pre_reps"] for r in team_breakdown)
    post_reps_tot = sum(r["post_reps"] for r in team_breakdown)
    pre_cap_tot = round(sum(r["pre_capacity_hours"] for r in team_breakdown), 2)
    post_cap_tot = round(sum(r["post_capacity_hours"] for r in team_breakdown), 2)
    pre_hcp_tot = sum(r["pre_hcps"] for r in team_breakdown)
    post_hcp_tot = sum(r["post_hcps"] for r in team_breakdown)

    # Check no rep supplies capacity to more than one team
    dup_rep_teams = int(post_cap.groupby("rep_id")["team_id"].nunique().gt(1).sum())
    donor_retention_ok = all(
        r["post_reps"] > 0 and r["post_hcps"] > 0
        for r in team_breakdown
        if r["team_id"] in ("OTC-1", "OTC GEN")
    )

    return {
        "teams": team_breakdown,
        "pre_total_reps": pre_reps_tot,
        "post_total_reps": post_reps_tot,
        "pre_total_capacity_hours": pre_cap_tot,
        "post_total_capacity_hours": post_cap_tot,
        "pre_total_hcps": pre_hcp_tot,
        "post_total_hcps": post_hcp_tot,
        "duplicate_rep_team_capacity_count": dup_rep_teams,
        "donor_teams_retain_coverage": donor_retention_ok,
        "conserved": (
            pre_reps_tot == post_reps_tot
            and abs(pre_cap_tot - post_cap_tot) < 0.01
            and pre_hcp_tot == post_hcp_tot
            and dup_rep_teams == 0
            and donor_retention_ok
        ),
    }


def apply_scenario(
    baseline: PlanningDataset,
    spec: ScenarioSpec,
    config: Optional[PlanningConfig] = None,
) -> Tuple[PlanningDataset, Dict[str, Any]]:
    """Return an isolated PlanningDataset clone with the scenario applied (baseline untouched)."""
    cfg = config or PlanningConfig()
    if spec.scenario_id.upper() == "BASELINE":
        raise ValueError("The baseline is immutable.")
    start = date.fromisoformat(spec.effective_date)
    if start.isoformat() != spec.effective_date or not 1678 <= start.year < 2200:
        raise ValueError("Use a planning date in YYYY-MM-DD format before 2200.")
    if spec.end_date is not None:
        end = date.fromisoformat(spec.end_date)
        if spec.scenario_type.upper() != "TEMPORARY_VACANCY" or end <= start or end.isoformat() != spec.end_date or end.year >= 2200:
            raise ValueError("Only a temporary vacancy can have a return date, after its start and before 2200.")
    if spec.scenario_type.upper() == "TEMPORARY_VACANCY" and not spec.end_date:
        raise ValueError("A temporary vacancy needs a return date.")
    if not set(spec.selected_reps).issubset(baseline.dim_reps.rep_id) or len(set(spec.selected_reps)) != len(spec.selected_reps):
        raise ValueError("Select distinct, known representatives.")
    if spec.team_id is not None and spec.team_id not in set(baseline.dim_teams.team_id):
        raise ValueError("Unknown team.")
    if not 1 <= spec.new_joiner_count <= 10 or not 0.1 <= spec.ramp_factor <= 1:
        raise ValueError("Invalid new joiner count or ramp factor.")
    if not set(spec.locked_hcps + list(spec.boundary_changes)).issubset(baseline.dim_hcps.hcp_id):
        raise ValueError("Unknown provider.")
    if not set(spec.boundary_changes.values()).issubset(baseline.dim_territories.territory_id):
        raise ValueError("Unknown territory.")
    active = get_active_assignments_on(baseline.fact_assignments, spec.effective_date)
    if active.empty:
        raise ValueError("No baseline assignments exist on the selected date.")
    ds = baseline.clone()
    sid = spec.scenario_id
    _clone_baseline_rows(ds, sid)

    # Apply explicit locks if requested
    if spec.locked_hcps:
        mask = (ds.fact_assignments["scenario_id"] == sid) & (
            ds.fact_assignments["hcp_id"].isin(spec.locked_hcps)
        )
        ds.fact_assignments.loc[mask, "is_locked"] = True

    info: Dict[str, Any] = {
        "scenario_id": sid,
        "scenario_type": spec.scenario_type,
        "name": spec.name,
        "effective_date": spec.effective_date,
        "notes": spec.notes,
    }

    stype = spec.scenario_type.upper()

    if stype in ("PAIN1_ATTRITION", "RESIGNATION", "TEMPORARY_VACANCY", "REDUCED_HEADCOUNT"):
        reps_to_vacate = list(spec.selected_reps)
        if not reps_to_vacate and stype == "PAIN1_ATTRITION":
            # Ready-to-run PAIN-1 attrition: pick top 3 highest-loaded active PAIN-1 reps deterministically
            pain_reps = ds.dim_reps[ds.dim_reps["team_id"] == "PAIN-1"]["rep_id"].tolist()
            b_asgn = ds.fact_assignments[
                (ds.fact_assignments["scenario_id"] == "BASELINE")
                & (ds.fact_assignments["team_id"] == "PAIN-1")
            ]
            top_reps = b_asgn["rep_id"].value_counts().index.tolist()
            reps_to_vacate = [r for r in top_reps if r in pain_reps][:3]
        elif not reps_to_vacate:
            raise ValueError("Select at least one representative.")

        vacated_hcps = _vacate_reps(
            ds,
            scenario_id=sid,
            rep_ids=reps_to_vacate,
            effective_date=spec.effective_date,
            event_type=stype,
            end_date=spec.end_date,
            notes=spec.notes or f"{stype} affecting {len(reps_to_vacate)} reps",
        )
        info["vacated_reps"] = reps_to_vacate
        info["vacated_hcp_count"] = len(vacated_hcps)

    elif stype == "NEW_JOINER":
        target_team = spec.team_id or "PAIN-1"
        n_new = spec.new_joiner_count
        new_ids = [f"RN{sid[-3:]}{i+1:02d}" for i in range(n_new)]
        # Pick representative coordinates from target team
        team_reps = ds.dim_reps[ds.dim_reps["team_id"] == target_team]
        ref_row = team_reps.iloc[0] if not team_reps.empty else ds.dim_reps.iloc[0]
        new_dim_rows = []
        new_cap_rows = []
        new_ev_rows = []
        for idx, rid in enumerate(new_ids):
            avail = compute_available_field_hours(
                working_days=cfg.working_days_per_quarter,
                leave_days=0.0,
                hours_per_day=cfg.hours_per_day,
                non_field_hours=cfg.default_non_field_hours,
                fte=1.0,
                ramp_factor=spec.ramp_factor,
            )
            new_dim_rows.append(
                {
                    "rep_id": rid,
                    "territory_id": ref_row["territory_id"],
                    "region": ref_row["region"],
                    "experience_years": 1,
                    "hire_date": spec.effective_date,
                    "education": "B.Pharm",
                    "productivity_score": 0.50,
                    "team_id": target_team,
                    "home_x_km": float(ref_row["home_x_km"]) + idx * 8.0,
                    "home_y_km": float(ref_row["home_y_km"]) + idx * 5.0,
                    "is_active": True,
                    "fte": 1.0,
                    "ramp_factor": spec.ramp_factor,
                    "eligible_teams": target_team,
                }
            )
            new_cap_rows.append(
                {
                    "scenario_id": sid,
                    "rep_id": rid,
                    "team_id": target_team,
                    "territory_id": ref_row["territory_id"],
                    "quarter_start": cfg.planning_quarter,
                    "working_days": cfg.working_days_per_quarter,
                    "leave_days": 0.0,
                    "hours_per_day": cfg.hours_per_day,
                    "non_field_hours": cfg.default_non_field_hours,
                    "fte": 1.0,
                    "ramp_factor": spec.ramp_factor,
                    "available_field_hours": avail,
                    "is_active": True,
                    "capacity_provenance": "Simulated (new joiner ramp-up)",
                }
            )
            new_ev_rows.append(
                {
                    "event_id": f"EV_{sid}_{idx+1:03d}",
                    "scenario_id": sid,
                    "rep_id": rid,
                    "team_id": target_team,
                    "event_type": "NEW_JOINER",
                    "effective_date": spec.effective_date,
                    "end_date": pd.NA,
                    "ramp_curve": ",".join(str(x) for x in spec.ramp_curve),
                    "notes": f"New joiner ramp_factor={spec.ramp_factor}",
                }
            )
        ds.dim_reps = pd.concat([ds.dim_reps, pd.DataFrame(new_dim_rows)], ignore_index=True)
        ds.fact_rep_capacity = pd.concat([ds.fact_rep_capacity, pd.DataFrame(new_cap_rows)], ignore_index=True)
        ds.fact_vacancy_events = pd.concat([ds.fact_vacancy_events, pd.DataFrame(new_ev_rows)], ignore_index=True)
        info["new_joiner_reps"] = new_ids
        info["ramp_factor"] = spec.ramp_factor

    elif stype == "VERTEX_REDEPLOYMENT":
        # Snapshot pre-carve-out for strict conservation check
        pre_cap = ds.fact_rep_capacity[
            (ds.fact_rep_capacity["scenario_id"] == sid)
            & (ds.fact_rep_capacity["team_id"].isin(["OTC-1", "OTC GEN", "Vertex"]))
        ].copy()
        pre_asgn = ds.fact_assignments[
            (ds.fact_assignments["scenario_id"] == sid)
            & (ds.fact_assignments["team_id"].isin(["OTC-1", "OTC GEN", "Vertex"]))
        ].copy()

        # A lock protects both the owner and the provider's team.
        active = get_active_assignments_on(pre_asgn, spec.effective_date, sid)
        locked = active[active.is_locked.fillna(False)]
        def donors(team, requested):
            pool = pre_cap[(pre_cap.team_id == team) & pre_cap.is_active]
            free = pool[~pool.rep_id.isin(locked.rep_id)]
            if requested < 0 or requested >= len(pool) or requested > len(free):
                raise ValueError(f"Cannot transfer {requested} reps from {team} while preserving locks and donor coverage.")
            return sorted(free.rep_id)[:requested]

        moved_reps_otc1 = donors("OTC-1", spec.vertex_reps_from_otc1)
        moved_reps_otcg = donors("OTC GEN", spec.vertex_reps_from_otc_gen)
        moved_reps = moved_reps_otc1 + moved_reps_otcg

        # Move rep team & capacity strictly once from donor team to Vertex
        cap_mask = (ds.fact_rep_capacity["scenario_id"] == sid) & (
            ds.fact_rep_capacity["rep_id"].isin(moved_reps)
        )
        ds.fact_rep_capacity.loc[cap_mask, "team_id"] = "Vertex"

        eligible = ds.dim_hcps.loc[ds.dim_hcps.eligible_for_vertex.fillna(False), "hcp_id"]
        def providers(team, requested):
            pool = active[active.team_id == team]
            free = pool[pool.hcp_id.isin(eligible) & ~pool.hcp_id.isin(locked.hcp_id)]
            if requested < 0 or requested >= len(pool) or requested > len(free):
                raise ValueError(f"Cannot transfer {requested} providers from {team} while preserving locks and donor coverage.")
            return sorted(free.hcp_id)[:requested]

        moved_hcps_otc1 = providers("OTC-1", spec.vertex_hcps_from_otc1)
        moved_hcps_otcg = providers("OTC GEN", spec.vertex_hcps_from_otc_gen)
        if not moved_reps and (moved_hcps_otc1 or moved_hcps_otcg):
            raise ValueError("Transfer representatives to cover Vertex providers.")
        moved_hcps = moved_hcps_otc1 + moved_hcps_otcg

        # Close old donor team primary intervals cleanly at effective_date and open Vertex intervals
        eff_ts = pd.Timestamp(spec.effective_date)
        asgn = ds.fact_assignments.copy()
        new_rows = []
        moved_set = set(moved_hcps)
        moved_rep_set = set(moved_reps)
        v_idx = 0

        for idx, row in asgn[asgn["scenario_id"] == sid].iterrows():
            st = pd.Timestamp(row["effective_from"])
            en = pd.Timestamp("2200-12-31") if pd.isna(row["effective_to"]) else pd.Timestamp(row["effective_to"])
            if not (st <= eff_ts < en):
                continue
            if row["hcp_id"] in moved_set:
                new_rep = moved_reps[v_idx % len(moved_reps)] if moved_reps else "UNASSIGNED"
                v_idx += 1
                if st == eff_ts:
                    asgn.loc[idx, "team_id"] = "Vertex"
                    asgn.loc[idx, "rep_id"] = new_rep
                    asgn.loc[idx, "change_reason"] = "VERTEX_REDEPLOYMENT"
                    asgn.loc[idx, "is_forced"] = True
                else:
                    asgn.loc[idx, "effective_to"] = eff_ts.strftime("%Y-%m-%d")
                    new_rows.append(
                        {
                            "assignment_id": f"{sid}_VX_{len(new_rows)+1:05d}",
                            "scenario_id": sid,
                            "hcp_id": row["hcp_id"],
                            "team_id": "Vertex",
                            "rep_id": new_rep,
                            "territory_id": row["territory_id"],
                            "effective_from": eff_ts.strftime("%Y-%m-%d"),
                            "effective_to": pd.NA,
                            "is_primary": True,
                            "is_locked": bool(row.get("is_locked", False)),
                            "change_reason": "VERTEX_REDEPLOYMENT",
                            "is_forced": True,
                            "last_contact_date": row.get("last_contact_date", ""),
                        }
                    )
            elif row["rep_id"] in moved_rep_set:
                # Rep moved out of donor team: HCP stays in donor team, becomes UNASSIGNED pending rebalance
                if st == eff_ts:
                    asgn.loc[idx, "rep_id"] = "UNASSIGNED"
                    asgn.loc[idx, "change_reason"] = "DONOR_REP_TRANSFERRED"
                    asgn.loc[idx, "is_forced"] = True
                else:
                    asgn.loc[idx, "effective_to"] = eff_ts.strftime("%Y-%m-%d")
                    new_rows.append(
                        {
                            "assignment_id": f"{sid}_DN_{len(new_rows)+1:05d}",
                            "scenario_id": sid,
                            "hcp_id": row["hcp_id"],
                            "team_id": row["team_id"],
                            "rep_id": "UNASSIGNED",
                            "territory_id": row["territory_id"],
                            "effective_from": eff_ts.strftime("%Y-%m-%d"),
                            "effective_to": pd.NA,
                            "is_primary": True,
                            "is_locked": bool(row.get("is_locked", False)),
                            "change_reason": "DONOR_REP_TRANSFERRED",
                            "is_forced": True,
                            "last_contact_date": row.get("last_contact_date", ""),
                        }
                    )
        if new_rows:
            asgn = pd.concat([asgn, pd.DataFrame(new_rows)], ignore_index=True)
        ds.fact_assignments = asgn

        post_cap = ds.fact_rep_capacity[
            (ds.fact_rep_capacity["scenario_id"] == sid)
            & (ds.fact_rep_capacity["team_id"].isin(["OTC-1", "OTC GEN", "Vertex"]))
        ].copy()
        post_asgn = ds.fact_assignments[
            (ds.fact_assignments["scenario_id"] == sid)
            & (ds.fact_assignments["team_id"].isin(["OTC-1", "OTC GEN", "Vertex"]))
        ].copy()

        reconciliation = _reconcile_vertex_carveout(
            pre_cap=pre_cap,
            post_cap=post_cap,
            pre_asgn=pre_asgn,
            post_asgn=post_asgn,
            eval_date=spec.effective_date,
        )
        if not reconciliation["conserved"]:
            raise ValueError("Vertex transfer failed staffing or coverage checks.")
        info["moved_reps_otc1"] = moved_reps_otc1
        info["moved_reps_otc_gen"] = moved_reps_otcg
        info["moved_hcps_otc1_count"] = len(moved_hcps_otc1)
        info["moved_hcps_otc_gen_count"] = len(moved_hcps_otcg)
        info["vertex_reconciliation"] = reconciliation

    elif stype == "TERRITORY_REDISTRIBUTION":
        # Boundary change example: move specified HCPs (or a small geographic border cluster) to new territory_id
        changes = dict(spec.boundary_changes)
        if not changes:
            # Deterministic default: pick first 6 HCPs from highest-count territory and move to nearest neighbor territory
            t_counts = ds.dim_hcps["territory_id"].value_counts()
            src_terr = t_counts.index[0]
            t_df = ds.dim_territories.set_index("territory_id")
            sx, sy = float(t_df.loc[src_terr, "x_km"]), float(t_df.loc[src_terr, "y_km"])
            others = t_df.drop(index=src_terr)
            dists = ((others["x_km"] - sx) ** 2 + (others["y_km"] - sy) ** 2) ** 0.5
            dst_terr = dists.idxmin()
            sample_hcps = ds.dim_hcps[ds.dim_hcps["territory_id"] == src_terr]["hcp_id"].head(6).tolist()
            changes = {h: dst_terr for h in sample_hcps}

        ledger = ds.fact_assignments
        active = get_active_assignments_on(ledger, spec.effective_date, sid)
        new_rows = []
        for idx, row in active[active.hcp_id.isin(changes)].iterrows():
            updated = dict(row, territory_id=changes[row.hcp_id], change_reason="BOUNDARY_CHANGE")
            if pd.Timestamp(row.effective_from) == pd.Timestamp(spec.effective_date):
                ledger.loc[idx] = updated
            else:
                ledger.at[idx, "effective_to"] = spec.effective_date
                new_rows.append(dict(updated, assignment_id=f"{row.assignment_id}_MOVE", effective_from=spec.effective_date))
        if new_rows:
            ds.fact_assignments = pd.concat([ledger, pd.DataFrame(new_rows)], ignore_index=True)
        info["boundary_changes"] = changes

    else:
        raise ValueError(f"Unsupported scenario_type: '{spec.scenario_type}'")

    return ds, info


# Ready-to-run scenario presets
def build_default_scenarios() -> List[ScenarioSpec]:
    return [
        ScenarioSpec(
            scenario_id="SCEN_PAIN1_ATTR",
            scenario_type="PAIN1_ATTRITION",
            name="PAIN-1 Attrition (3 High-Load Reps)",
            effective_date="2025-01-01",
            team_id="PAIN-1",
            notes="Ready-to-run attrition shock on top 3 highest-load PAIN-1 reps.",
        ),
        ScenarioSpec(
            scenario_id="SCEN_VERTEX_CARVE",
            scenario_type="VERTEX_REDEPLOYMENT",
            name="Vertex Carve-out (OTC-1 & OTC GEN → Vertex)",
            effective_date="2025-01-01",
            vertex_reps_from_otc1=4,
            vertex_reps_from_otc_gen=4,
            vertex_hcps_from_otc1=25,
            vertex_hcps_from_otc_gen=25,
            notes="Transfers 8 reps and 50 eligible HCPs from OTC-1 & OTC GEN into Vertex with full reconciliation.",
        ),
        ScenarioSpec(
            scenario_id="SCEN_BOUNDARY",
            scenario_type="TERRITORY_REDISTRIBUTION",
            name="Territory Boundary Redistribution",
            effective_date="2025-01-01",
            notes="Reassigns a border cluster of HCPs to the nearest adjacent territory.",
        ),
    ]
