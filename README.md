# Pharma Sales Force Effectiveness & Territory Optimization

**[Open the live dashboard](https://pharma-sfe-ss.streamlit.app/)** · **[Targets & fairness](https://pharma-sfe-ss.streamlit.app/?view=targets)** · **[Dr. Reddy’s quarterly results](https://pharma-sfe-ss.streamlit.app/?view=dr-reddys)**

Explore sales by territory, simulate staffing changes and use OR-Tools to balance workloads and plan handovers.

| Territory planning · Synthetic data | Dr. Reddy’s · Public results |
| :--- | :--- |
| [![2024 sales, units sold, field calls and monthly sales by team](screenshots/live-dashboard.jpg)](https://pharma-sfe-ss.streamlit.app/) | [![Dr. Reddy’s Q3 FY26 revenue and Global Generics sales by market](screenshots/dr-reddys-results.jpg)](https://pharma-sfe-ss.streamlit.app/?view=dr-reddys) |

The planning demo uses synthetic teams, providers and assignments. The separate Dr. Reddy’s view compares 16 quarters of [public revenue data](Data/examples/) from earnings releases. This project uses no internal company records.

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
- **Dr. Reddy’s** shows public quarterly results separately from the synthetic plan. Choose a fiscal quarter and click a market to change the revenue chart. Each card compares the selected quarter to the same quarter a year earlier where available. Values appear in ₹ crore and export in the original ₹ millions. Append `?view=dr-reddys` to the dashboard URL to open this page directly.
- **Analytics**, **Performance** and **HCP continuity** show the Q1 2025 plan. Filter by region or team, search for an ID and export matching records.
- **Scenario builder** compares a staffing or boundary change against the baseline, greedy allocation and CP-SAT. **Comparison** uses fictional coordinates in kilometers. **Handovers** provides the R4 checklist and procedure search.
- **Data quality** previews and validates CSV/XLSX files without replacing the baseline. **Settings** controls the seed, workload thresholds and solver time. Changing settings clears the current scenario.

Use the top-right menu on small screens. Scenario results and upload previews are session-local.

The bundled assets in `src/app/assets/` include [DM Sans](https://fontsource.org/fonts/dm-sans), [Lucide icons](https://lucide.dev/license) and simplified state outlines derived from [US Atlas](https://github.com/topojson/us-atlas). License files are included alongside them.

## Target setting and fairness

[Open the target workspace](https://pharma-sfe-ss.streamlit.app/?view=targets) and try **Fair Share** for a single team and brand. All six views share the same selection. On smaller screens, choose the view from the section menu. The CSV export follows the chosen method and quarter. Fairness exports the regression table and Model comparison exports the full-year ranking.

| View | What to check |
| --- | --- |
| Diagnostics | Compare sales with targets and inspect performance to plan (PTP) by territory. |
| PTP distribution | Compare mean and median achievement, dispersion and the number of territories reaching plan. |
| Boom–bust | Find consecutive quarters that cross from at least 110% to at most 90% or vice versa. Q1 has no prior back-test. |
| Fairness | Screen prior sales, six-month growth, potential, competition, estimated share and region. R² ≥ 0.30 prompts investigation. Lower values cannot establish fairness. |
| Simulator | Adjust budget growth, the floor, cap and historical sales weight. Try changing the cap to see how the remaining budget moves. |
| Model comparison | Compare all five methods across four rolling quarters, inspect recommendations by region and open the suggested allocation. |

**Data and assumptions.** The demo uses synthetic USD sales grouped by territory, brand, simulated baseline team and quarter. The default roster covers 40 of 50 territories. Each filter selection defines a fresh allocation. Historical company quotas and local market shares are unavailable. Current targets are simulated from the trailing four-quarter average, with 5% growth by default. Local share uses a brand-level proxy. Public earnings stay separate from this exercise.

Each 2024 quarter uses the preceding four quarters to set targets before scoring them against observed sales. Default limits are −15% and +30% relative to the territory average. Fair Share weights history at 60% and opportunity at 40%. Two variants blend this with estimated untapped market or doctor reach adjusted for competition. Linear trend extrapolates four observations. All methods respect the same budget to the cent. Missing transactions in the bundled extract count as zero. Territories without prior sales need manual review and zero targets have no PTP.

The illustrative ranking weights absolute target error relative to sales (45%), mean quarterly peak R² (40%) and absolute target changes relative to the current budget (15%). Regional rankings use numeric factors within each region and require at least five valid territories per quarter. Treat rankings as exploratory and validate them on new periods before use. The [calculation module](src/sfe/targets.py) and [edge case tests](tests/test_targets.py) document the assumptions.

## Reproduce the revenue and planning checks

In **Data quality**, select **territory_period**, choose [DRL_market_quarters_INR.csv](Data/examples/DRL_market_quarters_INR.csv), then use **Preview file** and **Validate rows**. A fresh session should accept all 64 rows. To preview your own territory IDs, first validate a clean **territories** file. Its directory replaces the default demo and sample IDs in that session. Validation leaves the planning baseline unchanged.

[Validation results](reports/validation.md) cover the public figures, deliberately invalid inputs and synthetic staffing scenarios. Run `python -m pytest -q` and `python -m src.sfe.pipeline --seed 42 --solver-time-limit 4` to repeat the regression suite and demo plans. Report paths in `run_summary.json` are relative to the reports directory.

**Scenario rules**

- Use a unique scenario ID. Resignation, reduced headcount and temporary vacancy require explicit rep selections. A temporary vacancy also needs an exclusive `end_date`. Original ownership and capacity resume that day.
- Locked assignments stay with their owner. If the selected staffing change makes a lock impossible, the plan fails verification. Review the conflict before trying again.
- The API optimizes from the original scenario and uses its effective date. It returns HTTP 409 for unverified plans. Handovers require a verified plan. A failed retry leaves any previously verified plan intact.
- The standalone generator and SQL analysis use `outputs/pharma_data` and `outputs/pharma_analysis`. Set `SFE_LEGACY_DIR` to choose another output root.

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
| **Original components** | `Data/raw/*.csv`, `Data/analysis/*.csv`, `screenshots/*.png`, `src/generate_pharma_data.py`, `src/pharma_sql_analysis.py` |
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

In the seed 42 simulation, three PAIN-1 departures left 35 providers without owners. Greedy allocation restored coverage and disrupted 39 of 100 R4 relationships. The low-disruption plan also restored coverage, with 20 disrupted relationships and about 142 additional estimated travel hours compared with greedy. These are time-limited simulation results. See the [business report](reports/business_report.md) for the full comparison.

---

## Original Power BI Screenshots (Preserved)

![Executive Overview](screenshots/dashboard1_executive_summary.png)
![Whitespace Analysis](screenshots/dashboard2_whitespace_analysis.png)
