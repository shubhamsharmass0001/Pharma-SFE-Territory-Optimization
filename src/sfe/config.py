"""Central configuration and adjustable demo assumptions for Pharma SFE planning."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_DIR = REPO_ROOT / "Data" / "raw"
LEGACY_ANALYSIS_DIR = REPO_ROOT / "Data" / "analysis"
GENERATED_DATA_DIR = REPO_ROOT / "Data" / "generated"
IMPORTS_DIR = REPO_ROOT / "Data" / "imports"
EXPORTS_DIR = REPO_ROOT / "exports"
REPORTS_DIR = REPO_ROOT / "reports"
DOCS_DIR = REPO_ROOT / "docs"

# Scenario team labels ONLY (not real company structure or data)
TEAM_LABELS: List[str] = ["PAIN-1", "OTC-1", "OTC GEN", "Vertex"]
ACTIVE_BASELINE_TEAMS: List[str] = ["PAIN-1", "OTC-1", "OTC GEN"]

# Illustrative tier quantile thresholds (frozen across scenario comparisons)
TIER_QUANTILES: Dict[str, float] = {
    "R4": 0.80,  # Top 20%
    "R3": 0.50,  # Next 30%
    "R2": 0.20,  # Next 30%
    "R1": 0.00,  # Bottom 20%
}

# Illustrative quarterly visit cadence and minutes per visit by tier
DEFAULT_VISIT_CADENCE_PER_QUARTER: Dict[str, int] = {
    "R4": 6,  # ~2 visits/month
    "R3": 3,  # ~1 visit/month
    "R2": 2,  # bi-monthly+
    "R1": 1,  # quarterly
}

DEFAULT_MINUTES_PER_VISIT: Dict[str, float] = {
    "R4": 35.0,
    "R3": 28.0,
    "R2": 22.0,
    "R1": 18.0,
}

# Default team opportunity weights (transparent, adjustable)
OPPORTUNITY_WEIGHT_RX: float = 0.65
OPPORTUNITY_WEIGHT_POTENTIAL: float = 0.35

# Default travel approximation (fictional planar km, not road routing)
DEFAULT_TRAVEL_SPEED_KMH: float = 35.0
DEFAULT_TRAVEL_DETOUR_FACTOR: float = 1.25  # Manhattan/road factor over Euclidean distance
DEFAULT_TRIPS_PER_VISIT_RATIO: float = 0.5  # Clustered visits: ~1 round trip leg per 2 visits


@dataclass
class PlanningConfig:
    """Configurable planning assumptions shared across CLI, API, and UI."""

    seed: int = 42
    n_territories: int = 50
    n_reps: int = 80
    n_hcps: int = 500
    n_quarters: int = 16
    start_quarter: str = "2021-01-01"
    planning_quarter: str = "2025-01-01"
    as_of_date: str = "2024-12-31"
    currency: str = "USD"

    # Capacity assumptions (per quarter)
    working_days_per_quarter: float = 62.0
    hours_per_day: float = 7.5
    default_leave_days: float = 3.0
    default_non_field_hours: float = 48.0  # admin, meetings, training

    # Utilization thresholds (editable)
    overload_utilization_threshold: float = 1.00
    underload_utilization_threshold: float = 0.65
    max_utilization_limit: float = 1.15
    max_travel_share: float = 0.35

    # Travel assumptions
    travel_speed_kmh: float = DEFAULT_TRAVEL_SPEED_KMH
    travel_detour_factor: float = DEFAULT_TRAVEL_DETOUR_FACTOR
    trips_per_visit_ratio: float = DEFAULT_TRIPS_PER_VISIT_RATIO

    # Tier cadence & duration
    visit_cadence: Dict[str, int] = field(
        default_factory=lambda: dict(DEFAULT_VISIT_CADENCE_PER_QUARTER)
    )
    minutes_per_visit: Dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_MINUTES_PER_VISIT)
    )

    # Opportunity score weights (pre-planning prescribing volume + addressable potential)
    weight_rx: float = OPPORTUNITY_WEIGHT_RX
    weight_potential: float = OPPORTUNITY_WEIGHT_POTENTIAL

    # Handover SLA business days
    handover_temp_cover_days: int = 2
    handover_outgoing_brief_days: int = 3
    handover_ack_days: int = 5
    handover_first_visit_days: int = 20
    handover_closure_days: int = 25

    # Default solver parameters
    solver_time_limit_seconds: float = 10.0


# Optimizer preset weight profiles
OPTIMIZER_PRESETS: Dict[str, Dict[str, float]] = {
    "low_disruption": {
        "workload_dev": 1.0,
        "potential_dev": 0.4,
        "travel": 0.3,
        "move_cost": 4.0,
        "r4_move_multiplier": 6.0,
    },
    "balanced": {
        "workload_dev": 2.5,
        "potential_dev": 1.0,
        "travel": 0.6,
        "move_cost": 2.0,
        "r4_move_multiplier": 4.0,
    },
    "workload_first": {
        "workload_dev": 5.0,
        "potential_dev": 1.5,
        "travel": 0.5,
        "move_cost": 0.6,
        "r4_move_multiplier": 2.5,
    },
}


# Field provenance dictionary for UI & documentation
DATA_DICTIONARY = [
    {"table": "dim_territories", "field": "territory_id", "provenance": "Observed", "description": "Pseudonymous territory identifier from bundled synthetic source"},
    {"table": "dim_territories", "field": "region", "provenance": "Observed", "description": "Geographic region grouping from source dataset"},
    {"table": "dim_territories", "field": "market_potential_index", "provenance": "Observed", "description": "Relative territory potential index (1–100) from source dataset"},
    {"table": "dim_territories", "field": "x_km, y_km", "provenance": "Simulated", "description": "Fictional planar coordinates (km) for distance/travel modeling (NOT US/Russian geography)"},
    {"table": "dim_teams", "field": "team_id", "provenance": "Simulated", "description": "Scenario label only (PAIN-1, OTC-1, OTC GEN, Vertex)"},
    {"table": "dim_reps", "field": "rep_id", "provenance": "Observed/Pseudonymous", "description": "Pseudonymous rep ID (R001..R080); raw Faker names excluded"},
    {"table": "dim_reps", "field": "team_id", "provenance": "Simulated", "description": "Initial baseline team assignment"},
    {"table": "dim_hcps", "field": "hcp_id", "provenance": "Observed/Pseudonymous", "description": "Pseudonymous HCP ID (H0001..H0500); raw Faker names excluded"},
    {"table": "dim_hcps", "field": "monthly_rx_volume", "provenance": "Observed", "description": "Pre-planning prescribing volume from source physicians table"},
    {"table": "dim_hcps", "field": "opportunity_score", "provenance": "Derived", "description": "Normalized weighted blend of pre-planning Rx volume and addressable potential"},
    {"table": "dim_hcps", "field": "r_tier", "provenance": "Derived", "description": "Illustrative frozen tier (R4 top 20%, R3 next 30%, R2 next 30%, R1 bottom 20%)"},
    {"table": "fact_rep_capacity", "field": "available_field_hours", "provenance": "Derived", "description": "(working_days - leave_days) * hours_per_day - non_field_hours (no double deductions)"},
    {"table": "fact_assignments", "field": "effective_from, effective_to", "provenance": "Simulated", "description": "Half-open interval [effective_from, effective_to) tracking primary ownership history"},
    {"table": "fact_sales", "field": "revenue_usd", "provenance": "Observed", "description": "Territory/rep/product sales reconciled to Data/raw/sales.csv"},
    {"table": "territory_period (sfe_v1)", "field": "assigned_target", "provenance": "Observed/Null", "description": "Null by default unless explicitly simulated"},
    {"table": "territory_period (sfe_v1)", "field": "sales", "provenance": "Simulated (16Q demo)", "description": "Deterministic 16-quarter sales series for forecasting backtests (separate from 24M raw coverage)"},
]

