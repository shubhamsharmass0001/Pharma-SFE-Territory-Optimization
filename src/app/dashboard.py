"""Streamlit Planning Dashboard for Pharma SFE Territory Alignment & Workload Balancing.

Run locally:
    streamlit run src/app/dashboard.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure repository root is on sys.path when launched via `streamlit run`
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import plotly.express as px
import streamlit as st

from src.sfe.ai_summary import generate_summary
from src.sfe.config import (
    DATA_DICTIONARY,
    EXPORTS_DIR,
    GENERATED_DATA_DIR,
    RAW_DATA_DIR,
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
from src.sfe.model import TABLE_GRAINS, PlanningDataset, find_overlapping_assignments, reconcile_sales
from src.sfe.optimizer import optimize_scenario
from src.sfe.scenarios import ScenarioSpec, apply_scenario


st.set_page_config(
    page_title="Pharma SFE Territory Alignment & Workload Balancing",
    page_icon="📊",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def load_baseline_dataset(seed: int = 42) -> PlanningDataset:
    if seed == 42 and (GENERATED_DATA_DIR / "dim_territories.csv").exists():
        meta_path = GENERATED_DATA_DIR / "metadata.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        return PlanningDataset.load_csvs(GENERATED_DATA_DIR, metadata=meta)
    return build_planning_dataset(config=PlanningConfig(seed=seed), raw_dir=RAW_DATA_DIR, save_to=None)


# ── Header & Visible Synthetic Banner ─────────────────────────────────────────
st.title("Pharmaceutical Territory Alignment & Workload Balancing")
st.warning(
    "**SYNTHETIC PORTFOLIO DEMO** — All planning data, fictional coordinates, team labels "
    "(`PAIN-1`, `OTC-1`, `OTC GEN`, `Vertex`), and business rules are adjustable demo assumptions. "
    "Pseudonymous IDs only (`R001`, `H0001`, `T001`). Not affiliated with or sourced from Dr. Reddy's internal data."
)

# ── Sidebar Controls ──────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Planning Controls")
    seed = st.number_input("Random Seed", min_value=1, max_value=9999, value=42, step=1)
    overload_thr = st.slider("Overload Utilization Threshold", 0.80, 1.50, 1.00, 0.05)
    underload_thr = st.slider("Underload Utilization Threshold", 0.30, 0.90, 0.65, 0.05)
    max_util_limit = st.slider("Optimizer Max Utilization Limit", 0.90, 1.60, 1.15, 0.05)
    solver_time = st.slider("CP-SAT Time Limit (s)", 1.0, 20.0, 6.0, 1.0)
    st.divider()

baseline = load_baseline_dataset(int(seed))
cfg = PlanningConfig(
    seed=int(seed),
    overload_utilization_threshold=float(overload_thr),
    underload_utilization_threshold=float(underload_thr),
    max_utilization_limit=float(max_util_limit),
    solver_time_limit_seconds=float(solver_time),
)

with st.sidebar:
    st.markdown(f"**Active Dataset:** Bundled Demo (`seed={seed}`)")
    st.markdown(f"**Planning Quarter:** `{cfg.planning_quarter}`")
    st.markdown(f"**Sample Size:** {len(baseline.dim_territories)} terr / {len(baseline.dim_reps)} reps / {len(baseline.dim_hcps)} HCPs")
    st.markdown(f"**Raw Coverage:** `{baseline.metadata.get('raw_date_range', '2023-01 .. 2024-12')}`")
    st.markdown(f"**sfe_v1 Horizon:** `{baseline.metadata.get('sfe_v1_quarter_range', '2021-01 .. 2024-10')}`")
    if st.button("Export sfe_v1 (Baseline Only)"):
        res = export_sfe_v1(baseline, out_dir=EXPORTS_DIR / "sfe_v1", scenario_id="BASELINE", config=cfg)
        st.success(f"Exported to `{res['export_dir']}` (valid={res['validation']['valid']})")

# ── Precompute Baseline ───────────────────────────────────────────────────────
rep_base = compute_rep_metrics(baseline, scenario_id="BASELINE", config=cfg)
terr_base = compute_territory_metrics(baseline, scenario_id="BASELINE", config=cfg)
base_kpis = summarize_scenario_kpis(baseline, scenario_id="BASELINE", config=cfg)

tabs = st.tabs([
    "1. Data Quality",
    "2. Baseline",
    "3. HCP Continuity",
    "4. Scenario Builder",
    "5. Comparison",
    "6. Handovers",
])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1: DATA QUALITY & IMPORTER
# ══════════════════════════════════════════════════════════════════════════════
with tabs[0]:
    st.subheader("Data Quality, Reconciliation & Provenance")
    raw_sales = pd.read_csv(RAW_DATA_DIR / "sales.csv") if (RAW_DATA_DIR / "sales.csv").exists() else None
    recon = reconcile_sales(baseline, raw_sales_df=raw_sales)
    overlaps = find_overlapping_assignments(baseline.fact_assignments, scenario_id="BASELINE")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Sales Reconciled", "PASS" if recon["reconciled"] else "FAIL")
    c2.metric("Raw Sales Total", f"${recon['raw_total_usd']:,.0f}")
    c3.metric("Fact Sales Total", f"${recon['fact_sales_total_usd']:,.0f}")
    c4.metric("Overlapping Primary Owners", len(overlaps))

    st.markdown("#### Table Grains")
    grain_df = pd.DataFrame([{"table": k, "grain": v} for k, v in TABLE_GRAINS.items()])
    st.dataframe(grain_df, use_container_width=True, hide_index=True)

    st.markdown("#### Data Dictionary (Observed vs. Derived vs. Simulated)")
    st.dataframe(pd.DataFrame(DATA_DICTIONARY), use_container_width=True, hide_index=True)

    st.divider()
    st.markdown("#### Real-File CSV/XLSX Importer (Preview & Validation)")
    imp_type = st.selectbox("Target Schema", ["territories", "reps", "hcps", "territory_period"])
    uploaded = st.file_uploader("Upload CSV or XLSX (original file untouched)", type=["csv", "xlsx"])
    if uploaded is not None:
        up_df = pd.read_csv(uploaded) if uploaded.name.lower().endswith(".csv") else pd.read_excel(uploaded)
        proposal = propose_column_mapping(up_df, imp_type)
        st.write("**Exact matches:**", proposal.exact_matches)
        st.write("**Alias matches:**", proposal.alias_matches)
        if proposal.fuzzy_suggestions:
            st.warning("Ambiguous fuzzy matches require confirmation before import:")
            st.dataframe(pd.DataFrame(proposal.fuzzy_suggestions), use_container_width=True, hide_index=True)
        confirm = st.checkbox("Confirm fuzzy suggestions", value=False)
        mapping = {**proposal.exact_matches, **proposal.alias_matches}
        if confirm:
            for s in proposal.fuzzy_suggestions:
                mapping[s["source_column"]] = s["suggested_column"]
        if st.button("Validate File"):
            vres = validate_and_clean(up_df, imp_type, mapping, confirm_ambiguous=confirm)
            st.json(vres.summary)
            if vres.errors:
                st.error("; ".join(vres.errors))
            if not vres.rejected_df.empty:
                st.markdown("**Rejected Rows**")
                st.dataframe(vres.rejected_df, use_container_width=True, hide_index=True)
    else:
        st.info("Upload a CSV/XLSX file above to preview alias/fuzzy mapping and row validation.")

# ══════════════════════════════════════════════════════════════════════════════
# TAB 2: BASELINE
# ══════════════════════════════════════════════════════════════════════════════
with tabs[1]:
    st.subheader("Baseline Workload & Capacity Diagnosis")
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Active Reps", base_kpis["active_reps"], delta=f"{base_kpis['zero_capacity_reps']} zero-cap")
    k2.metric("Workload CV (pop)", f"{base_kpis['workload_cv']:.3f}" if base_kpis["workload_cv"] is not None else "N/A")
    k3.metric("p90–p10 Gap (hrs)", f"{base_kpis['workload_p90_p10_gap']:.1f}" if base_kpis["workload_p90_p10_gap"] is not None else "N/A")
    k4.metric("Overloaded Reps", base_kpis["overloaded_reps"])
    k5.metric("Underloaded Reps", base_kpis["underloaded_reps"])

    view_mode = st.radio("View Level", ["Rep View", "Territory View"], horizontal=True)
    teams_avail = sorted(rep_base["team_id"].dropna().unique().tolist())
    sel_teams = st.multiselect("Filter Teams", teams_avail, default=teams_avail)

    if view_mode == "Rep View":
        f_rep = rep_base[rep_base["team_id"].isin(sel_teams)]
        col_l, col_r = st.columns(2)
        with col_l:
            fig_sc = px.scatter(
                f_rep,
                x="workload_index",
                y="potential_index",
                color="load_status",
                symbol="team_id",
                hover_data=["rep_id", "planned_workload_hours", "available_field_hours", "utilization", "assigned_hcps"],
                title="Workload Index vs. Potential Index (Peer Mean = 100)",
            )
            fig_sc.add_vline(x=100, line_dash="dash", line_color="gray")
            fig_sc.add_hline(y=100, line_dash="dash", line_color="gray")
            st.plotly_chart(fig_sc, use_container_width=True)
        with col_r:
            fig_hist = px.histogram(
                f_rep,
                x="utilization",
                color="team_id",
                nbins=20,
                title="Rep Utilization Distribution (Planned / Available Hours)",
            )
            fig_hist.add_vline(x=overload_thr, line_dash="dash", line_color="red", annotation_text="Overload")
            fig_hist.add_vline(x=underload_thr, line_dash="dash", line_color="orange", annotation_text="Underload")
            st.plotly_chart(fig_hist, use_container_width=True)

        st.dataframe(f_rep, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Rep Baseline CSV",
            f_rep.to_csv(index=False).encode("utf-8"),
            file_name="baseline_rep_metrics.csv",
            mime="text/csv",
        )
    else:
        st.dataframe(terr_base, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Territory Baseline CSV",
            terr_base.to_csv(index=False).encode("utf-8"),
            file_name="baseline_territory_metrics.csv",
            mime="text/csv",
        )

    st.info(generate_summary(base_kpis)["summary"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 3: HCP CONTINUITY & TIERING
# ══════════════════════════════════════════════════════════════════════════════
with tabs[2]:
    st.subheader("HCP Tiering (Frozen R1–R4) & Continuity Metrics")
    st.caption(
        "Illustrative tier definition: R4 = top 20% opportunity score, R3 = next 30%, R2 = next 30%, R1 = bottom 20%. "
        "Tiers remain frozen across all scenario comparisons."
    )
    tier_summary = (
        baseline.dim_hcps.groupby("r_tier", as_index=False)
        .agg(
            hcp_count=("hcp_id", "nunique"),
            avg_opportunity_score=("opportunity_score", "mean"),
            total_planned_visits_qtr=("planned_visits_qtr", "sum"),
            total_service_hours_qtr=("planned_service_hours_qtr", "sum"),
            locked_hcps=("is_locked", "sum"),
        )
        .sort_values("r_tier", ascending=False)
    )
    c_a, c_b = st.columns([1, 1.3])
    with c_a:
        st.dataframe(tier_summary, use_container_width=True, hide_index=True)
    with c_b:
        fig_t = px.bar(
            tier_summary,
            x="r_tier",
            y="total_service_hours_qtr",
            color="r_tier",
            title="Planned Quarterly Service Hours by Frozen HCP Tier",
            hover_data=["hcp_count", "total_planned_visits_qtr"],
        )
        st.plotly_chart(fig_t, use_container_width=True)

    st.markdown(
        "**R4 Disruption Rate Definition:** Distinct eligible baseline `R4` HCP–team pairs experiencing any "
        "owner change or coverage loss during the window ÷ distinct eligible baseline `R4` pairs "
        "(intermediate changes included even if final owner returns to baseline; pending first visits marked censored)."
    )

# ══════════════════════════════════════════════════════════════════════════════
# TAB 4: SCENARIO BUILDER
# ══════════════════════════════════════════════════════════════════════════════
with tabs[3]:
    st.subheader("Scenario Builder & Optimizer")
    scen_choice = st.selectbox(
        "Choose Scenario Template",
        [
            "PAIN1_ATTRITION",
            "VERTEX_REDEPLOYMENT",
            "TERRITORY_REDISTRIBUTION",
            "NEW_JOINER",
            "RESIGNATION",
        ],
    )
    col1, col2, col3 = st.columns(3)
    eff_date = col1.text_input("Effective Date (ISO)", value="2025-01-01")
    preset = col2.selectbox("OR-Tools Preset", ["balanced", "low_disruption", "workload_first"])
    allow_fallback = col3.checkbox("Allow min-unserved fallback if infeasible", value=False)

    custom_reps = []
    v_r1, v_r2, v_h1, v_h2 = 4, 4, 25, 25
    nj_count, nj_ramp = 2, 0.5
    if scen_choice == "RESIGNATION":
        custom_reps = st.multiselect("Select Reps to Vacate", baseline.dim_reps["rep_id"].tolist()[:20], default=baseline.dim_reps["rep_id"].tolist()[:2])
    elif scen_choice == "VERTEX_REDEPLOYMENT":
        vc1, vc2, vc3, vc4 = st.columns(4)
        v_r1 = vc1.number_input("Reps from OTC-1", 1, 10, 4)
        v_r2 = vc2.number_input("Reps from OTC GEN", 1, 10, 4)
        v_h1 = vc3.number_input("HCPs from OTC-1", 5, 60, 25)
        v_h2 = vc4.number_input("HCPs from OTC GEN", 5, 60, 25)
    elif scen_choice == "NEW_JOINER":
        nc1, nc2 = st.columns(2)
        nj_count = nc1.number_input("New Joiners", 1, 10, 2)
        nj_ramp = nc2.slider("Initial Ramp Factor", 0.1, 1.0, 0.5, 0.05)

    if st.button("Run Scenario + Greedy + OR-Tools CP-SAT", type="primary"):
        sid = f"SCEN_UI_{scen_choice[:8]}"
        spec = ScenarioSpec(
            scenario_id=sid,
            scenario_type=scen_choice,
            name=f"{scen_choice} ({preset})",
            effective_date=eff_date,
            selected_reps=custom_reps,
            new_joiner_count=int(nj_count),
            ramp_factor=float(nj_ramp),
            vertex_reps_from_otc1=int(v_r1),
            vertex_reps_from_otc_gen=int(v_r2),
            vertex_hcps_from_otc1=int(v_h1),
            vertex_hcps_from_otc_gen=int(v_h2),
        )
        with st.spinner("Running scenario, greedy baseline, and OR-Tools CP-SAT..."):
            shock_ds, scen_info = apply_scenario(baseline, spec, config=cfg)
            greedy_ds, greedy_rep = optimize_scenario(shock_ds, sid, config=cfg, method="greedy", effective_date=eff_date)
            opt_ds, opt_rep = optimize_scenario(
                shock_ds, sid, config=cfg, preset=preset, method="cpsat",
                allow_unserved_fallback=allow_fallback, effective_date=eff_date,
            )
            ho_df = generate_handover_checklist(opt_ds, sid, effective_date=eff_date, config=cfg)

        st.session_state["last_run"] = {
            "spec": spec,
            "info": scen_info,
            "shock_ds": shock_ds,
            "greedy_ds": greedy_ds,
            "greedy_report": greedy_rep,
            "opt_ds": opt_ds,
            "opt_report": opt_rep,
            "handovers": ho_df,
        }
        st.success(f"Completed `{sid}` — Overall status: **{opt_rep['overall_status']}**")

        if "vertex_reconciliation" in scen_info:
            st.markdown("#### Vertex Carve-out Reconciliation")
            vr = scen_info["vertex_reconciliation"]
            st.write(f"**Conserved:** `{vr['conserved']}` | Duplicate rep-team capacity: `{vr['duplicate_rep_team_capacity_count']}`")
            st.dataframe(pd.DataFrame(vr["teams"]), use_container_width=True, hide_index=True)

# ══════════════════════════════════════════════════════════════════════════════
# TAB 5: COMPARISON
# ══════════════════════════════════════════════════════════════════════════════
with tabs[4]:
    st.subheader("Before vs. After Comparison & Maps")
    if "last_run" not in st.session_state:
        st.info("Run a scenario in the **Scenario Builder** tab first to view comparisons and before/after maps.")
    else:
        run = st.session_state["last_run"]
        sid = run["spec"].scenario_id
        eff = run["spec"].effective_date
        g_kpis = summarize_scenario_kpis(run["greedy_ds"], scenario_id=sid, as_of_date=eff, config=cfg)
        o_kpis = summarize_scenario_kpis(run["opt_ds"], scenario_id=sid, as_of_date=eff, config=cfg)

        comp_df = pd.DataFrame([
            {
                "Plan": "Baseline",
                "Active Reps": base_kpis["active_reps"],
                "Workload CV": base_kpis["workload_cv"],
                "p90–p10 Gap (hrs)": base_kpis["workload_p90_p10_gap"],
                "Overloaded": base_kpis["overloaded_reps"],
                "Underloaded": base_kpis["underloaded_reps"],
                "Unassigned HCPs": base_kpis["unassigned_hcps"],
                "Est. Travel (hrs)": base_kpis["total_estimated_travel_hours"],
                "R4 Disruption %": 0.0,
            },
            {
                "Plan": "Greedy Capacity",
                "Active Reps": g_kpis["active_reps"],
                "Workload CV": g_kpis["workload_cv"],
                "p90–p10 Gap (hrs)": g_kpis["workload_p90_p10_gap"],
                "Overloaded": g_kpis["overloaded_reps"],
                "Underloaded": g_kpis["underloaded_reps"],
                "Unassigned HCPs": g_kpis["unassigned_hcps"],
                "Est. Travel (hrs)": g_kpis["total_estimated_travel_hours"],
                "R4 Disruption %": g_kpis["r4_disruption"]["r4_disruption_rate_pct"],
            },
            {
                "Plan": f"OR-Tools CP-SAT",
                "Active Reps": o_kpis["active_reps"],
                "Workload CV": o_kpis["workload_cv"],
                "p90–p10 Gap (hrs)": o_kpis["workload_p90_p10_gap"],
                "Overloaded": o_kpis["overloaded_reps"],
                "Underloaded": o_kpis["underloaded_reps"],
                "Unassigned HCPs": o_kpis["unassigned_hcps"],
                "Est. Travel (hrs)": o_kpis["total_estimated_travel_hours"],
                "R4 Disruption %": o_kpis["r4_disruption"]["r4_disruption_rate_pct"],
            },
        ])
        st.dataframe(comp_df, use_container_width=True, hide_index=True)

        st.markdown("#### Independent Verification & Solver Report")
        st.json(run["opt_report"]["independent_verification"])

        # Fictional planar map comparison
        m_left, m_right = st.columns(2)
        hcp_base_map = baseline.dim_hcps[["hcp_id", "x_km", "y_km", "r_tier", "team_id"]]
        with m_left:
            fig_mb = px.scatter(
                hcp_base_map, x="x_km", y="y_km", color="team_id", symbol="r_tier",
                hover_data=["hcp_id"], title="Baseline Fictional Grid (km) — Not US/Russia Geo",
            )
            st.plotly_chart(fig_mb, use_container_width=True)
        with m_right:
            opt_asgn = run["opt_ds"].fact_assignments
            opt_cur = opt_asgn[(opt_asgn["scenario_id"] == sid) & (opt_asgn["effective_to"].isna())][["hcp_id", "team_id", "rep_id"]]
            hcp_opt_map = baseline.dim_hcps[["hcp_id", "x_km", "y_km", "r_tier"]].merge(opt_cur, on="hcp_id", how="left")
            fig_mo = px.scatter(
                hcp_opt_map, x="x_km", y="y_km", color="team_id", symbol="r_tier",
                hover_data=["hcp_id", "rep_id"], title=f"Optimized Plan ({sid}) Fictional Grid (km)",
            )
            st.plotly_chart(fig_mo, use_container_width=True)

        st.info(generate_summary(base_kpis, o_kpis)["summary"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 6: HANDOVERS & SOP RETRIEVAL
# ══════════════════════════════════════════════════════════════════════════════
with tabs[5]:
    st.subheader("R4 HCP Handover Checklists & SOP Search")
    if "last_run" in st.session_state and not st.session_state["last_run"]["handovers"].empty:
        ho = st.session_state["last_run"]["handovers"]
        hc1, hc2, hc3 = st.columns(3)
        hc1.metric("Impacted R4 Pairs", len(ho))
        hc2.metric("Absent Outgoing Reps", int((~ho["outgoing_available"]).sum()))
        hc3.metric("Overdue Items", int(ho["overdue_flag"].sum()))
        st.dataframe(ho, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Handover Checklist CSV",
            ho.to_csv(index=False).encode("utf-8"),
            file_name=f"{st.session_state['last_run']['spec'].scenario_id}_handovers.csv",
            mime="text/csv",
        )
    else:
        st.info("Run a scenario in **Scenario Builder** to generate its R4 handover checklist.")

    st.divider()
    st.markdown("#### Local SOP Retrieval (Deterministic Section Search)")
    q = st.text_input("Search docs/R4_handover_SOP.md", value="absent outgoing rep escalation")
    if q:
        hits = search_sop_sections(q, top_k=3)
        for h in hits:
            with st.expander(f"{h['section']} — citation: {h['citation']}"):
                st.write(h["excerpt"])

