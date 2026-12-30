"""CSV/XLSX importer with explicit column aliases, fuzzy suggestions, preview, and validation.

- Original files are never modified.
- Ambiguous matches require explicit user confirmation before accepting.
- Reports rejected rows and exact reasons.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

try:
    from rapidfuzz import fuzz, process

    HAS_RAPIDFUZZ = True
except ImportError:
    import difflib

    HAS_RAPIDFUZZ = False


# Canonical schemas & explicit aliases for each supported table
CANONICAL_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "territories": {
        "pk": ["territory_id"],
        "required": ["territory_id", "region"],
        "optional": ["market_potential_index", "competitor_intensity", "urban_index", "x_km", "y_km"],
        "numeric_ranges": {
            "market_potential_index": (0.0, 100.0),
            "competitor_intensity": (0.0, 1.0),
            "urban_index": (0.0, 1.0),
        },
        "aliases": {
            "territory_id": ["terr_id", "territory", "territory_code", "brick_id", "zone_id"],
            "region": ["area", "geo_region", "zone", "district_region"],
            "market_potential_index": ["mpi", "potential_index", "market_potential"],
            "competitor_intensity": ["competition_index", "comp_index", "competitor_score"],
            "urban_index": ["urban_pct", "urbanicity"],
        },
    },
    "reps": {
        "pk": ["rep_id"],
        "required": ["rep_id", "territory_id"],
        "optional": ["team_id", "region", "fte", "working_days", "leave_days", "non_field_hours", "hire_date"],
        "numeric_ranges": {
            "fte": (0.0, 1.0),
            "working_days": (0.0, 95.0),
            "leave_days": (0.0, 95.0),
            "non_field_hours": (0.0, 500.0),
        },
        "aliases": {
            "rep_id": ["employee_id", "sales_rep_id", "representative_id", "emp_id"],
            "territory_id": ["terr_id", "territory", "assigned_territory", "home_territory"],
            "team_id": ["team", "business_unit", "bu", "division"],
            "fte": ["headcount_fte", "fte_share"],
            "hire_date": ["start_date", "join_date", "joining_date"],
        },
    },
    "hcps": {
        "pk": ["hcp_id"],
        "required": ["hcp_id", "territory_id"],
        "optional": ["team_id", "monthly_rx_volume", "prescriber_tier", "specialty", "x_km", "y_km"],
        "numeric_ranges": {
            "monthly_rx_volume": (0.0, 100000.0),
        },
        "aliases": {
            "hcp_id": ["physician_id", "doctor_id", "provider_id", "prescriber_id"],
            "territory_id": ["terr_id", "territory", "brick_id"],
            "team_id": ["team", "business_unit", "bu"],
            "monthly_rx_volume": ["rx_volume", "monthly_rx", "prescriptions", "rx_per_month"],
            "prescriber_tier": ["tier", "segment", "hcp_tier"],
        },
    },
    "territory_period": {
        "pk": ["territory_id", "quarter_start"],
        "required": ["territory_id", "quarter_start", "sales", "as_of_date"],
        "optional": [
            "assigned_target", "market_potential", "capacity_hours",
            "planned_workload_hours", "competition_index", "currency",
        ],
        "numeric_ranges": {
            "sales": (0.0, 1e12),
            "capacity_hours": (0.0, 1e6),
            "planned_workload_hours": (0.0, 1e6),
            "competition_index": (0.0, 1.0),
        },
        "date_cols": ["quarter_start", "as_of_date"],
        "aliases": {
            "territory_id": ["terr_id", "territory", "territory_code"],
            "quarter_start": ["period_start", "quarter", "qtr_start", "date"],
            "sales": ["revenue", "actual_sales", "revenue_usd", "total_sales"],
            "assigned_target": ["target", "quota", "sales_target"],
            "market_potential": ["potential", "addressable_market"],
            "capacity_hours": ["available_hours", "field_capacity_hours"],
            "planned_workload_hours": ["workload_hours", "planned_hours"],
            "competition_index": ["competitor_intensity", "comp_index"],
            "as_of_date": ["snapshot_date", "available_date"],
        },
    },
}


@dataclass
class MappingProposal:
    table_type: str
    exact_matches: Dict[str, str]  # source_col -> canonical_col
    alias_matches: Dict[str, str]
    fuzzy_suggestions: List[Dict[str, Any]]  # requires confirmation
    unmapped_source_cols: List[str]
    missing_required: List[str]
    needs_confirmation: bool


@dataclass
class ValidationResult:
    table_type: str
    accepted_df: pd.DataFrame
    rejected_df: pd.DataFrame
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)


def load_tabular_file(file_path: Path, sheet_name: Optional[str | int] = 0) -> pd.DataFrame:
    """Read CSV or XLSX without mutating the source file."""
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(file_path)
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(file_path, sheet_name=sheet_name)
    raise ValueError(f"Unsupported file format: {suffix}. Expected .csv or .xlsx")


def _fuzzy_score(a: str, b: str) -> float:
    if HAS_RAPIDFUZZ:
        return float(fuzz.token_sort_ratio(a.lower(), b.lower()))
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() * 100.0


def propose_column_mapping(df: pd.DataFrame, table_type: str, fuzzy_threshold: float = 65.0) -> MappingProposal:
    """Suggest canonical column mappings with explicit aliases and fuzzy matching."""
    if table_type not in CANONICAL_SCHEMAS:
        raise ValueError(f"Unknown table_type '{table_type}'. Supported: {sorted(CANONICAL_SCHEMAS)}")

    spec = CANONICAL_SCHEMAS[table_type]
    canonical_cols = spec["required"] + spec["optional"]
    alias_lookup: Dict[str, str] = {}
    for canon, aliases in spec.get("aliases", {}).items():
        for al in aliases:
            alias_lookup[al.lower()] = canon

    exact: Dict[str, str] = {}
    alias_m: Dict[str, str] = {}
    fuzzy_s: List[Dict[str, Any]] = []
    unmapped: List[str] = []
    claimed_canon = set()

    for col in df.columns:
        low = str(col).strip().lower()
        if low in {c.lower() for c in canonical_cols}:
            canon = next(c for c in canonical_cols if c.lower() == low)
            exact[col] = canon
            claimed_canon.add(canon)
        elif low in alias_lookup:
            canon = alias_lookup[low]
            alias_m[col] = canon
            claimed_canon.add(canon)
        else:
            unmapped.append(col)

    remaining_canon = [c for c in canonical_cols if c not in claimed_canon]
    still_unmapped: List[str] = []
    for col in unmapped:
        best_canon = None
        best_score = 0.0
        for canon in remaining_canon:
            score = _fuzzy_score(str(col), canon)
            if score > best_score:
                best_score = score
                best_canon = canon
        if best_canon and best_score >= fuzzy_threshold:
            fuzzy_s.append(
                {
                    "source_column": col,
                    "suggested_column": best_canon,
                    "similarity_score": round(best_score, 1),
                    "ambiguous": best_score < 90.0,
                }
            )
        else:
            still_unmapped.append(col)

    matched_canon = set(exact.values()) | set(alias_m.values())
    missing_req = [c for c in spec["required"] if c not in matched_canon]

    return MappingProposal(
        table_type=table_type,
        exact_matches=exact,
        alias_matches=alias_m,
        fuzzy_suggestions=fuzzy_s,
        unmapped_source_cols=still_unmapped,
        missing_required=missing_req,
        needs_confirmation=len(fuzzy_s) > 0,
    )


def validate_and_clean(
    df: pd.DataFrame,
    table_type: str,
    column_mapping: Dict[str, str],
    foreign_keys: Optional[Dict[str, set]] = None,
    confirm_ambiguous: bool = False,
) -> ValidationResult:
    """Apply confirmed mapping, validate schema/keys/ranges/dates, and split accepted vs rejected rows."""
    if table_type not in CANONICAL_SCHEMAS:
        raise ValueError(f"Unknown table_type '{table_type}'")
    spec = CANONICAL_SCHEMAS[table_type]
    renamed = df.rename(columns=column_mapping).reset_index(drop=True)

    errors: List[str] = []
    warnings: List[str] = []

    missing_req = [c for c in spec["required"] if c not in renamed.columns]
    collisions = renamed.columns[renamed.columns.duplicated()].unique().tolist()
    if missing_req or collisions:
        if collisions:
            errors.append(f"Multiple columns map to {collisions}. Keep only one source per field.")
        if missing_req:
            errors.append(f"Missing required columns after mapping: {missing_req}")
        return ValidationResult(
            table_type=table_type,
            accepted_df=pd.DataFrame(),
            rejected_df=df.assign(_reject_reason=" ".join(errors)),
            errors=errors,
            warnings=warnings,
            summary={"input_rows": len(df), "accepted_rows": 0, "rejected_rows": len(df)},
        )

    reject_reasons: List[List[str]] = [[] for _ in range(len(renamed))]

    for col in set(renamed.columns) & {"territory_id", "rep_id", "hcp_id"}:
        renamed[col] = renamed[col].astype("string").str.strip().astype(object)

    # 1. Required non-null checks
    for col in spec["required"]:
        is_null = renamed[col].isna() | (renamed[col].astype(str).str.strip() == "")
        for i in renamed.index[is_null]:
            reject_reasons[renamed.index.get_loc(i)].append(f"Null/blank required field '{col}'")

    # 2. Numeric ranges
    for col, (lo, hi) in spec.get("numeric_ranges", {}).items():
        if col in renamed.columns:
            values = renamed[col]
            if not pd.api.types.is_numeric_dtype(values):
                # Only strip separators from properly grouped amounts.
                text = values.astype("string").str.strip()
                grouped = text.str.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:[.][0-9]+)?", na=False)
                values = text.where(~grouped, text.str.replace(",", "", regex=False))
            num = pd.to_numeric(values, errors="coerce")
            bad_parse = renamed[col].notna() & num.isna()
            out_range = num.notna() & ((num < lo) | (num > hi))
            for i in renamed.index[bad_parse]:
                reject_reasons[renamed.index.get_loc(i)].append(f"Non-numeric '{col}'")
            for i in renamed.index[out_range]:
                reject_reasons[renamed.index.get_loc(i)].append(f"'{col}' out of range [{lo}, {hi}]")
            renamed[col] = num

    # 3. Date parsing & ISO formatting
    for col in spec.get("date_cols", []):
        if col in renamed.columns:
            parsed = pd.to_datetime(renamed[col], format="mixed", errors="coerce", utc=True)
            bad_dt = renamed[col].notna() & parsed.isna()
            for i in renamed.index[bad_dt]:
                reject_reasons[renamed.index.get_loc(i)].append(f"Invalid date in '{col}'")
            renamed[col] = parsed.dt.strftime("%Y-%m-%d")

    if table_type == "territory_period":
        quarters = pd.to_datetime(renamed.quarter_start)
        cutoff = pd.to_datetime(renamed.as_of_date)
        for i in renamed.index[quarters.notna() & ~quarters.dt.is_quarter_start]:
            reject_reasons[i].append("Expected a calendar quarter start")
        for i in renamed.index[cutoff > quarters]:
            reject_reasons[i].append("Planning cutoff is after quarter start")
        if "currency" in renamed:
            codes = renamed.currency.astype("string").str.strip().str.upper()
            renamed["currency"] = codes
            valid = codes.str.fullmatch("[A-Z]{3}", na=False)
            for i in renamed.index[~valid]:
                reject_reasons[i].append("Expected a three-letter currency code")
            if codes[valid].nunique() > 1:
                errors.append("Separate currencies before importing sales.")
                for reasons in reject_reasons:
                    reasons.append(errors[-1])

    # 4. Duplicate primary keys
    pk_cols = [c for c in spec["pk"] if c in renamed.columns]
    if pk_cols:
        dup_mask = renamed.duplicated(subset=pk_cols, keep="first")
        for i in renamed.index[dup_mask]:
            reject_reasons[renamed.index.get_loc(i)].append(f"Duplicate key on {pk_cols}")

    # 5. Foreign keys
    if foreign_keys:
        for fk_col, valid_set in foreign_keys.items():
            if fk_col in renamed.columns:
                bad_fk = renamed[fk_col].notna() & (~renamed[fk_col].astype(str).isin({str(v) for v in valid_set}))
                for i in renamed.index[bad_fk]:
                    reject_reasons[renamed.index.get_loc(i)].append(f"Orphan foreign key '{fk_col}'")

    reason_strings = ["; ".join(r) for r in reject_reasons]
    accepted_mask = [len(r) == 0 for r in reject_reasons]

    accepted_df = renamed.loc[accepted_mask].copy().reset_index(drop=True)
    rejected_df = renamed.loc[[not m for m in accepted_mask]].copy()
    rejected_df["_reject_reason"] = [s for s, m in zip(reason_strings, accepted_mask) if not m]
    rejected_df = rejected_df.reset_index(drop=True)

    return ValidationResult(
        table_type=table_type,
        accepted_df=accepted_df,
        rejected_df=rejected_df,
        errors=errors,
        warnings=warnings,
        summary={
            "input_rows": int(len(df)),
            "accepted_rows": int(len(accepted_df)),
            "rejected_rows": int(len(rejected_df)),
            "pk_columns": pk_cols,
        },
    )

