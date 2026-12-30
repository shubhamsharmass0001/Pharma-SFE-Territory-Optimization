"""Reproductions from the public revenue audit and synthetic staffing tests."""

import base64
import os
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.app import planning
from src.sfe import pipeline
from src.sfe.exporter import SFE_V1_PERIOD_COLS, export_sfe_v1, validate_sfe_v1_frames
from src.sfe.importer import validate_and_clean, propose_column_mapping
from src.sfe.metrics import compute_territory_metrics
from src.sfe.model import capacity_on, get_active_assignments_on, reconcile_sales
from src.sfe.optimizer import optimize_scenario, plan_verified
from src.sfe.scenarios import ScenarioSpec, apply_scenario

EXAMPLES = Path(__file__).resolve().parents[1] / "Data/examples"


@pytest.fixture(scope="module")
def base():
    return planning.load_dataset(42)


@pytest.fixture
def markets():
    return pd.read_csv(EXAMPLES / "DRL_market_quarters_INR.csv")


@pytest.fixture
def client(base, monkeypatch):
    state = main.AppState()
    state.baseline = base
    monkeypatch.setattr(main, "state", state)
    return TestClient(main.app)


def upload(state, ds, df, schema="territory_period", ext="csv"):
    buf = BytesIO()
    if ext == "csv":
        df.to_csv(buf, index=False)
    else:
        df.to_excel(buf, index=False, engine="openpyxl")
    planning.action(
        state,
        ds,
        dict(
            action="upload",
            name="input." + ext,
            schema=schema,
            file=base64.b64encode(buf.getvalue()).decode(),
        ),
    )
    planning.action(state, ds, dict(action="validate", confirm=False))
    return state["preview"]["summary"]["accepted_rows"]


@pytest.mark.parametrize("ext", ["csv", "xlsx"])
def test_public_market_preview(base, markets, ext):
    raw = pd.read_csv(EXAMPLES / "earnings.csv").set_index("quarter_start")
    assert len(markets) == 64
    assert markets.territory_id.nunique() == 4 and markets.quarter_start.nunique() == 16
    for row in markets.itertuples():
        assert row.sales == raw.at[row.quarter_start, row.region] * 1_000_000
        assert row.source_id == raw.at[row.quarter_start, "source_id"]
    assert upload({}, base, markets, ext=ext) == 64


def test_custom_directory_is_scoped_to_session(base, markets):
    state = {}
    custom = markets.head(1).assign(territory_id="OTHER")
    assert upload(state, base, custom) == 0
    assert upload(state, base, custom[["territory_id", "region"]], "territories") == 1
    assert upload(state, base, custom) == 1
    assert upload({}, base, custom) == 0
    assert upload(state, base, markets) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"quarter_start": "2022-02-01"},
        {"as_of_date": "2022-03-01"},
        {"sales": "1,23,4"},
        {"sales": -1},
        {"sales": None},
        {"currency": "X"},
    ],
)
def test_period_input_rejects_bad_values(markets, change):
    result = validate_and_clean(markets.head(1).assign(**change), "territory_period", {})
    assert result.summary["rejected_rows"] == 1


def test_format_currency_and_alias_collisions(base, markets):
    assert upload({}, base, markets.head(1).assign(sales="19,971,000,000")) == 1
    markets.loc[1, "currency"] = "USD"
    assert upload({}, base, markets) == 0
    row = markets.head(1).assign(revenue=3)
    for frame in (row, row.iloc[:, ::-1]):
        mapping = propose_column_mapping(frame, "territory_period")
        result = validate_and_clean(
            frame, "territory_period", {**mapping.alias_matches, **mapping.exact_matches}
        )
        assert result.errors and result.accepted_df.empty


def test_public_currency_and_provenance(base, markets, tmp_path):
    ds = base.clone()
    ds.metadata = {"is_synthetic": False, "currency": "INR", "sources": {"published": "sources.csv"}}
    ds.dim_territories = pd.read_csv(EXAMPLES / "markets.csv")
    ds.fact_territory_period = markets.reindex(columns=SFE_V1_PERIOD_COLS + ["currency"])
    manifest = export_sfe_v1(ds, tmp_path)["manifest"]
    assert manifest["simulation_flags"]["is_synthetic"] is False
    assert manifest["sources"] == ds.metadata["sources"]
    assert manifest["currency"] == "INR"
    keys = ["territory_id", "quarter_start"]
    pd.testing.assert_series_equal(
        pd.read_csv(tmp_path / "territory_period.csv").set_index(keys).sales.sort_index(),
        markets.set_index(keys).sales.sort_index(),
    )
    for value in (None, -1):
        bad = ds.fact_territory_period.assign(sales=value)
        assert not validate_sfe_v1_frames(ds.dim_territories, bad)["valid"]
    ds.fact_territory_period.loc[0, "currency"] = "USD"
    with pytest.raises(ValueError):
        export_sfe_v1(ds, tmp_path)


def test_equal_total_swap_fails_reconciliation(base):
    raw = base.fact_sales.copy()
    i = raw.index[0]
    j = raw.index[raw.quarter_start != raw.loc[i, "quarter_start"]][0]
    raw.loc[[i, j], "revenue_usd"] = raw.loc[[j, i], "revenue_usd"].to_numpy()
    result = reconcile_sales(base, raw)
    assert result["delta_fact_vs_raw"] == 0
    assert not result["territory_quarters_match"] and not result["reconciled"]


@pytest.mark.parametrize("start", ["2024-01-01", "2025-01-01"])
def test_temporary_coverage_and_return(base, start):
    sid = "RETURN"
    end = "2025-02-01"
    shock, _ = apply_scenario(
        base,
        ScenarioSpec(
            sid, "TEMPORARY_VACANCY", "Test", effective_date=start, end_date=end, selected_reps=["R003"]
        ),
    )
    plan, report = optimize_scenario(shock, sid, method="greedy", effective_date=start)
    assert plan_verified(report)
    assert plan.fact_assignments.assignment_id.is_unique
    for when in [start, "2025-01-31", end, "2025-02-02"]:
        rows = get_active_assignments_on(plan.fact_assignments, when, sid)
        active = capacity_on(plan, sid, when).set_index("rep_id")
        assert len(rows) == rows.hcp_id.nunique() == 500
        assert set(rows.rep_id) <= set(active[active.is_active].index)
        assert (rows.rep_id == "R003").sum() == (9 if when >= end else 0)
        assert (active.at["R003", "available_field_hours"] > 0) == (when >= end)


def test_vertex_keeps_explicit_and_generated_locks(base):
    sid = "CARVE"
    sample = base.fact_assignments.query("team_id == 'OTC-1'").iloc[0]
    spec = ScenarioSpec(sid, "VERTEX_REDEPLOYMENT", "Test", locked_hcps=[sample.hcp_id])
    shock, info = apply_scenario(base, spec)
    assert info["vertex_reconciliation"]["conserved"]
    plan, report = optimize_scenario(shock, sid, method="greedy")
    assert plan_verified(report)
    assert plan.fact_assignments.assignment_id.is_unique
    active = get_active_assignments_on(plan.fact_assignments, spec.effective_date, sid).set_index(
        "hcp_id"
    )
    for row in base.fact_assignments.itertuples():
        if row.is_locked or row.hcp_id == sample.hcp_id:
            assert active.at[row.hcp_id, "rep_id"] == row.rep_id
            assert active.at[row.hcp_id, "team_id"] == row.team_id


def test_boundary_changes_affect_only_current_territories(base):
    sid = "MOVE"
    shock, info = apply_scenario(base, ScenarioSpec(sid, "TERRITORY_REDISTRIBUTION", "Test"))
    plan, report = optimize_scenario(shock, sid, method="greedy")
    assert plan_verified(report)
    before = compute_territory_metrics(plan, sid, "2024-12-31").set_index("territory_id")
    after = compute_territory_metrics(plan, sid, "2025-01-01").set_index("territory_id")
    changes = info["boundary_changes"]
    dest = next(iter(changes.values()))
    assert after.at[dest, "hcp_count"] - before.at[dest, "hcp_count"] == len(changes) == 6


@pytest.mark.parametrize(
    "parameters",
    [
        dict(scenario_type="RESIGNATION", selected_reps=[]),
        dict(scenario_type="RESIGNATION", selected_reps=["unknown"]),
        dict(scenario_type="TEMPORARY_VACANCY", selected_reps=["R003"], end_date="2025-01-01"),
        dict(scenario_type="NEW_JOINER", team_id="unknown"),
    ],
)
def test_invalid_scenario_is_not_saved(client, parameters):
    response = client.post("/scenarios", json=dict(scenario_id="BAD", name="Invalid", **parameters))
    assert response.status_code in (400, 422)
    assert not main.state.scenarios


def test_failed_plan_not_released(client, base, monkeypatch, tmp_path):
    # Simulate a solver reporting success even though the independent verifier rejected the plan.
    def failed(ds, *args, **kwargs):
        return ds, {
            "overall_status": "FEASIBLE",
            "independent_verification": {"feasible": False, "violations": ["lock"]},
        }

    for module in (main, planning, pipeline):
        monkeypatch.setattr(module, "optimize_scenario", failed)
        monkeypatch.setattr(
            module,
            "generate_handover_checklist",
            lambda *a, **kw: pytest.fail("Released unverified plan"),
        )
    spec = dict(scenario_id="DEMO", name="Test", scenario_type="PAIN1_ATTRITION")
    assert client.post("/scenarios", json=spec).status_code == 201
    original = main.state.scenarios["DEMO"]
    assert client.post("/scenarios", json=spec).status_code == 409
    assert client.get("/baseline?underload_threshold=0.8&overload_threshold=0.6").status_code == 400
    assert client.get("/scenarios/DEMO/handovers?as_of_date=bad").status_code == 400
    assert client.post("/optimize", json={"scenario_id": "DEMO"}).status_code == 409
    assert original is main.state.scenarios["DEMO"]
    assert client.get("/scenarios/DEMO/handovers").status_code == 409
    result = planning.simulate(
        base,
        planning.PlanningConfig(),
        dict(template="PAIN1_ATTRITION", effective="2025-01-01", preset="balanced"),
    )
    assert not result["verified"] and not result["handovers"] and not result["owners"]
    monkeypatch.setattr(pipeline, "build_default_scenarios", lambda: [ScenarioSpec(**spec)])
    monkeypatch.setattr(pipeline, "build_planning_dataset", lambda **kw: base)
    monkeypatch.setattr(pipeline, "export_powerbi_package", lambda *a, **kw: tmp_path)
    stale = tmp_path / "demo_handovers.csv"
    stale.write_text("old")
    result = pipeline.run_full_pipeline(output_dir=tmp_path, export_dir=tmp_path, reports_dir=tmp_path)
    assert result["failed_plans"] == ["DEMO/greedy", "DEMO/balanced"]
    assert not stale.exists()


def test_annual_sales_query_uses_only_the_labeled_year(tmp_path):
    root = EXAMPLES.parents[1]
    shutil.copytree(root / "Data/raw", tmp_path / "pharma_data")
    subprocess.run(
        [sys.executable, str(root / "src/pharma_sql_analysis.py")],
        cwd=tmp_path,
        env={**os.environ, "SFE_LEGACY_DIR": str(tmp_path)},
        check=True,
    )
    summary = pd.read_csv(tmp_path / "pharma_analysis/kpi_summary.csv").iloc[0]
    sales = pd.read_csv(tmp_path / "pharma_data/sales.csv")
    assert summary.total_revenue_2024 == round(sales[sales.year == 2024].revenue_usd.sum())
    assert summary.total_revenue_2023 == round(sales[sales.year == 2023].revenue_usd.sum())


def test_locked_resignation_blocks_handovers_even_with_fallback(client):
    response = client.post(
        "/scenarios",
        json=dict(scenario_id="LOCK", name="Test", scenario_type="RESIGNATION", selected_reps=["R014"]),
    )
    assert response.status_code == 201
    response = client.post(
        "/optimize", json=dict(scenario_id="LOCK", method="greedy", allow_unserved_fallback=True)
    )
    assert response.status_code == 409
    violations = response.json()["detail"]["report"]["independent_verification"]["violations"]
    assert any("H0006" in msg and "R014" in msg for msg in violations)
    assert client.get("/scenarios/LOCK/handovers").status_code == 409
