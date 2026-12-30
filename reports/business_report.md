# Pharma SFE Territory Alignment & Workload Balancing — Business Report

> **Data Disclaimer:** All results below come from a **100% synthetic portfolio simulation** (`seed=42`, pseudonymous IDs only). Team names (`PAIN-1`, `OTC-1`, `OTC GEN`, `Vertex`) are scenario labels only. This report does not represent Dr. Reddy's internal data, policies, or commercial results.

---

## 1. Run Configuration & Provenance

| Parameter | Value |
|---|---|
| Random seed | `42` |
| Planning quarter | `2025-01-01` (`as_of_date = 2024-12-31`) |
| Sample size | 50 territories, 80 reps, 500 HCPs (6 products) |
| Raw source coverage | `2023-01-01 .. 2024-12-01` (24 months; `Data/raw/*.csv`) |
| `sfe_v1` export horizon | `2021-01-01 .. 2024-10-01` (16 quarters; 800 rows; `assigned_target` 100% null) |
| Sales reconciliation | **PASS** — `\$14,272,686.32` exact across raw, `fact_sales`, and SQL views (`delta = 0.00`) |
| Baseline overlapping primary owners | `0` |
| Acceptance & integration tests | **42/42 PASSED** (`pytest -v`) |

---

## 2. Baseline Diagnosis (2025-01-01 Planning Period)

| Metric | All Teams | PAIN-1 | OTC-1 | OTC GEN |
|---|---:|---:|---:|---:|
| Active reps (FTE) | 80 | 27 | 27 | 26 |
| Zero-capacity reps | 0 | 0 | 0 | 0 |
| Assigned HCPs (R4 count) | 500 (100) | 167 (33) | 167 (33) | 166 (34) |
| Total capacity (hrs/qtr) | 31,496.25 | 10,667.35 | 10,653.65 | 10,175.25 |
| Planned service (hrs/qtr) | 699.94 | 226.66 | 240.98 | 232.30 |
| Estimated travel (hrs/qtr) | 2,118.65 | 606.75 | 903.27 | 608.63 |
| Planned workload (hrs/qtr) | 2,818.64 | 833.37 | 1,144.31 | 840.96 |
| Population workload CV | **0.6809** | 0.6586 | 0.6671 | 0.6414 |
| p90–p10 workload gap (hrs) | **57.03** | — | — | — |
| Mean utilization | 8.97% | — | — | — |

> **Honest Capacity Finding:** Under the illustrative 500-HCP / 80-rep ratio and 465 gross hrs/qtr capacity per rep, average utilization is only **~9.0%**, so 0 reps exceed 100% capacity at baseline (and all 80 fall below the 65% underload threshold). Even so, **relative workload inequality is high** (`CV = 0.6809`, `p90–p10 = 57.0 hrs`), driven heavily by estimated planar travel (`2,118.65 hrs`, ~75% of total workload).

---

## 3. PAIN-1 Attrition Scenario Comparison (`R063`, `R022`, `R027` — 35 HCPs Vacated, 9 Forced R4 Moves)

| Method / Preset | Coverage | Workload CV | p90–p10 Gap (hrs) | Est. Travel (hrs) | R4 Disruption % (Affected/100) | Forced / Avoidable R4 Moves | Feasible (Verified) |
|---|---:|---:|---:|---:|---:|---:|---|
| Baseline (pre-shock) | 100.0% | 0.6809 | 57.03 | 2,118.65 | 0.0% (0/100) | 0 / 0 | Yes |
| Unoptimized Shock | 93.0% | 0.6959 | 57.67 | 2,017.18 | — *(35 unassigned, 54 missed R4 visits)* | — | No |
| Greedy Capacity | 100.0% | **0.5537** | **46.88** | **1,896.19** | 39.0% (39/100) | 9 / 30 | **PASS** |
| OR-Tools `low_disruption` (4s) | 100.0% | 0.3868 | 32.02 | 2,038.48 | 20.0% (20/100) | 9 / 11 | **PASS** |
| OR-Tools `balanced` (4s) | 100.0% | 0.6662 | 49.02 | 1,857.54 | 22.0% (22/100) | 9 / 13 | **PASS** |
| OR-Tools `workload_first` (4s) | 100.0% | 0.7628 | 52.21 | 1,878.69 | 40.0% (40/100) | 9 / 31 | **PASS** |

---

## 4. Vertex Carve-out Reconciliation (`OTC-1` & `OTC GEN` → `Vertex`)

| Team | Pre Reps | Post Reps | Pre Capacity (hrs) | Post Capacity (hrs) | Pre HCPs | Post HCPs |
|---|---:|---:|---:|---:|---:|---:|
| OTC-1 | 27 | 23 | 10,653.65 | 9,045.00 | 167 | 142 |
| OTC GEN | 26 | 22 | 10,175.25 | 8,610.05 | 166 | 141 |
| Vertex | 0 | 8 | 0.00 | 3,173.85 | 0 | 50 |
| **Total** | **53** | **53** | **20,828.90** | **20,828.90** | **333** | **333** |

- **Conservation Check:** `PASS` (`conserved = true`, `duplicate_rep_team_capacity_count = 0`, `donor_teams_retain_coverage = true`).

---

## 5. Honest Limitations & Negative Findings

1. The four-second limit per team produced feasible solutions. Results can vary by run. The workload-first plan had a higher workload CV than greedy in this run.
2. **Planar travel approximation:** Travel uses Euclidean distance × 1.25 detour factor over fictional coordinates (NOT real road routing or observed telematics). Observed travel is unavailable and explicitly flagged as null.
3. **Low synthetic absolute utilization:** Because the bundled demo keeps `500 HCPs / 80 reps` (`~6.25 HCPs/rep`), absolute quarterly utilization averages `~9.0%`. Real field forces typically call on 100–250 target HCPs per rep. We intentionally did **not** distort the data to manufacture overload alarms.
4. **Censored first visits:** Post-reassignment first visits inside future planning quarters are marked `censored` until actual post-change visit logs arrive.

---

## 6. Recommendation

In this simulation, the low-disruption preset affected 19 fewer R4 relationships than greedy and reduced workload CV from 0.5537 to 0.3868. It required 142.29 more estimated travel hours. The balanced preset required 180.94 fewer travel hours than low-disruption, with two additional R4 relationships affected.

Review the [balanced handover checklist](scen_pain1_attr_handovers.csv) against the [example procedure](../docs/R4_handover_SOP.md). A staffing plan must pass independent verification before the checklist is released.
