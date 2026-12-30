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


@pytest.mark.parametrize("view", ["dashboard", "dr-reddys", "targets"])
def test_streamlit_dashboard_mounts(view):
    # AppTest 1.52 mocks every runtime registry. Use a real v2 registry so
    # Streamlit serializes the same HTML, JS and CSS that it serves in a browser.
    runtime = MagicMock(spec=Runtime)
    runtime.bidi_component_registry = BidiComponentManager()
    path = Path(__file__).resolve().parents[1] / "src/app/dashboard.py"
    with patch("streamlit.testing.v1.app_test.MagicMock", return_value=runtime):
        app = AppTest.from_file(str(path), default_timeout=60)
        app.query_params["view"] = view
        if view == "dr-reddys":
            app.run()
            assert not app.exception
            public = json.loads(app.get("bidi_component")[0].proto.json)
            assert public["open_earnings"] and public["earnings"]["quarters"]
            assert {"kpis", "history", "hcps", "states", "target_report"}.isdisjoint(public)
            app.session_state["planning_loaded"] = True
        app.run()
        assert not app.exception
        planner = json.loads(app.get("bidi_component")[0].proto.json)
        assert planner["open_earnings"] is (view == "dr-reddys")
        assert planner["open_targets"] is (view == "targets")
        if view == "targets":
            assert len(planner["target_report"]["comparison"]) == 5
        else:
            assert "target_report" not in planner
        assert all(planner[key] for key in ("kpis", "history", "hcps", "states"))


def test_published_results_are_separate_and_chronological():
    from src.app.public_results import public_results

    results = public_results()
    quarters = results["quarters"]
    assert len(quarters) == 16 and len(results["markets"]) == 4
    assert quarters[0]["fiscal"] == "Q4 FY22"
    assert quarters[-1]["fiscal"] == "Q3 FY26"
    assert quarters[-1]["period"] == "Oct–Dec 2025"
    assert quarters[-1]["values"]["consolidated"] == 87268
    assert quarters[-1]["values"]["India"] == 16032
    assert quarters[-5]["values"]["India"] == 13464
    assert len({q["source"] for q in quarters}) == 9
    for q in quarters:
        assert abs(q["difference"]) <= 1
        assert set(q["values"]) == {*results["markets"], "global_generics", "consolidated"}
        assert q["source"].startswith("https://www.drreddys.com/")
    json.dumps(results, allow_nan=False)
