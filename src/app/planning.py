"""Data and actions for the dashboard. All planning calculations stay in sfe."""

import base64
import json
from dataclasses import asdict
from datetime import date
from io import BytesIO

import pandas as pd

from src.sfe.ai_summary import generate_summary
from src.sfe.config import (
    DATA_DICTIONARY,
    EXPORTS_DIR,
    GENERATED_DATA_DIR,
    RAW_DATA_DIR,
    REPO_ROOT,
    PlanningConfig,
)
from src.sfe.data_gen import build_planning_dataset
from src.sfe.exporter import export_sfe_v1
from src.sfe.handovers import generate_handover_checklist, search_sop_sections
from src.sfe.importer import propose_column_mapping, validate_and_clean
from src.sfe.metrics import (
    compute_rep_metrics,
    compute_territory_metrics,
    summarize_scenario_kpis,
)
from src.sfe.model import (
    TABLE_GRAINS,
    PlanningDataset,
    find_overlapping_assignments,
    get_active_assignments_on,
    reconcile_sales,
)
from src.sfe.optimizer import optimize_scenario, plan_verified
from src.sfe.scenarios import ScenarioSpec, apply_scenario


def records(frame):
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def load_dataset(seed):
    meta = GENERATED_DATA_DIR / "metadata.json"
    if seed == 42 and meta.exists():
        metadata = json.loads(meta.read_text(encoding="utf-8"))
        if metadata.get("seed") == seed:
            return PlanningDataset.load_csvs(GENERATED_DATA_DIR, metadata=metadata)
    return build_planning_dataset(
        config=PlanningConfig(seed=seed), raw_dir=RAW_DATA_DIR, save_to=None
    )


def history(ds):
    """Attribute historical activity to the assigned rep's simulated baseline team."""
    keys = ["year", "month_num", "territory_id", "rep_id"]
    sales = ds.fact_sales.groupby(keys).agg(
        revenue=("revenue_usd", "sum"), units=("units_sold", "sum")
    )
    calls = ds.fact_visit_logs.groupby(keys).size().rename("calls")
    combined = sales.join(calls, how="outer").fillna(0).reset_index()
    combined["team"] = combined.rep_id.map(ds.dim_reps.set_index("rep_id").team_id)
    return records(
        combined.groupby(["year", "month_num", "territory_id", "team"], as_index=False)[
            ["revenue", "units", "calls"]
        ]
        .sum()
        .round(2)
    )


def metrics(ds, cfg, sid="BASELINE", when=None):
    data = summarize_scenario_kpis(ds, scenario_id=sid, as_of_date=when, config=cfg)
    data["r4_disruption"].pop("details", None)
    return data


def overview(ds, cfg):
    raw = RAW_DATA_DIR / "sales.csv"
    kpis = metrics(ds, cfg)
    return dict(
        history=history(ds),
        kpis=kpis,
        summary=generate_summary(kpis)["summary"],
        reps=records(compute_rep_metrics(ds, scenario_id="BASELINE", config=cfg)),
        territories=records(
            compute_territory_metrics(ds, scenario_id="BASELINE", config=cfg)
        ),
        hcps=records(ds.dim_hcps),
        reconciliation=reconcile_sales(
            ds, raw_sales_df=pd.read_csv(raw) if raw.exists() else None
        ),
        overlaps=len(
            find_overlapping_assignments(ds.fact_assignments, scenario_id="BASELINE")
        ),
        grains=TABLE_GRAINS,
        dictionary=DATA_DICTIONARY,
        sop=search_sop_sections("absent outgoing rep escalation", top_k=3),
    )


def settings(values):
    limits = {
        "seed": (1, 9999),
        "overload_utilization_threshold": (0.8, 1.5),
        "underload_utilization_threshold": (0.3, 0.9),
        "max_utilization_limit": (0.9, 1.6),
        "solver_time_limit_seconds": (1, 20),
    }
    params = {key: float(values[key]) for key in limits}
    if any(not lo <= params[key] <= hi for key, (lo, hi) in limits.items()):
        raise ValueError("Choose values within the displayed ranges.")
    params["seed"] = int(params["seed"])
    cfg = PlanningConfig(**params)
    if cfg.underload_utilization_threshold >= cfg.overload_utilization_threshold:
        raise ValueError(
            "The underload threshold must be below the overload threshold."
        )
    return cfg


def simulate(ds, cfg, inputs):
    template = inputs["template"]
    when = date.fromisoformat(inputs["effective"]).isoformat()
    sid = "SCEN_UI_" + template
    selected = inputs.get("reps", [])
    if template == "RESIGNATION" and not selected:
        raise ValueError("Select at least one representative.")
    if set(selected) - set(ds.dim_reps.rep_id):
        raise ValueError("Unknown representative.")
    spec = ScenarioSpec(
        scenario_id=sid,
        scenario_type=template,
        name=template.replace("_", " ").title(),
        effective_date=when,
        end_date=inputs.get("end_date"),
        selected_reps=selected,
        team_id=inputs.get("team"),
        new_joiner_count=int(inputs.get("count", 2)),
        ramp_factor=float(inputs.get("ramp", 0.5)),
        vertex_reps_from_otc1=int(inputs.get("rep1", 4)),
        vertex_reps_from_otc_gen=int(inputs.get("rep2", 4)),
        vertex_hcps_from_otc1=int(inputs.get("hcp1", 25)),
        vertex_hcps_from_otc_gen=int(inputs.get("hcp2", 25)),
    )
    if not 1 <= spec.new_joiner_count <= 10 or not 0.1 <= spec.ramp_factor <= 1:
        raise ValueError("Check the new joiner count and ramp factor.")
    shock, info = apply_scenario(ds, spec, config=cfg)
    greedy, greedy_report = optimize_scenario(
        shock, sid, config=cfg, method="greedy", effective_date=when
    )
    plan, report = optimize_scenario(
        shock,
        sid,
        config=cfg,
        preset=inputs["preset"],
        method="cpsat",
        allow_unserved_fallback=bool(inputs.get("fallback")),
        effective_date=when,
    )
    if not plan_verified(report):
        return dict(inputs=inputs, info=info, report=report, greedyReport=greedy_report,
                    handovers=[], owners=[], comparison=[], verified=False)
    owners = get_active_assignments_on(plan.fact_assignments, when, sid)
    base = metrics(ds, cfg, when=when)
    optimized = metrics(plan, cfg, sid, when)
    return dict(
        inputs=inputs,
        verified=True,
        info=info,
        report=report,
        greedyReport=greedy_report,
        comparison=[
            base,
            metrics(shock, cfg, sid, when),
            metrics(greedy, cfg, sid, when),
            optimized,
        ],
        owners=records(owners[["hcp_id", "rep_id", "team_id", "territory_id"]]),
        handovers=records(
            generate_handover_checklist(plan, sid, effective_date=when, config=cfg)
        ),
        summary=generate_summary(base, optimized)["summary"],
    )


def action(state, ds, req):
    """Keep uploaded rows, optimizer results and user preferences scoped to one session."""
    op = req["action"]
    if op == "settings":
        state["config"] = settings(req)
        state.pop("run", None)
        return "Settings saved. Planning metrics refreshed."
    if op == "simulate":
        state["run"] = simulate(ds, state["config"], req["inputs"])
        if not state["run"]["verified"]:
            return "Plan failed verification. Review the solver report before retrying."
        return "Scenario completed."
    if op == "sop":
        state["hits"] = search_sop_sections(req["query"], top_k=5)
        state["query"] = req["query"]
    if op == "export":
        result = export_sfe_v1(
            ds,
            out_dir=EXPORTS_DIR / "sfe_v1",
            scenario_id="BASELINE",
            config=state["config"],
        )
        if not result["validation"]["valid"]:
            raise ValueError("The exported files did not pass validation.")
        return "Baseline exported and validated in exports/sfe_v1."
    if op == "upload":
        state.pop("preview", None)
        state.pop("upload", None)
        buf = BytesIO(base64.b64decode(req["file"], validate=True))
        frame = (
            pd.read_excel(buf)
            if req["name"].lower().endswith(".xlsx")
            else pd.read_csv(buf)
        )
        frame.columns = frame.columns.astype(str)
        proposal = propose_column_mapping(frame, req["schema"])
        state["upload"] = (frame, proposal)
        state["preview"] = dict(name=req["name"], rows=len(frame), **asdict(proposal))
    if op == "validate":
        frame, proposal = state["upload"]
        mapping = {**proposal.exact_matches, **proposal.alias_matches}
        if req["confirm"]:
            mapping.update(
                {
                    p["source_column"]: p["suggested_column"]
                    for p in proposal.fuzzy_suggestions
                }
            )
        foreign_keys = None
        if proposal.table_type != "territories":
            directory = state.get("territory_directory")
            if directory is None:
                # Built-in directories support the demo and the public validation sample.
                directory = set(pd.read_csv(REPO_ROOT / "Data/examples/markets.csv").territory_id)
                if ds is not None:
                    directory.update(ds.dim_territories.territory_id)
            foreign_keys = {"territory_id": directory}
        result = validate_and_clean(
            frame, proposal.table_type, mapping, foreign_keys=foreign_keys,
            confirm_ambiguous=req["confirm"]
        )
        if proposal.table_type == "territories":
            if result.summary["accepted_rows"] and not result.summary["rejected_rows"]:
                state["territory_directory"] = set(result.accepted_df.territory_id)
                result.warnings.append("This directory now applies to subsequent previews in this session.")
            else:
                result.warnings.append("Directory unchanged. Fix any rejected rows before using this directory.")
        state["preview"].update(
            summary=result.summary,
            errors=result.errors,
            warnings=result.warnings,
            rejected=records(result.rejected_df),
        )
