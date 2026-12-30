"""Run with streamlit run src/app/dashboard.py."""

import base64
import json
import sys
from dataclasses import asdict
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
ROOT = str(HERE.parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.app.public_results import public_results
from src.sfe.config import PlanningConfig

st.set_page_config(
    page_title="Pharma SFE · Territory Planning", page_icon="💊", layout="wide"
)
assets = HERE / "assets"
font = base64.b64encode((assets / "dm-sans.woff2").read_bytes()).decode()
st.html(f"""<style>
@font-face {{font-family:DM Sans;src:url(data:font/woff2;base64,{font}) format('woff2');font-weight:100 1000;font-display:swap}}
[data-testid="stHeader"],[data-testid="stToolbar"],#MainMenu,footer {{display:none!important}}
[data-testid="stMainBlockContainer"] {{max-width:none;padding:0}}
[data-testid="stAppViewContainer"] {{background:#eeedf9}}
</style>""")


@st.cache_data(max_entries=3, show_spinner=False)
def dataset(seed):
    from src.app.planning import load_dataset

    return load_dataset(seed)


@st.cache_data(max_entries=4, show_spinner=False)
def baseline(cfg):
    from src.app.planning import overview

    return overview(dataset(cfg.seed), cfg)


@st.cache_data(max_entries=8, show_spinner=False)
def targets(seed, options):
    from src.sfe.targets import backtest

    return backtest(dataset(seed), options)


def receive():
    state = st.session_state
    req = state.planner.request
    reply = dict(id=req["id"], action=req["action"])
    try:
        if req["action"] == "load_planning":
            state.planning_loaded = True
        elif req["action"] == "targets":
            report = targets(state.config.seed, req.get("options", {}))
            state.target_report = report
            state.planning_loaded = True
        else:
            from src.app.planning import action

            reply["message"] = action(state, dataset(state.config.seed), req)
            if req["action"] == "settings":
                state.pop("target_report", None)
    except Exception as exc:
        reply["error"] = str(exc) or "Unable to complete the request."
    state.reply = reply


state = st.session_state
state.setdefault("config", PlanningConfig(solver_time_limit_seconds=6.0))
open_earnings = st.query_params.get("view") == "dr-reddys"
open_targets = st.query_params.get("view") == "targets"
if open_targets and "target_report" not in state:
    state.target_report = targets(state.config.seed, {})
# A direct visit to public results needs no synthetic data, map or solver.
data = {}
if not open_earnings or state.get("planning_loaded"):
    data = baseline(state.config)
    data["states"] = json.loads((assets / "states.json").read_text())
data.update(
    config=asdict(state.config),
    earnings=public_results(),
    open_earnings=open_earnings,
    open_targets=open_targets,
    icons=json.loads((assets / "icons.json").read_text()),
    **{
        name: state[name]
        for name in ("reply", "run", "hits", "query", "preview", "target_report")
        if name in state
    },
)
planner = st.components.v2.component(
    "pharma_planner",
    html='<div id="planner"></div>',
    css=(HERE / "dashboard.css").read_text(),
    js=(HERE / "dashboard.js").read_text(),
)
planner(key="planner", data=data, on_request_change=receive)
