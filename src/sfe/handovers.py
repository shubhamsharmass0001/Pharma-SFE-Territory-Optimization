"""Per-scenario R4 HCP handover checklist generator & local SOP retrieval."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .config import DOCS_DIR, PlanningConfig
from .model import PlanningDataset


def generate_handover_checklist(
    dataset: PlanningDataset,
    scenario_id: str,
    effective_date: str = "2025-01-01",
    as_of_date: Optional[str] = None,
    config: Optional[PlanningConfig] = None,
) -> pd.DataFrame:
    """Generate a per-scenario handover checklist for all impacted R4 HCP-team pairs.

    - Uses pseudonymous HCP & Rep IDs only (no names).
    - Handles absent outgoing reps (flagged via outgoing_available = False).
    - Computes SLA due dates, overdue flags, and escalation levels.
    """
    cfg = config or PlanningConfig()
    eff_ts = pd.Timestamp(effective_date)
    check_ts = pd.Timestamp(as_of_date or effective_date)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    r4_ids = set(dataset.dim_hcps[dataset.dim_hcps["r_tier"] == "R4"]["hcp_id"])
    if not r4_ids:
        return pd.DataFrame()

    # Baseline owner at effective_date
    b = dataset.fact_assignments[
        (dataset.fact_assignments["scenario_id"] == "BASELINE")
        & (dataset.fact_assignments["hcp_id"].isin(r4_ids))
    ].copy()
    b["_st"] = pd.to_datetime(b["effective_from"])
    b["_en"] = pd.to_datetime(b["effective_to"].fillna("2200-12-31"))
    b_act = b[(b["_st"] <= eff_ts) & (eff_ts < b["_en"])]
    base_owner: Dict[str, Dict[str, Any]] = {}
    for _, r in b_act.iterrows():
        base_owner[r["hcp_id"]] = {
            "rep_id": str(r["rep_id"]),
            "team_id": str(r["team_id"]),
            "last_contact_date": str(r.get("last_contact_date", "")),
        }

    # Scenario owner at effective_date
    s = dataset.fact_assignments[
        (dataset.fact_assignments["scenario_id"] == scenario_id)
        & (dataset.fact_assignments["hcp_id"].isin(r4_ids))
    ].copy()
    s["_st"] = pd.to_datetime(s["effective_from"])
    s["_en"] = pd.to_datetime(s["effective_to"].fillna("2200-12-31"))
    s_act = s[(s["_st"] <= eff_ts) & (eff_ts < s["_en"])]

    # Active reps set to detect absent outgoing rep
    scen_cap = dataset.fact_rep_capacity[dataset.fact_rep_capacity["scenario_id"] == scenario_id]
    active_rep_set = set(
        scen_cap[scen_cap["is_active"].fillna(True).astype(bool)]["rep_id"]
    ) if not scen_cap.empty else set()

    temp_map = {}
    if not dataset.fact_temp_cover.empty:
        tc = dataset.fact_temp_cover[dataset.fact_temp_cover["scenario_id"] == scenario_id]
        for _, r in tc.iterrows():
            temp_map[(r["hcp_id"], r["team_id"])] = str(r["temp_rep_id"])

    rows: List[Dict[str, Any]] = []
    for _, r in s_act.sort_values(["team_id", "hcp_id"]).iterrows():
        hid = r["hcp_id"]
        if hid not in base_owner:
            continue
        prev_rep = base_owner[hid]["rep_id"]
        prev_team = base_owner[hid]["team_id"]
        new_rep = str(r["rep_id"]) if pd.notna(r["rep_id"]) else "UNASSIGNED"
        new_team = str(r["team_id"])
        if prev_rep == new_rep and prev_team == new_team:
            continue

        outgoing_available = prev_rep in active_rep_set
        temp_cover = temp_map.get((hid, new_team), "")
        ack_due = (eff_ts + pd.tseries.offsets.BDay(cfg.handover_ack_days)).strftime("%Y-%m-%d")
        first_visit_due = (eff_ts + pd.tseries.offsets.BDay(cfg.handover_first_visit_days)).strftime("%Y-%m-%d")
        closure_due = (eff_ts + pd.tseries.offsets.BDay(cfg.handover_closure_days)).strftime("%Y-%m-%d")

        # Status & overdue flag
        if new_rep == "UNASSIGNED":
            status = "PENDING_ASSIGNMENT"
            overdue = True
            escalation = "LEVEL_2_AT_RISK" if (check_ts - eff_ts).days <= 30 else "LEVEL_3_CRITICAL"
        else:
            status = "PENDING"
            overdue = check_ts > pd.Timestamp(first_visit_due)
            escalation = "LEVEL_2_AT_RISK" if overdue else ("LEVEL_1_WARNING" if not outgoing_available else "NONE")

        rows.append(
            {
                "scenario_id": scenario_id,
                "handover_id": f"HO_{scenario_id}_{len(rows)+1:04d}",
                "hcp_id": hid,
                "team_id": new_team,
                "previous_team_id": prev_team,
                "r_tier": "R4",
                "previous_owner_id": prev_rep,
                "new_owner_id": new_rep,
                "temp_cover_id": temp_cover,
                "change_reason": str(r.get("change_reason", "REASSIGNMENT")),
                "outgoing_available": bool(outgoing_available),
                "outgoing_status": "AVAILABLE" if outgoing_available else "ABSENT_UNAVAILABLE",
                "last_contact_date": base_owner[hid]["last_contact_date"],
                "effective_date": effective_date,
                "acknowledgment_due_date": ack_due,
                "next_visit_due_date": first_visit_due,
                "closure_due_date": closure_due,
                "first_visit_date": pd.NA,
                "handover_status": status,
                "overdue_flag": bool(overdue),
                "escalation_level": escalation,
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        )

    return pd.DataFrame(rows)


def search_sop_sections(query: str, sop_path: Path = DOCS_DIR / "R4_handover_SOP.md", top_k: int = 3) -> List[Dict[str, Any]]:
    """Deterministic local SOP retrieval returning matching sections with citations."""
    if not sop_path.exists():
        return []
    text = sop_path.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^##\s+", text)
    sections = []
    for part in parts[1:]:
        lines = part.splitlines()
        heading = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        sections.append({"section": heading, "body": body})

    q_tokens = set(re.findall(r"[a-z0-9_]+", query.lower()))
    if not q_tokens:
        return [
            {"section": s["section"], "score": 0, "citation": f"{sop_path.name}#{s['section']}", "excerpt": s["body"][:350]}
            for s in sections[:top_k]
        ]

    scored = []
    for s in sections:
        hay = (s["section"] + " " + s["body"]).lower()
        h_tokens = set(re.findall(r"[a-z0-9_]+", hay))
        overlap = len(q_tokens & h_tokens)
        if overlap > 0:
            scored.append(
                {
                    "section": s["section"],
                    "score": overlap,
                    "citation": f"{sop_path.name} -> ## {s['section']}",
                    "excerpt": s["body"][:400],
                }
            )
    scored.sort(key=lambda x: (-x["score"], x["section"]))
    return scored[:top_k]
