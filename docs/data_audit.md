# Data Audit & Gap Analysis

**Repository:** `https://github.com/TheChoudhari/Pharma-SFE-Territory-Optimization`  
**Audit Date:** 2026-12-28  
**Disclaimer:** This repository contains **100% synthetic data** created for portfolio and educational purposes. It does not represent Dr. Reddy's Laboratories internal data, policies, physicians, or commercial results. Team labels (`PAIN-1`, `OTC-1`, `OTC GEN`, `Vertex`) are scenario labels only.

---

## 1. Existing Repository Assets

| Path | Role | Status |
|---|---|---|
| `src/generate_pharma_data.py` | Original synthetic dataset generator (6 tables, 24 months) | Preserved; note hardcoded `/home/claude/pharma_data` output path |
| `src/pharma_sql_analysis.py` | Original DuckDB 6-module SQL analysis (M1–M6) | Preserved; note hardcoded `/home/claude/...` paths |
| `Data/raw/*.csv` | Bundled synthetic raw tables (50 territories, 80 reps, 500 HCPs, 6 products, 5,701 sales, 17,019 call logs) | Unchanged original files |
| `Data/analysis/*.csv` | Pre-computed M1–M6 analytical outputs, `state_map_data.csv`, `kpi_summary.csv` | Unchanged original files |
| `screenshots/*.png` | Power BI dashboard screenshots (Executive Summary, Whitespace Analysis) | Preserved |
| `requirements.txt` | Original 6 dependencies (`pandas`, `numpy`, `duckdb`, `faker`, `matplotlib`, `geopandas`) | Extended with planning/API/UI/optimizer dependencies |

---

## 2. Actual Schema, Row Counts & Integrity Check (`Data/raw/`)

| Table | Rows × Cols | Primary Key | Nulls | Duplicate PKs | Date Coverage | Notes |
|---|---:|---|---:|---:|---|---|
| `territories.csv` | 50 × 8 | `territory_id` | 0 | 0 | Static | Columns: `territory_id`, `region`, `state`, `market_potential_index`, `urban_index`, `competitor_intensity`, `num_target_hcps`, `population_000s`. 24 unique US states (`AZ..WY`), 6 regions. |
| `reps.csv` | 80 × 8 | `rep_id` | 0 | 0 | Static (`hire_date`) | Columns: `rep_id`, `rep_name`, `territory_id`, `region`, `experience_years`, `hire_date`, `education`, `productivity_score`. |
| `physicians.csv` | 500 × 9 | `hcp_id` | 0 | 0 | Static | Columns: `hcp_id`, `hcp_name`, `territory_id`, `specialty`, `prescriber_tier` (`A`:106, `B`:173, `C`:221), `monthly_rx_volume`, `years_in_practice`, `hospital_affiliation`, `digital_engagement`. |
| `products.csv` | 6 × 8 | `product_id` | 0 | 0 | Static | Columns: `product_id`, `name`, `therapeutic_area`, `launch_year`, `list_price`, `market_share_pct`, `market_growth_rate`, `bcg_quadrant`. |
| `sales.csv` | 5,701 × 11 | `sale_id` | 0 | 0 | `2023-01-01` .. `2024-12-01` (24 months) | Columns: `sale_id`, `rep_id`, `territory_id`, `product_id`, `month`, `year`, `month_num`, `units_sold`, `revenue_usd`, `discount_pct`, `net_revenue_usd`. |
| `call_logs.csv` | 17,019 × 14 | `call_id` | 0 | 0 | `2023-01-01` .. `2024-12-30` (24 months) | Columns: `call_id`, `rep_id`, `hcp_id`, `territory_id`, `product_promoted`, `call_date`, `month`, `year`, `month_num`, `channel`, `call_outcome`, `converted`, `call_duration_min`, `samples_dropped`. |

### Foreign-Key Check Results (All Clean)
- `reps.territory_id -> territories.territory_id`: 0 orphans
- `physicians.territory_id -> territories.territory_id`: 0 orphans
- `sales.(rep_id, territory_id, product_id)`: 0 orphans
- `call_logs.(rep_id, hcp_id, territory_id, product_promoted)`: 0 orphans

### Observed Discrepancies vs. Existing README
1. **Unassigned territories:** 10 of 50 territories have **0 reps** and **0 sales** because `generate_pharma_data.py` sampled rep territories with replacement (`np.random.choice(territory_ids, N_REPS)`). One territory has 8 reps. Consequently `Data/analysis/m1_sales_performance.csv` has only **40 rows** (not 50).
2. **FY2024 vs. 2-year revenue:** README states `FY2024 Revenue: ~$14.3M`. Actual `sales.csv` totals are:
   - `2023`: **\$7,207,992.61**
   - `2024`: **\$7,064,693.71**
   - `Combined (2023–2024)`: **\$14,272,686.32**
3. **US state count:** `territories.csv` contains **24** unique US states, while `Data/analysis/state_map_data.csv` contains **23** rows (matching the README claim of 23 states).
4. **Hardcoded paths:** Both `src/generate_pharma_data.py` and `src/pharma_sql_analysis.py` reference `/home/claude/...` rather than repository-relative paths.
5. **PII-like synthetic names:** `reps.csv` (`rep_name`) and `physicians.csv` (`hcp_name`) contain Faker names. The new planning layer uses **pseudonymous IDs only** (`R001`, `H0001`, `T001`, etc.) and never passes raw names to APIs, exports, or optional AI summaries.
6. **US states are NOT Russian operational data:** The original `state` column uses US abbreviations. The new planning model generates coherent **fictional coordinates** `(x_km, y_km)` / fictional grid lat/lon explicitly labeled as simulated, never presenting US states as another country's geography.

---

## 3. Existing `Data/analysis/` Outputs

| File | Rows × Cols | Notes |
|---|---:|---|
| `kpi_summary.csv` | 1 × 10 | Aggregate KPIs |
| `m1_sales_performance.csv` | 40 × 13 | Missing the 10 zero-rep territories |
| `m2_whitespace_analysis.csv` | 50 × 15 | All 50 territories via LEFT JOIN |
| `m3_sfe_metrics.csv` | 80 × 23 | Rep-level SFE summary |
| `m4_hcp_coverage_gap.csv` | 500 × 15 | HCP coverage gap using Tier A/B/C |
| `m5_product_portfolio.csv` | 6 × 15 | BCG portfolio |
| `m6_promotional_response.csv` | 5 × 11 | Channel response & cost per conversion |
| `state_map_data.csv` | 23 × 7 | Aggregated by US state |

---

## 4. Gap Analysis for Planning Tool Requirements

| Requirement | Existing Repo | Action Taken |
|---|---|---|
| Dated Territory × Rep × HCP model with `effective_from`/`effective_to` (exclusive) | Missing (static FK only) | Build normalized dimension & effective-dated fact tables in `src/sfe/data_gen.py` and `src/sfe/model.py` |
| Teams (`PAIN-1`, `OTC-1`, `OTC GEN`, `Vertex`) & eligibility | Missing | Add `dim_teams` and eligibility flags; label clearly as scenario labels |
| Capacity model (working days, leave, admin, non-field, travel) | Missing | Add `fact_rep_capacity` and explicit travel/service calculations |
| R1–R4 HCP tiering (frozen across scenarios) | Uses Tier A/B/C | Add deterministic opportunity score & R4/R3/R2/R1 quantile tiering (20/30/30/20%) |
| Baseline KPIs (Workload Index, Potential Index, CV, p90–p10, R4 disruption) | Missing | Implement DuckDB SQL views + Python calculators in `src/sfe/metrics.py` |
| Scenario simulator (PAIN-1 attrition, Vertex carve-out, ramp-up, vacancy) | Missing | Build immutable baseline + isolated scenario engine in `src/sfe/scenarios.py` |
| Constrained optimizer (OR-Tools CP-SAT + Greedy + K-Means benchmark) | Missing | Implement `src/sfe/optimizer.py` with independent feasibility verifier |
| CSV/XLSX importer with alias mapping, fuzzy suggestions, validation & rejects | Missing | Build `src/sfe/importer.py` |
| `sfe_v1` versioned export (16 quarters + manifest) for Project 2 | Missing (24 months only) | Generate separate 16-quarter full demo & `sfe_v1` exporter in `src/sfe/exporter.py` |
| R4 Handover SOP & checklist generator | Missing | Add `docs/R4_handover_SOP.md` and `src/sfe/handovers.py` |
| Power BI clean CSVs, relationships & DAX measures | Partial (`Data/analysis`) | Export `exports/powerbi/` + `docs/powerbi_guide.md` |
| FastAPI backend & Streamlit dashboard | Missing | Build `src/api/main.py` and `src/app/dashboard.py` |
| Acceptance & integration tests | Missing | Add comprehensive `tests/` suite with hand-calculated fixtures |

---

## 5. Data Provenance Summary

| Field Class | Definition | Examples |
|---|---|---|
| **Observed (bundled synthetic source)** | Read directly from `Data/raw/*.csv` without modification | `territory_id`, `region`, `market_potential_index`, `monthly_rx_volume`, `sales.revenue_usd`, `call_logs.call_date` |
| **Derived** | Deterministically computed from observed/simulated inputs | `opportunity_score`, `r_tier` (R1–R4), `workload_index`, `potential_index`, `utilization`, `r4_disruption_rate` |
| **Simulated** | Generated deterministically with a fixed seed (`seed=42`) to fill missing planning fields | `team_id`, `x_km`/`y_km`, `working_days`, `leave_days`, `non_field_hours`, `vacancy_events`, 16-quarter `sfe_v1` series, `assigned_target` (null by default unless explicitly simulated) |

