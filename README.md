# Pharma Sales Force Effectiveness & Territory Optimization

**End-to-End Pharma SFE Planning Tool: Territory Alignment, Workload Balancing, Staffing-Shock Simulation, OR-Tools Optimization & R4 Handovers**

> **Disclaimer & Attribution:**
> This project uses **100% synthetic data** to simulate pharmaceutical sales territory planning, workload balancing, and resource allocation. All datasets, geographic coordinates, team names, and business scenarios are fictional and intended solely for educational and portfolio purposes. 
![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB-yellow?logo=duckdb)
![OR--Tools](https://img.shields.io/badge/Optimization-OR--Tools%20CP--SAT-green)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)

---

## Architecture Diagram

```mermaid
flowchart LR
    RAW["Data/raw/*.csv (Observed Synthetic 2023-2024)"] --> DG["src/sfe/data_gen.py (Seed=42, Fictional Grid)"]
    IMP["CSV/XLSX Upload"] --> IM["src/sfe/importer.py (Aliases, Fuzzy, Rejects)"]
    DG --> MODEL["src/sfe/model.py + DuckDB SQL Views"]
    MODEL --> MET["src/sfe/metrics.py (Indices, CV, R4 Disruption)"]
    MODEL --> SCEN["src/sfe/scenarios.py (PAIN-1, Vertex, Vacancy, Joiner)"]
    SCEN --> OPT["src/sfe/optimizer.py (Greedy, K-Means, OR-Tools CP-SAT)"]
    OPT --> HO["src/sfe/handovers.py (R4 Checklist + SOP Search)"]
    MODEL --> EXP["src/sfe/exporter.py (sfe_v1 + Power BI CSVs)"]
    MET --> API["src/api/main.py (FastAPI)"]
    OPT --> API
    HO --> API
    MET --> UI["src/app/dashboard.py (Streamlit dashboard)"]
    OPT --> UI
    HO --> UI
```

---

## Quick Start (Clean Local Setup)

```bash
cd Pharma-SFE-Territory-Optimization

# 1. Create virtual environment & install dependencies
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

# 2. One-command pipeline: build data, reconcile sales, export sfe_v1 & Power BI, run scenarios & reports
.venv/bin/python -m src.sfe.pipeline --seed 42 --solver-time-limit 4.0

# 3. Run acceptance, integration and dashboard tests
.venv/bin/pytest -v

# 4. Launch FastAPI backend (http://127.0.0.1:8000/docs)
.venv/bin/uvicorn src.api.main:app --reload --port 8000

# 5. Launch Streamlit dashboard (http://localhost:8501)
.venv/bin/streamlit run src/app/dashboard.py
```

---

## Dashboard guide

Use Streamlit 1.52.2 or newer. The dashboard loads its local assets and calls the planning modules directly, so it can run independently of the API. To use a different port, append `--server.port 8502` to the Streamlit command.

- **Dashboard** compares 2024 sales, units and field calls against the same period in 2023. Team totals use the rep’s simulated baseline team. Select a state to filter the territory ranking. The map uses legacy state codes from the synthetic source.
- **Analytics**, **Performance** and **HCP continuity** show the Q1 2025 plan. Filter by region or team, search for an ID and export matching records.
- **Scenario builder** compares a staffing or boundary change against the baseline, greedy allocation and CP-SAT. **Comparison** uses fictional coordinates in kilometers. **Handovers** provides the R4 checklist and procedure search.
- **Data quality** previews and validates CSV/XLSX files without replacing the baseline. **Settings** controls the seed, workload thresholds and solver time. Changing settings clears the current scenario.

Use the top-right menu on small screens. Scenario results and upload previews are session-local.

The bundled assets in `src/app/assets/` include [DM Sans](https://fontsource.org/fonts/dm-sans), [Lucide icons](https://lucide.dev/license) and simplified state outlines derived from [US Atlas](https://github.com/topojson/us-atlas). License files are included alongside them.

## Example API Requests

```bash
# Health check
curl http://127.0.0.1:8000/health

# Baseline KPIs + sales reconciliation + deterministic narrative
curl "http://127.0.0.1:8000/baseline?overload_threshold=1.0&underload_threshold=0.65"

# Create PAIN-1 attrition scenario (isolated copy; BASELINE immutable)
curl -X POST http://127.0.0.1:8000/scenarios \
  -H "Content-Type: application/json" \
  -d '{"scenario_id":"SCEN_DEMO","scenario_type":"PAIN1_ATTRITION","name":"PAIN-1 Demo","effective_date":"2025-01-01"}'

# Optimize with OR-Tools CP-SAT
curl -X POST http://127.0.0.1:8000/optimize \
  -H "Content-Type: application/json" \
  -d '{"scenario_id":"SCEN_DEMO","method":"cpsat","preset":"balanced","solver_time_limit_seconds":6.0}'

# Fetch R4 handover checklist
curl http://127.0.0.1:8000/scenarios/SCEN_DEMO/handovers

# Local deterministic SOP search with citations
curl "http://127.0.0.1:8000/sop/search?q=absent+outgoing+rep"
```

---

## Core Formulas & Assumptions

- **Required service hours:** `sum(planned_visits_qtr × minutes_per_visit / 60)`
- **Estimated travel hours:** `2 × (hypot(Δx, Δy) × 1.25 detour) × (planned_visits_qtr × 0.5 clustered trips) / 35 km/h` *(kept separate from observed travel)*
- **Available field hours:** `max(0, (working_days − leave_days) × hours_per_day − non_field_hours) × fte × ramp_factor` *(no double deductions)*
- **Utilization:** `planned_workload_hours / available_field_hours` *(zero capacity flagged explicitly with `NaN` utilization)*
- **Workload / Potential Index:** `100 × unit_value / peer_mean` within team & period; population CV (`ddof=0`)
- **R4 Disruption Rate:** `distinct eligible baseline R4 HCP–team pairs experiencing any owner change or coverage loss / distinct eligible baseline R4 pairs` *(counts intermediate switches even if final owner returns to baseline)*
- **Frozen Tiers (illustrative):** `R4` top 20%, `R3` next 30%, `R2` next 30%, `R1` bottom 20%

---

## Standardized `sfe_v1` Export (for Project 2 Integration)

Generated at `exports/sfe_v1/` (baseline only by default):
- `territories.csv` (`territory_id`, `region` — 50 rows)
- `territory_period.csv` (`territory_id`, `quarter_start`, `sales`, `assigned_target`, `market_potential`, `capacity_hours`, `planned_workload_hours`, `competition_index`, `as_of_date` — 800 rows = 50 territories × 16 quarters `2021-01-01 .. 2024-10-01`)
- `manifest.json` (seed, currency, units, date ranges, sources, simulation flags, validation summary)
- `sample/` (compact 5 territories × 4 quarters subset)

---

## What Was Reused vs. Added

| Category | Details |
|---|---|
| **Reused (preserved unchanged)** | `Data/raw/*.csv`, `Data/analysis/*.csv`, `screenshots/*.png`, `src/generate_pharma_data.py`, `src/pharma_sql_analysis.py` |
| **Added** | `src/sfe/` (`config`, `model`, `data_gen`, `metrics`, `importer`, `scenarios`, `optimizer`, `handovers`, `exporter`, `ai_summary`, `pipeline`), `src/api/main.py`, `src/app/dashboard.py`, `docs/data_audit.md`, `docs/R4_handover_SOP.md`, `docs/powerbi_guide.md`, `reports/business_report.md`, `tests/test_acceptance.py`, `tests/test_api_and_importer.py`, `.env.example`, `.gitignore`, `pyproject.toml` |

---

## Key Documentation & Artifacts

- Data audit & gap analysis: [`docs/data_audit.md`](docs/data_audit.md)
- R4 Handover SOP: [`docs/R4_handover_SOP.md`](docs/R4_handover_SOP.md)
- Power BI import guide & DAX measures: [`docs/powerbi_guide.md`](docs/powerbi_guide.md)
- Business report & honest findings: [`reports/business_report.md`](reports/business_report.md)
- Reproducible summary JSON: [`reports/run_summary.json`](reports/run_summary.json)

---

## Short Interview Walkthrough (One Decision & Trade-off)

> *"When 3 high-load reps exited `PAIN-1` (vacating 35 HCPs and 9 `R4` accounts), a greedy capacity rebalance restored 100% coverage and cut workload CV from `0.681` to `0.554`, **but** it triggered **39% `R4` disruption** (`30` avoidable moves). By switching to a constrained OR-Tools CP-SAT model with `low_disruption` weights, we restored 100% coverage with **zero avoidable `R4` moves** (`9.0%` disruption — strictly forced moves only), and our `balanced` preset traded 13 avoidable `R4` moves to cut `OTC GEN` CV from `0.641` to `0.204`. I also reported honestly that a 4-second `workload_first` run returned a worse feasible incumbent (`CV = 0.929`), proving why independent verification and explicit optimality-gap reporting matter in operations modeling."*

---

## Original Power BI Screenshots (Preserved)

![Executive Overview](screenshots/dashboard1_executive_summary.png)
![Whitespace Analysis](screenshots/dashboard2_whitespace_analysis.png)
