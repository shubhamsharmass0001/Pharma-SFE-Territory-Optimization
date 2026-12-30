"""Versioned sfe_v1 exporter (for Project 2 integration) and Power BI clean export + DAX guide."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .config import DOCS_DIR, EXPORTS_DIR, PlanningConfig
from .model import PlanningDataset


SFE_V1_TERRITORIES_COLS = ["territory_id", "region"]
SFE_V1_PERIOD_COLS = [
    "territory_id",
    "quarter_start",
    "sales",
    "assigned_target",
    "market_potential",
    "capacity_hours",
    "planned_workload_hours",
    "competition_index",
    "as_of_date",
]


def validate_sfe_v1_frames(territories_df: pd.DataFrame, period_df: pd.DataFrame) -> Dict[str, Any]:
    """Validate sfe_v1 export schema, unique keys, FK integrity, ISO dates, and null-target rule."""
    errors: List[str] = []

    for c in SFE_V1_TERRITORIES_COLS:
        if c not in territories_df.columns:
            errors.append(f"territories.csv missing required column '{c}'")
    for c in SFE_V1_PERIOD_COLS:
        if c not in period_df.columns:
            errors.append(f"territory_period.csv missing required column '{c}'")

    if errors:
        return {"valid": False, "errors": errors}

    if territories_df["territory_id"].duplicated().any():
        errors.append("Duplicate territory_id in territories.csv")
    if period_df.duplicated(subset=["territory_id", "quarter_start"]).any():
        errors.append("Duplicate (territory_id, quarter_start) in territory_period.csv")

    orphans = set(period_df["territory_id"].astype(str)) - set(territories_df["territory_id"].astype(str))
    if orphans:
        errors.append(f"Orphan territory_id values in territory_period.csv: {sorted(orphans)[:5]}")

    sales = pd.to_numeric(period_df["sales"], errors="coerce")
    if sales.isna().any() or not sales.between(0, 1e12).all():
        errors.append("Sales must be numeric, present and between 0 and 1 trillion")
    if "currency" in period_df:
        codes = period_df.currency.astype("string").str.upper().str.strip()
        if codes.nunique() != 1 or not codes.str.fullmatch("[A-Z]{3}", na=False).all():
            errors.append("Expected one currency for all rows")
    # ISO quarter-start check
    q_dates = pd.to_datetime(period_df["quarter_start"], errors="coerce")
    if q_dates.isna().any():
        errors.append("Invalid date values in territory_period.quarter_start")
    elif not ((q_dates.dt.day == 1) & q_dates.dt.month.isin([1, 4, 7, 10])).all():
        errors.append("quarter_start dates must be quarter-start ISO dates (YYYY-01/04/07/10-01)")

    a_dates = pd.to_datetime(period_df["as_of_date"], errors="coerce")
    if a_dates.isna().any():
        errors.append("Invalid date values in territory_period.as_of_date")
    elif (a_dates > q_dates).any():
        errors.append("Planning cutoff is after quarter start")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "territories_rows": int(len(territories_df)),
        "territory_period_rows": int(len(period_df)),
        "quarters_count": int(period_df["quarter_start"].nunique()),
        "assigned_target_null_pct": round(float(period_df["assigned_target"].isna().mean() * 100.0), 2),
    }


def export_sfe_v1(
    dataset: PlanningDataset,
    out_dir: Path = EXPORTS_DIR / "sfe_v1",
    scenario_id: str = "BASELINE",
    config: Optional[PlanningConfig] = None,
) -> Dict[str, Any]:
    """Export standardized sfe_v1 package (baseline only by default; alternate scenarios in separate dirs)."""
    cfg = config or PlanningConfig()
    target_dir = out_dir if scenario_id == "BASELINE" else out_dir.parent / f"sfe_v1_{scenario_id.lower()}"
    target_dir.mkdir(parents=True, exist_ok=True)

    terr_out = dataset.dim_territories[SFE_V1_TERRITORIES_COLS].copy()
    terr_out["territory_id"] = terr_out["territory_id"].astype(str)
    terr_out["region"] = terr_out["region"].astype(str)
    terr_out = terr_out.sort_values("territory_id").reset_index(drop=True)

    tp = dataset.fact_territory_period.copy()
    synthetic = dataset.metadata.get("is_synthetic")
    currency = dataset.metadata.get("currency")
    if "currency" in tp:
        codes = tp.currency.astype("string").str.strip().str.upper()
        if codes.nunique() != 1 or not codes.str.fullmatch("[A-Z]{3}", na=False).all():
            raise ValueError("Use one currency per export.")
        if currency and currency != codes.iloc[0]:
            raise ValueError("Row currency conflicts with dataset metadata.")
        currency = codes.iloc[0]
    currency = currency or cfg.currency
    tp_out = tp[SFE_V1_PERIOD_COLS].copy()
    tp_out["territory_id"] = tp_out["territory_id"].astype(str)
    tp_out["quarter_start"] = pd.to_datetime(tp_out["quarter_start"]).dt.strftime("%Y-%m-%d")
    tp_out["as_of_date"] = pd.to_datetime(tp_out["as_of_date"]).dt.strftime("%Y-%m-%d")
    tp_out = tp_out.sort_values(["territory_id", "quarter_start"]).reset_index(drop=True)

    validation = validate_sfe_v1_frames(terr_out, tp_out)
    if not validation["valid"]:
        raise ValueError(f"sfe_v1 validation failed: {validation['errors']}")

    terr_path = target_dir / "territories.csv"
    tp_path = target_dir / "territory_period.csv"
    terr_out.to_csv(terr_path, index=False)
    tp_out.to_csv(tp_path, index=False)

    # Also write a compact sample (first 5 territories x 4 quarters)
    sample_dir = target_dir / "sample"
    sample_dir.mkdir(parents=True, exist_ok=True)
    sample_tids = terr_out["territory_id"].head(5).tolist()
    sample_qs = sorted(tp_out["quarter_start"].unique().tolist())[-4:]
    terr_out[terr_out["territory_id"].isin(sample_tids)].to_csv(sample_dir / "territories.csv", index=False)
    tp_out[tp_out["territory_id"].isin(sample_tids) & tp_out["quarter_start"].isin(sample_qs)].to_csv(
        sample_dir / "territory_period.csv", index=False
    )

    manifest = {
        "schema_version": "sfe_v1",
        "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scenario_id": scenario_id,
        "is_baseline_only": scenario_id == "BASELINE",
        "seed": dataset.metadata.get("seed", cfg.seed if synthetic else None),
        "currency": currency,
        "units": {
            "sales": currency,
            "assigned_target": currency,
            "market_potential": currency,
            "capacity_hours": "hours_per_quarter",
            "planned_workload_hours": "hours_per_quarter",
            "competition_index": "ratio_0_to_1",
        },
        "date_range": {
            "quarter_start_min": str(tp_out["quarter_start"].min()),
            "quarter_start_max": str(tp_out["quarter_start"].max()),
            "n_quarters": int(tp_out["quarter_start"].nunique()),
            "raw_source_coverage": dataset.metadata.get("raw_date_range"),
        },
        "sources": dataset.metadata.get("sources", {
            "observed_raw_synthetic": "Data/raw/*.csv (2023–2024 monthly sales/calls)",
            "simulated_backtest_history": "2021–2022 deterministic synthetic extension (fixed seed)",
        } if synthetic else {}),
        "simulation_flags": {
            "is_synthetic": synthetic,
            "assigned_target_simulated": False,
            "optimized_workload_is_history": False,
            "as_of_date_semantics": "Planning inputs available on or before as_of_date; realized sales available after quarter close",
        },
        "files": {
            "territories": "territories.csv",
            "territory_period": "territory_period.csv",
            "sample_territories": "sample/territories.csv",
            "sample_territory_period": "sample/territory_period.csv",
        },
        "validation": validation,
    }
    manifest_path = target_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "export_dir": str(target_dir),
        "manifest_path": str(manifest_path),
        "validation": validation,
        "manifest": manifest,
    }


def export_powerbi_package(
    dataset: PlanningDataset,
    rep_metrics: pd.DataFrame,
    territory_metrics: pd.DataFrame,
    out_dir: Path = EXPORTS_DIR / "powerbi",
    docs_dir: Path = DOCS_DIR,
) -> Path:
    """Export clean Power BI star-schema CSVs + DAX measures & relationship guide."""
    out_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    dataset.dim_territories.to_csv(out_dir / "dim_territories.csv", index=False)
    dataset.dim_teams.to_csv(out_dir / "dim_teams.csv", index=False)
    dataset.dim_reps.to_csv(out_dir / "dim_reps.csv", index=False)
    dataset.dim_hcps.to_csv(out_dir / "dim_hcps.csv", index=False)
    dataset.dim_products.to_csv(out_dir / "dim_products.csv", index=False)
    dataset.fact_assignments.to_csv(out_dir / "fact_assignments.csv", index=False)
    dataset.fact_rep_capacity.to_csv(out_dir / "fact_rep_capacity.csv", index=False)
    dataset.fact_sales.to_csv(out_dir / "fact_sales.csv", index=False)
    rep_metrics.to_csv(out_dir / "mart_rep_baseline_metrics.csv", index=False)
    territory_metrics.to_csv(out_dir / "mart_territory_baseline_metrics.csv", index=False)

    dax_guide = """# Power BI Integration Guide & DAX Measures

> **Note:** Power BI Desktop is not available on macOS, so this repository exports clean CSVs, schema relationships, and DAX measures ready to import. No fabricated `.pbix` file is included.

## 1. Import Steps
1. Open Power BI Desktop → **Get Data → Text/CSV**.
2. Load all CSVs from `exports/powerbi/`.
3. Keep existing `Data/analysis/*.csv` pages intact if refreshing the original workbook.

## 2. Star-Schema Relationships
| From Table (Many) | Column | To Table (One) | Cardinality | Cross Filter |
|---|---|---|---|---|
| `fact_assignments` | `hcp_id` | `dim_hcps` | `*:1` | Single |
| `fact_assignments` | `rep_id` | `dim_reps` | `*:1` | Single |
| `fact_assignments` | `team_id` | `dim_teams` | `*:1` | Single |
| `fact_assignments` | `territory_id` | `dim_territories` | `*:1` | Single |
| `fact_rep_capacity` | `rep_id` | `dim_reps` | `*:1` | Single |
| `fact_sales` | `territory_id` | `dim_territories` | `*:1` | Single |
| `fact_sales` | `product_id` | `dim_products` | `*:1` | Single |

> **Important:** Do **not** join `fact_sales` directly to `dim_hcps` on `territory_id` (prevents many-to-many sales inflation).

## 3. Core DAX Measures

```dax
Total Revenue USD = SUM(fact_sales[revenue_usd])

Available Field Hours = SUM(fact_rep_capacity[available_field_hours])

Planned Workload Hours = SUM(mart_rep_baseline_metrics[planned_workload_hours])

Avg Utilization % =
DIVIDE([Planned Workload Hours], [Available Field Hours], BLANK())

Workload Index =
VAR UnitWL = AVERAGE(mart_rep_baseline_metrics[planned_workload_hours])
VAR PeerMean = CALCULATE(AVERAGE(mart_rep_baseline_metrics[planned_workload_hours]), ALLSELECTED(dim_reps[rep_id]))
RETURN DIVIDE(UnitWL * 100, PeerMean, BLANK())

Overloaded Reps =
CALCULATE(COUNTROWS(mart_rep_baseline_metrics), mart_rep_baseline_metrics[load_status] = "Overloaded")

Underloaded Reps =
CALCULATE(COUNTROWS(mart_rep_baseline_metrics), mart_rep_baseline_metrics[load_status] = "Underloaded")

R4 HCP Count =
CALCULATE(COUNTROWS(dim_hcps), dim_hcps[r_tier] = "R4")

Unassigned HCPs = SUM(mart_territory_baseline_metrics[unassigned_hcps])
```
"""
    guide_path = docs_dir / "powerbi_guide.md"
    guide_path.write_text(dax_guide, encoding="utf-8")
    return out_dir

