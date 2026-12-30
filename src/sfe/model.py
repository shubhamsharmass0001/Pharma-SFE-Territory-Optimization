"""Dated Territory x Rep x HCP relational model, DuckDB SQL views, and integrity checks."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import pandas as pd

TABLE_NAMES = [
    "dim_territories",
    "dim_teams",
    "dim_reps",
    "dim_hcps",
    "dim_products",
    "fact_rep_capacity",
    "fact_assignments",
    "fact_temp_cover",
    "fact_vacancy_events",
    "fact_visit_logs",
    "fact_sales",
    "fact_territory_period",
]

TABLE_GRAINS: Dict[str, str] = {
    "dim_territories": "1 row per territory_id",
    "dim_teams": "1 row per team_id (scenario label)",
    "dim_reps": "1 row per rep_id (pseudonymous)",
    "dim_hcps": "1 row per hcp_id (pseudonymous)",
    "dim_products": "1 row per product_id",
    "fact_rep_capacity": "1 row per (scenario_id, rep_id, quarter_start)",
    "fact_assignments": "1 row per assignment event [effective_from, effective_to) per (scenario_id, hcp_id, team_id)",
    "fact_temp_cover": "1 row per temporary cover interval (separate from primary ownership)",
    "fact_vacancy_events": "1 row per vacancy/joiner/redeployment event",
    "fact_visit_logs": "1 row per call_id (observed rep-HCP interaction)",
    "fact_sales": "1 row per sale_id (never joined 1:M with HCPs)",
    "fact_territory_period": "1 row per (territory_id, quarter_start) for sfe_v1 export",
}


@dataclass
class PlanningDataset:
    """Immutable-friendly container for all planning dimensions and fact tables."""

    dim_territories: pd.DataFrame
    dim_teams: pd.DataFrame
    dim_reps: pd.DataFrame
    dim_hcps: pd.DataFrame
    dim_products: pd.DataFrame
    fact_rep_capacity: pd.DataFrame
    fact_assignments: pd.DataFrame
    fact_temp_cover: pd.DataFrame
    fact_vacancy_events: pd.DataFrame
    fact_visit_logs: pd.DataFrame
    fact_sales: pd.DataFrame
    fact_territory_period: pd.DataFrame
    metadata: Dict[str, Any] = field(default_factory=dict)

    def clone(self) -> "PlanningDataset":
        """Return a deep copy so scenarios never mutate the baseline."""
        return PlanningDataset(
            dim_territories=self.dim_territories.copy(deep=True),
            dim_teams=self.dim_teams.copy(deep=True),
            dim_reps=self.dim_reps.copy(deep=True),
            dim_hcps=self.dim_hcps.copy(deep=True),
            dim_products=self.dim_products.copy(deep=True),
            fact_rep_capacity=self.fact_rep_capacity.copy(deep=True),
            fact_assignments=self.fact_assignments.copy(deep=True),
            fact_temp_cover=self.fact_temp_cover.copy(deep=True),
            fact_vacancy_events=self.fact_vacancy_events.copy(deep=True),
            fact_visit_logs=self.fact_visit_logs.copy(deep=True),
            fact_sales=self.fact_sales.copy(deep=True),
            fact_territory_period=self.fact_territory_period.copy(deep=True),
            metadata=copy.deepcopy(self.metadata),
        )

    def save_csvs(self, out_dir: Path) -> List[Path]:
        """Persist all tables to CSV files in out_dir."""
        out_dir.mkdir(parents=True, exist_ok=True)
        written: List[Path] = []
        for name in TABLE_NAMES:
            df: pd.DataFrame = getattr(self, name)
            path = out_dir / f"{name}.csv"
            df.to_csv(path, index=False)
            written.append(path)
        return written

    @classmethod
    def load_csvs(cls, data_dir: Path, metadata: Optional[Dict[str, Any]] = None) -> "PlanningDataset":
        """Load a PlanningDataset from CSV files in data_dir."""
        kwargs: Dict[str, Any] = {}
        for name in TABLE_NAMES:
            path = data_dir / f"{name}.csv"
            if not path.exists():
                raise FileNotFoundError(f"Missing required planning table: {path}")
            kwargs[name] = pd.read_csv(path)
        kwargs["metadata"] = metadata or {}
        return cls(**kwargs)

    def to_duckdb(self, con: Optional[duckdb.DuckDBPyConnection] = None) -> duckdb.DuckDBPyConnection:
        """Load all tables into DuckDB and register reconciliation/analytics SQL views."""
        conn = con or duckdb.connect()
        for name in TABLE_NAMES:
            df: pd.DataFrame = getattr(self, name)
            conn.register(f"__tmp_{name}", df)
            conn.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM __tmp_{name}")
            conn.unregister(f"__tmp_{name}")
        register_sql_views(conn)
        return conn


def register_sql_views(con: duckdb.DuckDBPyConnection) -> None:
    """Create canonical SQL views that avoid many-to-many join fan-out."""
    con.execute(
        """
        CREATE OR REPLACE VIEW v_sales_by_territory_quarter AS
        SELECT
            territory_id,
            quarter_start,
            SUM(revenue_usd) AS sales,
            SUM(net_revenue_usd) AS net_sales,
            SUM(units_sold) AS units_sold,
            COUNT(*) AS sale_row_count
        FROM fact_sales
        GROUP BY territory_id, quarter_start;
        """
    )

    con.execute(
        """
        CREATE OR REPLACE VIEW v_active_assignments_latest AS
        SELECT
            a.scenario_id,
            a.hcp_id,
            a.team_id,
            a.rep_id,
            a.territory_id,
            a.effective_from,
            a.effective_to,
            a.is_locked,
            a.change_reason,
            h.r_tier,
            h.opportunity_score,
            h.planned_visits_qtr,
            h.planned_service_minutes_qtr
        FROM fact_assignments a
        JOIN dim_hcps h ON h.hcp_id = a.hcp_id
        WHERE a.is_primary = TRUE;
        """
    )

    con.execute(
        """
        CREATE OR REPLACE VIEW v_hcp_sales_guard AS
        SELECT
            t.territory_id,
            t.region,
            COALESCE(s.total_sales, 0.0) AS territory_sales_usd,
            COALESCE(h.hcp_count, 0) AS hcp_count,
            COALESCE(h.total_opportunity, 0.0) AS total_hcp_opportunity
        FROM dim_territories t
        LEFT JOIN (
            SELECT territory_id, SUM(revenue_usd) AS total_sales
            FROM fact_sales
            GROUP BY territory_id
        ) s ON s.territory_id = t.territory_id
        LEFT JOIN (
            SELECT territory_id, COUNT(*) AS hcp_count, SUM(opportunity_score) AS total_opportunity
            FROM dim_hcps
            GROUP BY territory_id
        ) h ON h.territory_id = t.territory_id;
        """
    )


def find_overlapping_assignments(assignments: pd.DataFrame, scenario_id: Optional[str] = None) -> pd.DataFrame:
    """Detect overlapping active primary assignments [effective_from, effective_to) for same (hcp_id, team_id).

    Half-open interval semantics: [start, end) overlaps [start2, end2) iff start < end2 and start2 < end.
    NULL/empty effective_to is treated as +infinity ('2200-12-31').
    """
    if assignments.empty:
        return pd.DataFrame(columns=["scenario_id", "hcp_id", "team_id", "rep_a", "rep_b", "window_a", "window_b"])

    df = assignments.copy()
    if scenario_id is not None and "scenario_id" in df.columns:
        df = df[df["scenario_id"] == scenario_id]
    if "is_primary" in df.columns:
        df = df[df["is_primary"].fillna(True).astype(bool)]
    # Exclude explicit unassigned placeholders from double-ownership check
    df = df[df["rep_id"].notna() & (df["rep_id"].astype(str) != "") & (df["rep_id"].astype(str) != "UNASSIGNED")]

    df["_start"] = pd.to_datetime(df["effective_from"])
    df["_end"] = pd.to_datetime(df["effective_to"].fillna("2200-12-31"))

    overlaps: List[Dict[str, Any]] = []
    group_cols = ["scenario_id", "hcp_id", "team_id"] if "scenario_id" in df.columns else ["hcp_id", "team_id"]
    for key, grp in df.groupby(group_cols):
        if len(grp) < 2:
            continue
        grp_sorted = grp.sort_values(["_start", "_end"]).reset_index(drop=True)
        for i in range(len(grp_sorted) - 1):
            a = grp_sorted.iloc[i]
            for j in range(i + 1, len(grp_sorted)):
                b = grp_sorted.iloc[j]
                if b["_start"] < a["_end"]:
                    overlaps.append(
                        {
                            "scenario_id": a.get("scenario_id", ""),
                            "hcp_id": a["hcp_id"],
                            "team_id": a["team_id"],
                            "rep_a": a["rep_id"],
                            "rep_b": b["rep_id"],
                            "window_a": f"[{a['_start'].date()}, {a['_end'].date()})",
                            "window_b": f"[{b['_start'].date()}, {b['_end'].date()})",
                        }
                    )
                else:
                    break
    return pd.DataFrame(overlaps)


def reconcile_sales(dataset: PlanningDataset, raw_sales_df: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
    """Verify territory-level sales aggregation equals raw/fact totals (no HCP fan-out)."""
    con = dataset.to_duckdb()
    fact_total = float(con.execute("SELECT COALESCE(SUM(revenue_usd), 0.0) FROM fact_sales").fetchone()[0])
    view_total = float(con.execute("SELECT COALESCE(SUM(territory_sales_usd), 0.0) FROM v_hcp_sales_guard").fetchone()[0])
    qtr_total = float(con.execute("SELECT COALESCE(SUM(sales), 0.0) FROM v_sales_by_territory_quarter").fetchone()[0])
    raw_total = float(raw_sales_df["revenue_usd"].sum()) if raw_sales_df is not None else fact_total
    territory_quarters = con.execute(
        "SELECT territory_id, quarter_start, sales FROM v_sales_by_territory_quarter"
    ).df()
    con.close()

    # Grand totals alone hide transfers between markets or reporting periods.
    def by_quarter(frame, amount):
        dates = frame["quarter_start"] if "quarter_start" in frame else frame["month"]
        quarter = pd.to_datetime(dates).dt.to_period("Q")
        keys = [frame["territory_id"].astype(str), quarter.rename("period")]
        grouped = frame.groupby(keys, dropna=False)[amount].agg(["sum", "size"])
        grouped["sum"] = grouped["sum"].astype(float)
        return grouped

    fact = by_quarter(dataset.fact_sales, "revenue_usd")
    view = by_quarter(territory_quarters, "sales")
    view_ok = fact["sum"].round(2).equals(view["sum"].round(2)) and view["size"].eq(1).all()
    raw_ok = True
    if raw_sales_df is not None:
        raw = by_quarter(raw_sales_df, "revenue_usd")
        raw_ok = raw.round(2).equals(fact.round(2))

    return {
        "territory_quarters_match": bool(view_ok and raw_ok),
        "raw_total_usd": round(raw_total, 2),
        "fact_sales_total_usd": round(fact_total, 2),
        "territory_view_total_usd": round(view_total, 2),
        "territory_quarter_view_total_usd": round(qtr_total, 2),
        "delta_fact_vs_raw": round(abs(fact_total - raw_total), 4),
        "delta_view_vs_fact": round(abs(view_total - fact_total), 4),
        "delta_qtr_vs_fact": round(abs(qtr_total - fact_total), 4),
        "reconciled": (
            bool(view_ok and raw_ok)
            and abs(fact_total - raw_total) < 0.05
            and abs(view_total - fact_total) < 0.05
            and abs(qtr_total - fact_total) < 0.05
        ),
    }


def get_active_assignments_on(
    assignments: pd.DataFrame,
    as_of_date: str,
    scenario_id: str = "BASELINE",
) -> pd.DataFrame:
    """Return active primary assignments on a specific date using [effective_from, effective_to)."""
    if assignments.empty:
        return assignments.copy()
    target = pd.Timestamp(as_of_date)
    df = assignments.copy()
    if "scenario_id" in df.columns:
        df = df[df["scenario_id"] == scenario_id]
    if "is_primary" in df.columns:
        df = df[df["is_primary"].fillna(True).astype(bool)]
    start = pd.to_datetime(df["effective_from"])
    end = pd.to_datetime(df["effective_to"].fillna("2200-12-31"))
    return df[(start <= target) & (target < end)].copy()


def capacity_on(dataset: PlanningDataset, scenario_id: str, as_of_date: str) -> pd.DataFrame:
    """Resolve staffing at a date without changing the scenario capacity snapshot."""
    rows = dataset.fact_rep_capacity
    cap = rows[rows.scenario_id == scenario_id].copy()
    events = dataset.fact_vacancy_events
    if events.empty or scenario_id == "BASELINE":
        return cap
    events = events[events.scenario_id == scenario_id]
    if events.empty:
        return cap
    day = pd.Timestamp(as_of_date)
    before = day < pd.to_datetime(events.effective_date)
    after = pd.to_datetime(events.end_date).le(day)
    restore = events.loc[(before | after) & events.event_type.ne("NEW_JOINER"), "rep_id"]
    if not restore.empty:
        original = rows[(rows.scenario_id == "BASELINE") & rows.rep_id.isin(restore)].copy()
        original["scenario_id"] = scenario_id
        cap = pd.concat([cap[~cap.rep_id.isin(restore)], original], ignore_index=True)
    future = events.loc[before & events.event_type.eq("NEW_JOINER"), "rep_id"]
    cap.loc[cap.rep_id.isin(future), ["is_active", "available_field_hours", "fte"]] = [False, 0.0, 0.0]
    return cap
