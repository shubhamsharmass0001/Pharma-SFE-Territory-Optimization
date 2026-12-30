"""Typed FastAPI service exposing shared Pharma SFE analytics, scenarios, optimization, and handovers.

Run locally:
    uvicorn src.api.main:app --reload --port 8000
"""

from __future__ import annotations

import re
from datetime import date
from threading import Lock
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from src.sfe.ai_summary import generate_summary
from src.sfe.config import GENERATED_DATA_DIR, RAW_DATA_DIR, PlanningConfig
from src.sfe.data_gen import build_planning_dataset
from src.sfe.handovers import generate_handover_checklist, search_sop_sections
from src.sfe.metrics import (
    compute_rep_metrics,
    compute_territory_metrics,
    summarize_scenario_kpis,
)
from src.sfe.model import PlanningDataset, find_overlapping_assignments, reconcile_sales
from src.sfe.optimizer import optimize_scenario, plan_verified
from src.sfe.scenarios import ScenarioSpec, apply_scenario


SCENARIO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")


class AppState:
    def __init__(self) -> None:
        self.config = PlanningConfig()
        self.lock = Lock()
        self.verified = set()
        self.baseline: Optional[PlanningDataset] = None
        self.scenarios: Dict[str, PlanningDataset] = {}
        self.scenario_specs: Dict[str, ScenarioSpec] = {}
        self.scenario_meta: Dict[str, Dict[str, Any]] = {}

    def ensure_baseline(self) -> PlanningDataset:
        if self.baseline is None:
            if (GENERATED_DATA_DIR / "dim_territories.csv").exists():
                import json

                meta_path = GENERATED_DATA_DIR / "metadata.json"
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
                self.baseline = PlanningDataset.load_csvs(GENERATED_DATA_DIR, metadata=meta)
            else:
                self.baseline = build_planning_dataset(
                    config=self.config, raw_dir=RAW_DATA_DIR, save_to=GENERATED_DATA_DIR
                )
        return self.baseline


state = AppState()

app = FastAPI(
    title="Pharma SFE Territory Alignment & Workload Balancing API",
    version="1.0.0",
    description=(
        "Portfolio simulation API for territory alignment, workload balancing, "
        "staffing shock simulation, OR-Tools optimization, and R4 handover checklists. "
        "Uses 100% synthetic data and pseudonymous IDs only."
    ),
)


class ScenarioCreateRequest(BaseModel):
    scenario_id: str = Field(..., examples=["SCEN_API_PAIN1"])
    scenario_type: str = Field(
        ...,
        examples=["PAIN1_ATTRITION"],
        description="PAIN1_ATTRITION | VERTEX_REDEPLOYMENT | RESIGNATION | TEMPORARY_VACANCY | NEW_JOINER | REDUCED_HEADCOUNT | TERRITORY_REDISTRIBUTION",
    )
    name: str = Field(..., examples=["API PAIN-1 Attrition Demo"])
    effective_date: str = Field("2025-01-01", examples=["2025-01-01"])
    end_date: Optional[str] = None
    selected_reps: List[str] = Field(default_factory=list)
    team_id: Optional[str] = None
    new_joiner_count: int = Field(1, ge=1, le=10)
    ramp_factor: float = Field(0.5, ge=0.1, le=1.0)
    locked_hcps: List[str] = Field(default_factory=list)
    vertex_reps_from_otc1: int = Field(4, ge=0, le=20)
    vertex_reps_from_otc_gen: int = Field(4, ge=0, le=20)
    vertex_hcps_from_otc1: int = Field(25, ge=0, le=100)
    vertex_hcps_from_otc_gen: int = Field(25, ge=0, le=100)
    notes: str = ""


class OptimizeRequest(BaseModel):
    scenario_id: str = Field(..., examples=["SCEN_API_PAIN1"])
    method: str = Field("cpsat", examples=["cpsat"], description="cpsat | greedy")
    preset: str = Field("balanced", examples=["balanced"], description="low_disruption | balanced | workload_first")
    allow_unserved_fallback: bool = False
    solver_time_limit_seconds: float = Field(8.0, ge=0.5, le=60.0)
    max_utilization_limit: float = Field(1.15, ge=0.5, le=2.5)
    effective_date: Optional[str] = None


def _validate_scenario_id(scenario_id: str) -> None:
    if not SCENARIO_ID_RE.match(scenario_id):
        raise HTTPException(
            status_code=400,
            detail="Invalid scenario_id. Use 3–48 alphanumeric, underscore, or hyphen characters.",
        )


@app.get("/health")
def health() -> Dict[str, Any]:
    baseline = state.ensure_baseline()
    return {
        "status": "ok",
        "service": "pharma-sfe-api",
        "is_synthetic": True,
        "territories": int(len(baseline.dim_territories)),
        "reps": int(len(baseline.dim_reps)),
        "hcps": int(len(baseline.dim_hcps)),
        "loaded_scenarios": sorted(state.scenarios.keys()),
    }


@app.get("/baseline")
def get_baseline(
    overload_threshold: float = Query(1.00, ge=0.5, le=2.0),
    underload_threshold: float = Query(0.65, ge=0.1, le=1.0),
    include_reps: bool = Query(False),
    include_territories: bool = Query(False),
) -> Dict[str, Any]:
    if underload_threshold >= overload_threshold:
        raise HTTPException(400, "Underload threshold must be below overload threshold.")
    baseline = state.ensure_baseline()
    cfg = PlanningConfig(
        overload_utilization_threshold=overload_threshold,
        underload_utilization_threshold=underload_threshold,
    )
    kpis = summarize_scenario_kpis(baseline, scenario_id="BASELINE", config=cfg)
    raw_sales = pd.read_csv(RAW_DATA_DIR / "sales.csv") if (RAW_DATA_DIR / "sales.csv").exists() else None
    recon = reconcile_sales(baseline, raw_sales_df=raw_sales)
    overlaps = find_overlapping_assignments(baseline.fact_assignments, scenario_id="BASELINE")
    summary = generate_summary(kpis)

    resp: Dict[str, Any] = {
        "is_synthetic": True,
        "metadata": baseline.metadata,
        "assumptions": {
            "planning_quarter": cfg.planning_quarter,
            "overload_utilization_threshold": cfg.overload_utilization_threshold,
            "underload_utilization_threshold": cfg.underload_utilization_threshold,
            "travel_speed_kmh": cfg.travel_speed_kmh,
            "travel_detour_factor": cfg.travel_detour_factor,
        },
        "sales_reconciliation": recon,
        "overlapping_primary_assignments": int(len(overlaps)),
        "kpis": kpis,
        "narrative_summary": summary,
    }
    if include_reps:
        rep_df = compute_rep_metrics(baseline, scenario_id="BASELINE", config=cfg)
        resp["reps"] = rep_df.where(pd.notna(rep_df), None).to_dict(orient="records")
    if include_territories:
        terr_df = compute_territory_metrics(baseline, scenario_id="BASELINE", config=cfg)
        resp["territories"] = terr_df.where(pd.notna(terr_df), None).to_dict(orient="records")
    return resp


@app.post("/scenarios", status_code=201)
def create_scenario(req: ScenarioCreateRequest) -> Dict[str, Any]:
    _validate_scenario_id(req.scenario_id)
    if req.scenario_id.upper() == "BASELINE":
        raise HTTPException(status_code=400, detail="Cannot overwrite immutable BASELINE scenario.")
    baseline = state.ensure_baseline()
    spec = ScenarioSpec(
        scenario_id=req.scenario_id,
        scenario_type=req.scenario_type,
        name=req.name,
        effective_date=req.effective_date,
        end_date=req.end_date,
        selected_reps=req.selected_reps,
        team_id=req.team_id,
        new_joiner_count=req.new_joiner_count,
        ramp_factor=req.ramp_factor,
        locked_hcps=req.locked_hcps,
        vertex_reps_from_otc1=req.vertex_reps_from_otc1,
        vertex_reps_from_otc_gen=req.vertex_reps_from_otc_gen,
        vertex_hcps_from_otc1=req.vertex_hcps_from_otc1,
        vertex_hcps_from_otc_gen=req.vertex_hcps_from_otc_gen,
        notes=req.notes,
    )
    try:
        scen_ds, info = apply_scenario(baseline, spec, config=state.config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with state.lock:
        if req.scenario_id in state.scenarios:
            raise HTTPException(409, "Scenario ID already exists. Choose a new ID.")
        state.scenario_specs[req.scenario_id] = spec
        state.scenario_meta[req.scenario_id] = info
        state.scenarios[req.scenario_id] = scen_ds

    kpis = summarize_scenario_kpis(scen_ds, scenario_id=req.scenario_id, as_of_date=req.effective_date, config=state.config)
    return {
        "scenario_id": req.scenario_id,
        "info": info,
        "kpis": kpis,
    }


@app.post("/optimize")
def optimize(req: OptimizeRequest) -> Dict[str, Any]:
    _validate_scenario_id(req.scenario_id)
    if req.scenario_id not in state.scenarios:
        raise HTTPException(
            status_code=404,
            detail=f"Scenario '{req.scenario_id}' not found. Create it first via POST /scenarios.",
        )
    if req.method.lower() not in ("cpsat", "greedy"):
        raise HTTPException(status_code=400, detail="method must be 'cpsat' or 'greedy'.")
    if req.preset not in ("low_disruption", "balanced", "workload_first"):
        raise HTTPException(status_code=400, detail="preset must be low_disruption, balanced, or workload_first.")

    cfg = PlanningConfig(
        solver_time_limit_seconds=req.solver_time_limit_seconds,
        max_utilization_limit=req.max_utilization_limit,
    )
    spec = state.scenario_specs[req.scenario_id]
    if req.effective_date is not None and req.effective_date != spec.effective_date:
        raise HTTPException(400, "Optimization date must match the scenario effective date.")
    # Re-plan from the original shock so a previous optimization cannot affect this run.
    scen_ds, _ = apply_scenario(state.ensure_baseline(), spec, config=state.config)
    opt_ds, report = optimize_scenario(
        scen_ds,
        scenario_id=req.scenario_id,
        config=cfg,
        preset=req.preset,
        method=req.method,
        allow_unserved_fallback=req.allow_unserved_fallback,
        effective_date=spec.effective_date,
    )
    if not plan_verified(report):
        raise HTTPException(409, detail={"message": "Plan failed verification. No changes saved.", "report": report})
    with state.lock:
        state.scenarios[req.scenario_id] = opt_ds
        state.verified.add(req.scenario_id)

    baseline_kpis = summarize_scenario_kpis(state.ensure_baseline(), scenario_id="BASELINE", config=cfg)
    opt_kpis = summarize_scenario_kpis(opt_ds, scenario_id=req.scenario_id, as_of_date=spec.effective_date, config=cfg)
    return {
        "scenario_id": req.scenario_id,
        "optimization_report": report,
        "kpis": opt_kpis,
        "narrative_summary": generate_summary(baseline_kpis, opt_kpis),
    }


@app.get("/scenarios/{scenario_id}/handovers")
def get_handovers(scenario_id: str, as_of_date: Optional[str] = Query(None)) -> Dict[str, Any]:
    _validate_scenario_id(scenario_id)
    if scenario_id not in state.scenarios:
        raise HTTPException(
            status_code=404,
            detail=f"Scenario '{scenario_id}' not found. Create it first via POST /scenarios.",
        )
    spec = state.scenario_specs[scenario_id]
    if as_of_date is not None:
        try:
            day = date.fromisoformat(as_of_date)
            if day.isoformat() != as_of_date or not 1678 <= day.year < 2200:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(400, "Use a valid checklist date in YYYY-MM-DD format.") from exc
    if scenario_id not in state.verified:
        raise HTTPException(409, "Run and verify the scenario before requesting handovers.")
    ho_df = generate_handover_checklist(
        state.scenarios[scenario_id],
        scenario_id=scenario_id,
        effective_date=spec.effective_date,
        as_of_date=as_of_date or spec.effective_date,
        config=state.config,
    )
    records = ho_df.where(pd.notna(ho_df), None).to_dict(orient="records") if not ho_df.empty else []
    return {
        "scenario_id": scenario_id,
        "effective_date": spec.effective_date,
        "total_handovers": len(records),
        "absent_outgoing_count": int(sum(1 for r in records if not r.get("outgoing_available", True))),
        "overdue_count": int(sum(1 for r in records if r.get("overdue_flag", False))),
        "handovers": records,
    }


@app.get("/sop/search")
def sop_search(q: str = Query("", description="Keyword query over R4 handover SOP")) -> Dict[str, Any]:
    matches = search_sop_sections(q, top_k=3)
    return {"query": q, "results": matches}

