"""Deterministic synthetic planning data generator extending the bundled Data/raw dataset.

- Uses pseudonymous IDs only (no Faker names in planning tables).
- Clearly separates Observed (Data/raw), Derived, and Simulated fields.
- Never presents US source states as Russian operational data; generates fictional planar coordinates.
- Produces a 16-quarter territory_period series for sfe_v1 backtesting separately from the 24-month raw coverage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import (
    ACTIVE_BASELINE_TEAMS,
    GENERATED_DATA_DIR,
    RAW_DATA_DIR,
    TEAM_LABELS,
    PlanningConfig,
)
from .model import PlanningDataset


# Regional cluster centers on a fictional 600 x 400 km planning grid
REGION_CENTERS: Dict[str, Tuple[float, float]] = {
    "Northeast": (480.0, 320.0),
    "Southeast": (460.0, 110.0),
    "Midwest": (310.0, 260.0),
    "Southwest": (220.0, 100.0),
    "West": (110.0, 190.0),
    "Northwest": (120.0, 340.0),
}


def compute_opportunity_and_tiers(
    hcps: pd.DataFrame,
    config: PlanningConfig,
) -> pd.DataFrame:
    """Compute transparent normalized opportunity score and frozen R1–R4 tiers.

    Normalization: min-max scaling to [0, 100] with safe zero-range fallback.
    Tie handling: deterministic sort by (opportunity_score DESC, hcp_id ASC) before quantile cut.
    Missing values: filled with median (0.0 if entire column is missing).
    """
    df = hcps.copy()

    def _minmax_100(series: pd.Series) -> pd.Series:
        s = pd.to_numeric(series, errors="coerce")
        med = float(s.median()) if s.notna().any() else 0.0
        s = s.fillna(med)
        lo, hi = float(s.min()), float(s.max())
        if hi <= lo:
            return pd.Series(50.0, index=s.index)
        return (s - lo) / (hi - lo) * 100.0

    rx_norm = _minmax_100(df["monthly_rx_volume"])
    pot_norm = _minmax_100(df["addressable_potential_raw"])

    w_sum = config.weight_rx + config.weight_potential
    w_rx = config.weight_rx / w_sum if w_sum > 0 else 0.5
    w_pot = config.weight_potential / w_sum if w_sum > 0 else 0.5

    df["rx_score_norm"] = np.round(rx_norm, 2)
    df["potential_score_norm"] = np.round(pot_norm, 2)
    df["opportunity_score"] = np.round(w_rx * rx_norm + w_pot * pot_norm, 2)

    # Deterministic tie-breaking: rank descending by score, ascending by hcp_id
    ordered = df.sort_values(["opportunity_score", "hcp_id"], ascending=[False, True]).index
    n = len(df)
    tiers = pd.Series("R1", index=df.index)
    r4_cut = int(round(0.20 * n))
    r3_cut = int(round(0.50 * n))
    r2_cut = int(round(0.80 * n))
    if n > 0:
        tiers.loc[ordered[:r4_cut]] = "R4"
        tiers.loc[ordered[r4_cut:r3_cut]] = "R3"
        tiers.loc[ordered[r3_cut:r2_cut]] = "R2"
        tiers.loc[ordered[r2_cut:]] = "R1"
    df["r_tier"] = tiers

    # Derived planned quarterly service demand (tier cadence × minutes)
    df["planned_visits_qtr"] = df["r_tier"].map(config.visit_cadence).astype(int)
    df["minutes_per_visit"] = df["r_tier"].map(config.minutes_per_visit).astype(float)
    df["planned_service_minutes_qtr"] = np.round(
        df["planned_visits_qtr"] * df["minutes_per_visit"], 1
    )
    df["planned_service_hours_qtr"] = np.round(df["planned_service_minutes_qtr"] / 60.0, 3)
    return df


def _quarter_start_str(date_series: pd.Series) -> pd.Series:
    dt = pd.to_datetime(date_series)
    q = dt.dt.to_period("Q").dt.start_time
    return q.dt.strftime("%Y-%m-%d")


def _build_dim_teams() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "team_id": "PAIN-1",
                "team_label": "PAIN-1 (Scenario Label)",
                "team_type": "Baseline",
                "specialty_focus": "Pain & CNS",
                "is_active_baseline": True,
                "description": "Primary baseline specialty team used for attrition scenario demo",
            },
            {
                "team_id": "OTC-1",
                "team_label": "OTC-1 (Scenario Label)",
                "team_type": "Baseline",
                "specialty_focus": "Consumer / OTC Core",
                "is_active_baseline": True,
                "description": "Donor team 1 for illustrative Vertex carve-out scenario",
            },
            {
                "team_id": "OTC GEN",
                "team_label": "OTC GEN (Scenario Label)",
                "team_type": "Baseline",
                "specialty_focus": "OTC Generalist",
                "is_active_baseline": True,
                "description": "Donor team 2 for illustrative Vertex carve-out scenario",
            },
            {
                "team_id": "Vertex",
                "team_label": "Vertex (Scenario Label)",
                "team_type": "Scenario Carve-out",
                "specialty_focus": "Focused OTC / Launch",
                "is_active_baseline": False,
                "description": "Target carve-out team populated only in Vertex redeployment scenarios",
            },
        ]
    )


def _generate_fallback_raw(config: PlanningConfig) -> Dict[str, pd.DataFrame]:
    """Fallback pure-synthetic generator if Data/raw/*.csv is absent."""
    rng = np.random.default_rng(config.seed)
    regions = list(REGION_CENTERS.keys())
    terr_ids = [f"T{i:03d}" for i in range(1, config.n_territories + 1)]
    territories = pd.DataFrame(
        {
            "territory_id": terr_ids,
            "region": rng.choice(regions, size=config.n_territories),
            "state": ["FICT"] * config.n_territories,
            "market_potential_index": np.round(rng.beta(2, 2, config.n_territories) * 90 + 10, 1),
            "urban_index": np.round(np.clip(rng.normal(0.6, 0.2, config.n_territories), 0.2, 1.0), 2),
            "competitor_intensity": np.round(rng.uniform(0.3, 0.9, config.n_territories), 2),
            "num_target_hcps": rng.integers(80, 300, size=config.n_territories),
            "population_000s": rng.integers(150, 2500, size=config.n_territories),
        }
    )

    products = pd.DataFrame(
        [
            {"product_id": "P001", "name": "Cardivex", "therapeutic_area": "Cardiology", "launch_year": 2019, "list_price": 420, "market_share_pct": 0.28, "market_growth_rate": 0.04, "bcg_quadrant": "Cash Cow"},
            {"product_id": "P002", "name": "NeuroPrime", "therapeutic_area": "Neurology", "launch_year": 2021, "list_price": 680, "market_share_pct": 0.18, "market_growth_rate": 0.22, "bcg_quadrant": "Star"},
            {"product_id": "P003", "name": "OncoClear", "therapeutic_area": "Oncology", "launch_year": 2020, "list_price": 1250, "market_share_pct": 0.12, "market_growth_rate": 0.31, "bcg_quadrant": "Star"},
            {"product_id": "P004", "name": "PulmoShield", "therapeutic_area": "Respiratory", "launch_year": 2018, "list_price": 310, "market_share_pct": 0.31, "market_growth_rate": 0.02, "bcg_quadrant": "Cash Cow"},
            {"product_id": "P005", "name": "DiabeCare", "therapeutic_area": "Endocrinology", "launch_year": 2022, "list_price": 290, "market_share_pct": 0.08, "market_growth_rate": 0.18, "bcg_quadrant": "Question Mark"},
            {"product_id": "P006", "name": "ImmunoBoost", "therapeutic_area": "Immunology", "launch_year": 2017, "list_price": 890, "market_share_pct": 0.05, "market_growth_rate": 0.06, "bcg_quadrant": "Dog"},
        ]
    )

    rep_ids = [f"R{i:03d}" for i in range(1, config.n_reps + 1)]
    rep_terrs = [terr_ids[i % config.n_territories] for i in range(config.n_reps)]
    reps = pd.DataFrame(
        {
            "rep_id": rep_ids,
            "territory_id": rep_terrs,
            "region": [territories.loc[territories["territory_id"] == t, "region"].iloc[0] for t in rep_terrs],
            "experience_years": rng.integers(1, 18, size=config.n_reps),
            "hire_date": pd.to_datetime("2018-01-01") + pd.to_timedelta(rng.integers(0, 1800, config.n_reps), unit="D"),
            "education": rng.choice(["B.Pharm", "MBA", "B.Sc", "M.Sc"], size=config.n_reps),
            "productivity_score": np.round(np.clip(rng.normal(0.65, 0.2, config.n_reps), 0.2, 1.0), 2),
        }
    )

    hcp_ids = [f"H{i:04d}" for i in range(1, config.n_hcps + 1)]
    hcp_terrs = rng.choice(terr_ids, size=config.n_hcps)
    physicians = pd.DataFrame(
        {
            "hcp_id": hcp_ids,
            "territory_id": hcp_terrs,
            "specialty": rng.choice(["Cardiologist", "Neurologist", "General Practitioner", "Internist", "Pulmonologist"], size=config.n_hcps),
            "prescriber_tier": rng.choice(["A", "B", "C"], size=config.n_hcps, p=[0.2, 0.35, 0.45]),
            "monthly_rx_volume": rng.integers(5, 110, size=config.n_hcps),
            "years_in_practice": rng.integers(2, 35, size=config.n_hcps),
            "hospital_affiliation": rng.choice(["Academic", "Community", "Private Practice", "Group Practice"], size=config.n_hcps),
            "digital_engagement": rng.choice(["High", "Medium", "Low"], size=config.n_hcps),
        }
    )

    # Minimal 24M sales & calls fallback
    months = pd.date_range("2023-01-01", periods=24, freq="MS")
    sales_rows = []
    for idx, t in enumerate(terr_ids):
        mpi = float(territories.loc[idx, "market_potential_index"])
        r_id = rep_terrs.index(t)
        rep_id = rep_ids[r_id]
        for m in months:
            rev = round(float(mpi * rng.uniform(120, 260)), 2)
            sales_rows.append(
                {
                    "sale_id": f"S{len(sales_rows)+1:06d}",
                    "rep_id": rep_id,
                    "territory_id": t,
                    "product_id": "P001",
                    "month": m.strftime("%Y-%m-%d"),
                    "year": m.year,
                    "month_num": m.month,
                    "units_sold": max(1, int(rev / 420)),
                    "revenue_usd": rev,
                    "discount_pct": 0.08,
                    "net_revenue_usd": round(rev * 0.92, 2),
                }
            )
    sales = pd.DataFrame(sales_rows)

    call_rows = []
    for i in range(min(2000, config.n_hcps * 4)):
        h = physicians.iloc[i % config.n_hcps]
        m = months[i % len(months)]
        call_rows.append(
            {
                "call_id": f"C{i+1:07d}",
                "rep_id": rep_ids[i % config.n_reps],
                "hcp_id": h["hcp_id"],
                "territory_id": h["territory_id"],
                "product_promoted": "P001",
                "call_date": m.strftime("%Y-%m-%d"),
                "month": m.strftime("%Y-%m-%d"),
                "year": m.year,
                "month_num": m.month,
                "channel": "In-Person Visit",
                "call_outcome": "Positive - Interest Shown",
                "converted": bool(i % 4 == 0),
                "call_duration_min": 25,
                "samples_dropped": True,
            }
        )
    call_logs = pd.DataFrame(call_rows)

    return {
        "territories": territories,
        "products": products,
        "reps": reps,
        "physicians": physicians,
        "sales": sales,
        "call_logs": call_logs,
    }


def _load_source_tables(raw_dir: Path, config: PlanningConfig) -> Tuple[Dict[str, pd.DataFrame], bool]:
    required = ["territories.csv", "products.csv", "reps.csv", "physicians.csv", "sales.csv", "call_logs.csv"]
    if all((raw_dir / f).exists() for f in required):
        return (
            {
                "territories": pd.read_csv(raw_dir / "territories.csv"),
                "products": pd.read_csv(raw_dir / "products.csv"),
                "reps": pd.read_csv(raw_dir / "reps.csv"),
                "physicians": pd.read_csv(raw_dir / "physicians.csv"),
                "sales": pd.read_csv(raw_dir / "sales.csv"),
                "call_logs": pd.read_csv(raw_dir / "call_logs.csv"),
            },
            True,
        )
    return _generate_fallback_raw(config), False


def build_planning_dataset(
    config: Optional[PlanningConfig] = None,
    raw_dir: Path = RAW_DATA_DIR,
    save_to: Optional[Path] = GENERATED_DATA_DIR,
) -> PlanningDataset:
    """Build the complete dated Territory x Rep x HCP PlanningDataset deterministically."""
    cfg = config or PlanningConfig()
    rng = np.random.default_rng(cfg.seed)

    raw, used_bundled_raw = _load_source_tables(raw_dir, cfg)

    # ── 1. dim_territories (fictional planar coordinates, NOT US/Russian geography) ──
    terr = raw["territories"].copy()
    xs, ys = [], []
    for _, row in terr.iterrows():
        cx, cy = REGION_CENTERS.get(row["region"], (300.0, 200.0))
        xs.append(round(float(np.clip(rng.normal(cx, 55.0), 10.0, 590.0)), 2))
        ys.append(round(float(np.clip(rng.normal(cy, 40.0), 10.0, 390.0)), 2))
    terr["x_km"] = xs
    terr["y_km"] = ys
    terr["coord_provenance"] = "Simulated fictional grid"
    # Keep state explicitly tagged as source-only legacy column
    if "state" in terr.columns:
        terr = terr.rename(columns={"state": "legacy_source_state_code"})
    terr = terr.sort_values("territory_id").reset_index(drop=True)

    # ── 2. dim_teams ──
    teams = _build_dim_teams()

    # ── 3. dim_products ──
    products = raw["products"].copy().sort_values("product_id").reset_index(drop=True)

    # ── 4. dim_reps (pseudonymous only; strip raw Faker names) ──
    reps_raw = raw["reps"].copy().sort_values("rep_id").reset_index(drop=True)
    if "rep_name" in reps_raw.columns:
        reps_raw = reps_raw.drop(columns=["rep_name"])
    # Ensure every baseline team gets a balanced realistic share of reps (~27/27/26 for 80 reps)
    team_choices = [ACTIVE_BASELINE_TEAMS[i % len(ACTIVE_BASELINE_TEAMS)] for i in range(len(reps_raw))]
    rng.shuffle(team_choices)
    reps_raw["team_id"] = team_choices
    # Assign home territory coordinates (with small rep offset)
    terr_lookup = terr.set_index("territory_id")[["x_km", "y_km", "region"]].to_dict("index")
    # Ensure reps' home region matches their territory
    reps_raw["home_x_km"] = [
        round(float(terr_lookup[t]["x_km"] + rng.normal(0, 6.0)), 2) for t in reps_raw["territory_id"]
    ]
    reps_raw["home_y_km"] = [
        round(float(terr_lookup[t]["y_km"] + rng.normal(0, 6.0)), 2) for t in reps_raw["territory_id"]
    ]
    reps_raw["is_active"] = True
    reps_raw["fte"] = 1.0
    reps_raw["ramp_factor"] = 1.0
    reps_raw["eligible_teams"] = [
        "PAIN-1" if t == "PAIN-1" else "OTC-1|OTC GEN|Vertex" for t in reps_raw["team_id"]
    ]
    reps_raw["hire_date"] = pd.to_datetime(reps_raw["hire_date"]).dt.strftime("%Y-%m-%d")

    # ── 5. dim_hcps (pseudonymous only; strip raw Faker names) ──
    hcps_raw = raw["physicians"].copy().sort_values("hcp_id").reset_index(drop=True)
    if "hcp_name" in hcps_raw.columns:
        hcps_raw = hcps_raw.drop(columns=["hcp_name"])
    terr_mpi = terr.set_index("territory_id")["market_potential_index"].to_dict()
    hcps_raw["x_km"] = [
        round(float(np.clip(terr_lookup[t]["x_km"] + rng.normal(0, 14.0), 5.0, 595.0)), 2)
        for t in hcps_raw["territory_id"]
    ]
    hcps_raw["y_km"] = [
        round(float(np.clip(terr_lookup[t]["y_km"] + rng.normal(0, 14.0), 5.0, 395.0)), 2)
        for t in hcps_raw["territory_id"]
    ]
    hcps_raw["region"] = [terr_lookup[t]["region"] for t in hcps_raw["territory_id"]]
    # Pre-planning addressable potential combines territory potential + specialty/Rx proxy
    hcps_raw["addressable_potential_raw"] = np.round(
        hcps_raw["monthly_rx_volume"].astype(float) * 0.6
        + hcps_raw["territory_id"].map(terr_mpi).astype(float) * 0.8
        + rng.uniform(5.0, 25.0, size=len(hcps_raw)),
        2,
    )
    # Assign primary baseline team (PAIN-1 gets ~1/3, OTC-1 ~1/3, OTC GEN ~1/3)
    hcp_teams = [ACTIVE_BASELINE_TEAMS[i % len(ACTIVE_BASELINE_TEAMS)] for i in range(len(hcps_raw))]
    rng.shuffle(hcp_teams)
    hcps_raw["team_id"] = hcp_teams
    hcps_raw["eligible_for_vertex"] = hcps_raw["team_id"].isin(["OTC-1", "OTC GEN"]) & (
        rng.random(len(hcps_raw)) < 0.42
    )
    hcps_raw["is_eligible"] = True
    hcps_raw["is_locked"] = False
    # Lock a small realistic subset of high-value R4 HCPs (top 10% of R4 after tiering)
    hcps = compute_opportunity_and_tiers(hcps_raw, cfg)
    r4_ids = hcps[hcps["r_tier"] == "R4"]["hcp_id"].sort_values().tolist()
    locked_subset = set(r4_ids[: max(1, len(r4_ids) // 10)])
    hcps["is_locked"] = hcps["hcp_id"].isin(locked_subset)
    # Additive HCP opportunity value (USD/quarter proxy — never duplicated territory sales)
    hcps["opportunity_usd_qtr"] = np.round(hcps["opportunity_score"] * 420.0, 2)
    hcps["tier_provenance"] = "Derived (frozen across scenarios)"

    # ── 6. fact_rep_capacity (1 row per scenario_id, rep_id, quarter_start) ──
    cap_rows = []
    for _, rep in reps_raw.iterrows():
        wd = cfg.working_days_per_quarter
        leave = float(np.round(np.clip(rng.normal(cfg.default_leave_days, 1.5), 0.0, 10.0), 1))
        non_field = float(np.round(np.clip(rng.normal(cfg.default_non_field_hours, 8.0), 28.0, 80.0), 1))
        gross_hours = (wd - leave) * cfg.hours_per_day
        avail = max(0.0, round(gross_hours - non_field, 2))
        cap_rows.append(
            {
                "scenario_id": "BASELINE",
                "rep_id": rep["rep_id"],
                "team_id": rep["team_id"],
                "territory_id": rep["territory_id"],
                "quarter_start": cfg.planning_quarter,
                "working_days": wd,
                "leave_days": leave,
                "hours_per_day": cfg.hours_per_day,
                "non_field_hours": non_field,
                "fte": 1.0,
                "ramp_factor": 1.0,
                "available_field_hours": avail,
                "is_active": True,
                "capacity_provenance": "Simulated",
            }
        )
    fact_rep_capacity = pd.DataFrame(cap_rows)

    # ── 7. fact_assignments (dated, non-overlapping [effective_from, effective_to)) ──
    # Assign HCPs within each team to reps of that team, preferring same region/near distance
    # while preserving mild realistic baseline imbalance (weighted by home proximity + mild skew).
    assign_rows = []
    rep_coords = reps_raw.set_index("rep_id")[["home_x_km", "home_y_km", "territory_id", "team_id", "region"]].to_dict("index")
    for team in ACTIVE_BASELINE_TEAMS:
        team_reps = reps_raw[reps_raw["team_id"] == team].sort_values("rep_id").reset_index(drop=True)
        team_hcps = hcps[hcps["team_id"] == team].sort_values("hcp_id").reset_index(drop=True)
        if team_reps.empty or team_hcps.empty:
            continue
        # Mild intentional imbalance factor per rep to mirror realistic legacy territory drift
        bias = rng.lognormal(mean=0.0, sigma=0.45, size=len(team_reps))
        rep_load_count = np.zeros(len(team_reps), dtype=float)
        rx = team_reps["home_x_km"].to_numpy()
        ry = team_reps["home_y_km"].to_numpy()
        for _, h in team_hcps.iterrows():
            dist = np.hypot(rx - float(h["x_km"]), ry - float(h["y_km"]))
            # Nearest + slight legacy drift so baseline has real imbalance to diagnose & optimize
            score = dist + rep_load_count * 12.0 * bias
            chosen_idx = int(np.argmin(score))
            chosen_rep = team_reps.iloc[chosen_idx]
            rep_load_count[chosen_idx] += float(h["planned_service_hours_qtr"])
            assign_rows.append(
                {
                    "assignment_id": f"A{len(assign_rows)+1:05d}",
                    "scenario_id": "BASELINE",
                    "hcp_id": h["hcp_id"],
                    "team_id": team,
                    "rep_id": chosen_rep["rep_id"],
                    "territory_id": h["territory_id"],
                    "effective_from": "2024-01-01",
                    "effective_to": pd.NA,
                    "is_primary": True,
                    "is_locked": bool(h["is_locked"]),
                    "change_reason": "BASELINE_INITIAL",
                    "is_forced": False,
                    "last_contact_date": "2024-12-15",
                }
            )
    fact_assignments = pd.DataFrame(assign_rows)

    # Update last_contact_date from actual call_logs where available
    calls_raw = raw["call_logs"].copy()
    calls_raw["call_date"] = pd.to_datetime(calls_raw["call_date"]).dt.strftime("%Y-%m-%d")
    calls_raw["quarter_start"] = _quarter_start_str(calls_raw["call_date"])
    last_calls = calls_raw.groupby("hcp_id")["call_date"].max().to_dict()
    fact_assignments["last_contact_date"] = fact_assignments["hcp_id"].map(last_calls).fillna("2024-11-30")

    # Separate empty temp cover & vacancy logs at baseline (populated by scenarios)
    fact_temp_cover = pd.DataFrame(
        columns=[
            "cover_id", "scenario_id", "hcp_id", "team_id", "temp_rep_id",
            "effective_from", "effective_to", "reason",
        ]
    )
    fact_vacancy_events = pd.DataFrame(
        columns=[
            "event_id", "scenario_id", "rep_id", "team_id", "event_type",
            "effective_date", "end_date", "ramp_curve", "notes",
        ]
    )

    # ── 8. fact_sales & fact_visit_logs (reconciled to raw) ──
    sales_raw = raw["sales"].copy()
    sales_raw["month"] = pd.to_datetime(sales_raw["month"]).dt.strftime("%Y-%m-%d")
    sales_raw["quarter_start"] = _quarter_start_str(sales_raw["month"])
    fact_sales = sales_raw

    fact_visit_logs = calls_raw

    # ── 9. fact_territory_period (16 quarters for sfe_v1 Project 2 integration) ──
    # Separately preserves actual source coverage flags (2023-2024 = Observed raw; 2021-2022 = Simulated)
    quarters = pd.date_range(cfg.start_quarter, periods=cfg.n_quarters, freq="QS")
    obs_sales_q = (
        fact_sales.groupby(["territory_id", "quarter_start"])["revenue_usd"]
        .sum()
        .to_dict()
    )
    # Planned workload & capacity per territory from baseline assignments
    asgn_cap = fact_assignments.merge(
        hcps[["hcp_id", "planned_service_hours_qtr", "opportunity_usd_qtr"]], on="hcp_id", how="left"
    )
    terr_planned_wl = asgn_cap.groupby("territory_id")["planned_service_hours_qtr"].sum().to_dict()
    terr_rep_cap = fact_rep_capacity.groupby("territory_id")["available_field_hours"].sum().to_dict()
    # Ensure territories with 0 assigned reps still show 0.0 capacity clearly
    terr_periods = []
    for _, t_row in terr.iterrows():
        tid = t_row["territory_id"]
        mpi = float(t_row["market_potential_index"])
        comp = float(t_row["competitor_intensity"])
        base_q_sales = float(mpi * 2400.0 * (1.0 - 0.35 * comp))
        base_wl = float(terr_planned_wl.get(tid, 0.0))
        base_cap = float(terr_rep_cap.get(tid, 0.0))
        for q_idx, q_start in enumerate(quarters):
            qs = q_start.strftime("%Y-%m-%d")
            q_end = (q_start + pd.offsets.QuarterEnd(0)).strftime("%Y-%m-%d")
            # as_of_date = 1 day before quarter start (planning inputs available before quarter begins)
            as_of = (q_start - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            if (tid, qs) in obs_sales_q:
                q_sales = round(float(obs_sales_q[(tid, qs)]), 2)
                sales_src = "observed_raw_synthetic"
            elif q_start.year in (2023, 2024):
                # Preserve exact zero-sales observed reality for the 10 zero-rep territories
                q_sales = 0.0
                sales_src = "observed_raw_synthetic"
            else:
                seasonal = 1.0 + 0.07 * np.sin(2 * np.pi * (q_idx % 4) / 4.0)
                trend = 1.0 + 0.015 * q_idx
                noise = float(rng.normal(1.0, 0.06))
                q_sales = round(max(0.0, base_q_sales * seasonal * trend * noise), 2)
                sales_src = "simulated_backtest_history"

            # Add slight historical noise to capacity/planned workload outside planning quarter
            terr_periods.append(
                {
                    "territory_id": tid,
                    "quarter_start": qs,
                    "quarter_end": q_end,
                    "sales": q_sales,
                    "assigned_target": pd.NA,  # Null by default unless explicitly simulated
                    "market_potential": round(float(mpi * 8500.0 / 4.0), 2),
                    "capacity_hours": round(base_cap, 2),
                    "planned_workload_hours": round(base_wl, 2),
                    "competition_index": round(comp, 3),
                    "as_of_date": as_of,
                    "sales_realized_available_date": (q_start + pd.offsets.QuarterEnd(0) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                    "sales_provenance": sales_src,
                }
            )
    fact_territory_period = pd.DataFrame(terr_periods)

    metadata = {
        "schema_version": "sfe_v1",
        "seed": cfg.seed,
        "currency": cfg.currency,
        "used_bundled_raw": used_bundled_raw,
        "planning_quarter": cfg.planning_quarter,
        "as_of_date": cfg.as_of_date,
        "raw_date_range": f"{fact_sales['month'].min()} .. {fact_sales['month'].max()}",
        "sfe_v1_quarter_range": f"{quarters[0].strftime('%Y-%m-%d')} .. {quarters[-1].strftime('%Y-%m-%d')}",
        "n_territories": int(len(terr)),
        "n_reps": int(len(reps_raw)),
        "n_hcps": int(len(hcps)),
        "n_quarters": int(len(quarters)),
        "tier_definition": "R4 top 20%, R3 next 30%, R2 next 30%, R1 bottom 20% (illustrative, frozen across scenarios)",
        "team_labels_note": "PAIN-1, OTC-1, OTC GEN, Vertex are scenario labels only",
        "geography_note": "Fictional planar coordinates (km); NOT US or Russian operational data",
        "is_synthetic": True,
    }

    ds = PlanningDataset(
        dim_territories=terr,
        dim_teams=teams,
        dim_reps=reps_raw,
        dim_hcps=hcps,
        dim_products=products,
        fact_rep_capacity=fact_rep_capacity,
        fact_assignments=fact_assignments,
        fact_temp_cover=fact_temp_cover,
        fact_vacancy_events=fact_vacancy_events,
        fact_visit_logs=fact_visit_logs,
        fact_sales=fact_sales,
        fact_territory_period=fact_territory_period,
        metadata=metadata,
    )

    if save_to is not None:
        ds.save_csvs(save_to)
        (save_to / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return ds

