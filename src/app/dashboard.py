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

from src.app.planning import PlanningConfig, action, load_dataset, overview
from src.app.public_results import public_results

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
    return load_dataset(seed)


@st.cache_data(max_entries=4, show_spinner=False)
def baseline(cfg):
    return overview(dataset(cfg.seed), cfg)


def receive():
    state = st.session_state
    req = state.planner.request
    reply = dict(id=req["id"], action=req["action"])
    try:
        reply["message"] = action(state, dataset(state.config.seed), req)
    except Exception as exc:
        reply["error"] = str(exc) or "Unable to complete the request."
    state.reply = reply


state = st.session_state
state.setdefault("config", PlanningConfig(solver_time_limit_seconds=6.0))
data = baseline(state.config)
data.update(
    config=asdict(state.config),
    earnings=public_results(),
    open_earnings=st.query_params.get("view") == "dr-reddys",
    icons=json.loads((assets / "icons.json").read_text()),
    states=json.loads((assets / "states.json").read_text()),
    **{
        name: state[name]
        for name in ("reply", "run", "hits", "query", "preview")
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
