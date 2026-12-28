"""Integration tests for FastAPI endpoints, CSV/XLSX importer, and offline AI summary fallback."""

from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from src.api.main import app
from src.sfe.ai_summary import generate_summary
from src.sfe.importer import propose_column_mapping, validate_and_clean


def test_api_end_to_end_workflow():
    client = TestClient(app)

    r_h = client.get("/health")
    assert r_h.status_code == 200
    assert r_h.json()["status"] == "ok"

    r_b = client.get("/baseline?include_reps=true")
    assert r_b.status_code == 200
    body_b = r_b.json()
    assert body_b["is_synthetic"] is True
    assert body_b["sales_reconciliation"]["reconciled"] is True
    assert len(body_b["reps"]) == 80

    # Invalid scenario ID -> 400
    r_bad = client.post("/scenarios", json={"scenario_id": "bad id!", "scenario_type": "PAIN1_ATTRITION", "name": "Bad"})
    assert r_bad.status_code == 400

    # Overwrite BASELINE -> 400
    r_base = client.post("/scenarios", json={"scenario_id": "BASELINE", "scenario_type": "PAIN1_ATTRITION", "name": "No"})
    assert r_base.status_code == 400

    # Missing scenario handovers -> 404
    r_404 = client.get("/scenarios/DOES_NOT_EXIST/handovers")
    assert r_404.status_code == 404

    # Create PAIN-1 attrition scenario -> 201
    r_s = client.post(
        "/scenarios",
        json={
            "scenario_id": "SCEN_API_TEST",
            "scenario_type": "PAIN1_ATTRITION",
            "name": "API PAIN-1 Attrition",
            "effective_date": "2025-01-01",
        },
    )
    assert r_s.status_code == 201
    assert r_s.json()["kpis"]["unassigned_hcps"] > 0

    # Optimize via OR-Tools CP-SAT -> 200
    r_o = client.post(
        "/optimize",
        json={
            "scenario_id": "SCEN_API_TEST",
            "method": "cpsat",
            "preset": "balanced",
            "solver_time_limit_seconds": 5.0,
        },
    )
    assert r_o.status_code == 200
    assert r_o.json()["optimization_report"]["independent_verification"]["feasible"] is True

    # Handovers -> 200
    r_ho = client.get("/scenarios/SCEN_API_TEST/handovers")
    assert r_ho.status_code == 200
    assert r_ho.json()["total_handovers"] >= 0

    # SOP search -> 200
    r_sop = client.get("/sop/search?q=absent+outgoing+rep")
    assert r_sop.status_code == 200
    assert len(r_sop.json()["results"]) >= 1


def test_importer_aliases_fuzzy_and_rejects():
    df = pd.DataFrame(
        {
            "terr_id": ["T01", "T01", "T02", None],
            "geo_region": ["West", "West", "East", "North"],
            "comp_idx": [0.5, 0.5, 1.8, 0.2],  # 1.8 out of range, fuzzy match to competition_index/competitor_intensity
        }
    )
    proposal = propose_column_mapping(df, "territories")
    assert proposal.alias_matches["terr_id"] == "territory_id"
    assert proposal.alias_matches["geo_region"] == "region"

    mapping = {**proposal.exact_matches, **proposal.alias_matches, "comp_idx": "competitor_intensity"}
    res = validate_and_clean(df, "territories", mapping)
    assert res.summary["input_rows"] == 4
    assert res.summary["accepted_rows"] == 1  # only T01 first row is clean
    assert res.summary["rejected_rows"] == 3


def test_ai_summary_deterministic_offline_fallback():
    base_kpis = {
        "scenario_id": "BASELINE",
        "evaluation_date": "2025-01-01",
        "active_reps": 80,
        "zero_capacity_reps": 0,
        "eligible_hcps": 500,
        "hcp_coverage_pct": 100.0,
        "workload_mean": 120.0,
        "workload_cv": 0.25,
        "workload_p90_p10_gap": 45.0,
        "overloaded_reps": 2,
        "underloaded_reps": 10,
        "unassigned_hcps": 0,
        "total_service_hours": 1000.0,
        "total_estimated_travel_hours": 200.0,
    }
    out = generate_summary(base_kpis, enable_ai=False)
    assert out["mode"] == "deterministic"
    assert "0.25" in out["summary"]

