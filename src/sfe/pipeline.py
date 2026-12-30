"""One-command demo data build, optimization, export, and reproducible report pipeline.

Usage:
    python -m src.sfe.pipeline
    python -m src.sfe.pipeline --seed 42 --output-dir Data/generated
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from os.path import relpath
from typing import Any, Dict

import pandas as pd

from .config import EXPORTS_DIR, GENERATED_DATA_DIR, RAW_DATA_DIR, REPORTS_DIR, PlanningConfig
from .data_gen import build_planning_dataset
from .exporter import export_powerbi_package, export_sfe_v1
from .handovers import generate_handover_checklist
from .metrics import (
    compute_rep_metrics,
    compute_territory_metrics,
    summarize_scenario_kpis,
)
from .model import find_overlapping_assignments, reconcile_sales
from .optimizer import optimize_scenario, plan_verified
from .scenarios import apply_scenario, build_default_scenarios


def run_full_pipeline(
    seed: int = 42,
    output_dir: Path = GENERATED_DATA_DIR,
    export_dir: Path = EXPORTS_DIR,
    reports_dir: Path = REPORTS_DIR,
    solver_time_limit: float = 8.0,
) -> Dict[str, Any]:
    """Execute end-to-end synthetic build, baseline KPIs, scenarios, optimization, and exports."""
    cfg = PlanningConfig(seed=seed, solver_time_limit_seconds=solver_time_limit)
    reports_dir.mkdir(parents=True, exist_ok=True)
    export_dir.mkdir(parents=True, exist_ok=True)

    # 1. Build immutable baseline planning dataset
    baseline = build_planning_dataset(config=cfg, raw_dir=RAW_DATA_DIR, save_to=output_dir)

    # Reconcile sales against raw CSV if present
    raw_sales = pd.read_csv(RAW_DATA_DIR / "sales.csv") if (RAW_DATA_DIR / "sales.csv").exists() else None
    sales_recon = reconcile_sales(baseline, raw_sales_df=raw_sales)
    overlaps = find_overlapping_assignments(baseline.fact_assignments, scenario_id="BASELINE")

    if not sales_recon["reconciled"] or not overlaps.empty:
        raise ValueError("Baseline integrity checks failed. Exports withheld.")

    # 2. Compute baseline metrics
    rep_base = compute_rep_metrics(baseline, scenario_id="BASELINE", config=cfg)
    terr_base = compute_territory_metrics(baseline, scenario_id="BASELINE", config=cfg)
    base_kpis = summarize_scenario_kpis(baseline, scenario_id="BASELINE", config=cfg)

    rep_base.to_csv(reports_dir / "baseline_rep_metrics.csv", index=False)
    terr_base.to_csv(reports_dir / "baseline_territory_metrics.csv", index=False)

    # 3. Export sfe_v1 (BASELINE ONLY by default) & Power BI CSVs
    sfe_v1_res = export_sfe_v1(baseline, out_dir=export_dir / "sfe_v1", scenario_id="BASELINE", config=cfg)
    pbi_dir = export_powerbi_package(baseline, rep_base, terr_base, out_dir=export_dir / "powerbi")

    # 4. Run ready-to-run scenarios + preset comparisons
    scenario_results: Dict[str, Any] = {}
    failed_plans = []
    for spec in build_default_scenarios():
        scen_ds, scen_info = apply_scenario(baseline, spec, config=cfg)
        raw_scen_kpis = summarize_scenario_kpis(scen_ds, scenario_id=spec.scenario_id, config=cfg)

        # Greedy baseline under same shock
        greedy_ds, greedy_report = optimize_scenario(
            scen_ds, spec.scenario_id, config=cfg, method="greedy", effective_date=spec.effective_date
        )
        if not plan_verified(greedy_report):
            failed_plans.append(f"{spec.scenario_id}/greedy")
        greedy_kpis = summarize_scenario_kpis(greedy_ds, scenario_id=spec.scenario_id, config=cfg)

        # OR-Tools CP-SAT presets (balanced for all; also low_disruption & workload_first for PAIN-1)
        presets_to_run = ["low_disruption", "balanced", "workload_first"] if spec.scenario_id == "SCEN_PAIN1_ATTR" else ["balanced"]
        cpsat_runs = {}
        for preset in presets_to_run:
            opt_ds, opt_report = optimize_scenario(
                scen_ds, spec.scenario_id, config=cfg, preset=preset, method="cpsat", effective_date=spec.effective_date
            )
            opt_kpis = summarize_scenario_kpis(opt_ds, scenario_id=spec.scenario_id, config=cfg)
            verified = plan_verified(opt_report)
            ho_df = None
            if verified:
                ho_df = generate_handover_checklist(opt_ds, spec.scenario_id, effective_date=spec.effective_date, config=cfg)
            else:
                failed_plans.append(f"{spec.scenario_id}/{preset}")
            if preset == "balanced":
                reps_file = reports_dir / f"{spec.scenario_id.lower()}_balanced_reps.csv"
                handover_file = reports_dir / f"{spec.scenario_id.lower()}_handovers.csv"
                if verified:
                    compute_rep_metrics(opt_ds, scenario_id=spec.scenario_id, config=cfg).to_csv(reps_file, index=False)
                    ho_df.to_csv(handover_file, index=False)
                else:
                    # Do not expose stale generated reports from an earlier successful run.
                    reps_file.unlink(missing_ok=True)
                    handover_file.unlink(missing_ok=True)
            cpsat_runs[preset] = {
                "solver_report": opt_report,
                "kpis": {k: v for k, v in opt_kpis.items() if k != "r4_disruption"},
                "r4_disruption": {k: v for k, v in opt_kpis["r4_disruption"].items() if k != "details"},
                "handover_count": len(ho_df) if verified else 0,
            }

        scenario_results[spec.scenario_id] = {
            "spec": {"scenario_id": spec.scenario_id, "scenario_type": spec.scenario_type, "name": spec.name},
            "info": scen_info,
            "unoptimized_shock_kpis": {k: v for k, v in raw_scen_kpis.items() if k != "r4_disruption"},
            "greedy": {
                "solver_report": greedy_report,
                "kpis": {k: v for k, v in greedy_kpis.items() if k != "r4_disruption"},
                "r4_disruption": {k: v for k, v in greedy_kpis["r4_disruption"].items() if k != "details"},
            },
            "cpsat": cpsat_runs,
        }

    # 5. Persist reproducible JSON summary
    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "is_synthetic": True,
        "planning_quarter": cfg.planning_quarter,
        "as_of_date": cfg.as_of_date,
        "data_provenance": baseline.metadata,
        "sales_reconciliation": sales_recon,
        "baseline_overlapping_assignments": int(len(overlaps)),
        "baseline_kpis": {k: v for k, v in base_kpis.items() if k != "r4_disruption"},
        "sfe_v1_export": {
            "export_dir": relpath(sfe_v1_res["export_dir"], reports_dir),
            "validation": sfe_v1_res["validation"],
        },
        "powerbi_export_dir": relpath(pbi_dir, reports_dir),
        "failed_plans": failed_plans,
        "scenarios": scenario_results,
    }
    (reports_dir / "run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full Pharma SFE planning pipeline.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=GENERATED_DATA_DIR)
    parser.add_argument("--export-dir", type=Path, default=EXPORTS_DIR)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--solver-time-limit", type=float, default=8.0)
    args = parser.parse_args()

    res = run_full_pipeline(
        seed=args.seed,
        output_dir=args.output_dir,
        export_dir=args.export_dir,
        reports_dir=args.reports_dir,
        solver_time_limit=args.solver_time_limit,
    )
    if res["failed_plans"]:
        raise SystemExit(f"Plans failed verification: {res['failed_plans']}. See run_summary.json.")
    print("Pipeline complete!")
    print(f"  Baseline workload CV: {res['baseline_kpis']['workload_cv']}")
    print(f"  Sales reconciled:     {res['sales_reconciliation']['reconciled']}")
    print(f"  sfe_v1 valid:         {res['sfe_v1_export']['validation']['valid']}")
    print(f"  Summary saved to:     {args.reports_dir / 'run_summary.json'}")


if __name__ == "__main__":
    main()

