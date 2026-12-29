"""Checks for the Streamlit view model and its Python action handlers."""

import base64
import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from streamlit.components.v2.component_manager import BidiComponentManager
from streamlit.runtime import Runtime
from streamlit.testing.v1 import AppTest

from src.app.planning import PlanningConfig, action, load_dataset, overview


def test_reporting_totals_and_coverage():
    dataset = load_dataset(42)
    payload = overview(dataset, PlanningConfig())
    json.dumps(payload, allow_nan=False)
    rows = payload["history"]
    assert {row["team"] for row in rows} == set(dataset.dim_reps.team_id)
    assert sum(row["calls"] for row in rows) == len(dataset.fact_visit_logs)
    assert sum(row["units"] for row in rows) == dataset.fact_sales.units_sold.sum()
    assert sum(row["revenue"] for row in rows) == pytest.approx(
        payload["reconciliation"]["raw_total_usd"], abs=0.01
    )
    assert len(payload["hcps"]) == payload["kpis"]["eligible_hcps"]


def test_dashboard_settings_clear_stale_results_only_on_success():
    state = {"config": PlanningConfig(), "run": {"id": "prior"}}
    params = dict(asdict(state["config"]), action="settings", seed=71)
    with pytest.raises(ValueError):
        action(
            state,
            None,
            dict(
                params,
                underload_utilization_threshold=0.9,
                overload_utilization_threshold=0.8,
            ),
        )
    assert state["run"]["id"] == "prior"
    action(state, None, params)
    assert state["config"].seed == 71
    assert "run" not in state


def test_upload_preview_and_validation():
    state = {}
    source = b"zone_id,region\nT001,West\nT001,West\n"
    action(
        state,
        None,
        dict(
            action="upload",
            schema="territories",
            name="sample.csv",
            file=base64.b64encode(source).decode(),
        ),
    )
    assert state["preview"]["alias_matches"] == {"zone_id": "territory_id"}
    action(state, None, dict(action="validate", confirm=False))
    assert state["preview"]["summary"]["accepted_rows"] == 1
    assert "Duplicate" in state["preview"]["rejected"][0]["_reject_reason"]


def test_streamlit_dashboard_mounts():
    # AppTest 1.52 mocks every runtime registry. Use a real v2 registry so
    # Streamlit serializes the same HTML, JS and CSS that it serves in a browser.
    runtime = MagicMock(spec=Runtime)
    runtime.bidi_component_registry = BidiComponentManager()
    path = Path(__file__).resolve().parents[1] / "src/app/dashboard.py"
    with patch("streamlit.testing.v1.app_test.MagicMock", return_value=runtime):
        app = AppTest.from_file(str(path), default_timeout=60).run()
    assert not app.exception
    assert app.get("bidi_component")
