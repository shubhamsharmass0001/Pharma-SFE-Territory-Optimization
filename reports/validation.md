# Validation after the planning and revenue fixes

Python 3.12.16 · seed 42 · [public sample and sources](../Data/examples/) · [pipeline results](run_summary.json)

| Check | Observed result |
|---|---|
| Automated project tests | 42 passed, including 23 new regression cases. One test-client dependency deprecation warning. |
| Public revenue and modified input tests | 40 passed. The browser also showed 64 accepted and zero rejected. |
| Legacy generator and six SQL modules | 13 checks passed. Calendar 2024 regional revenue was ₹275,375 million. The former query included 2023, returning ₹513,894 million. |
| Baseline exports | 14 checks passed, covering all ten Power BI CSVs, 800 territory periods and 320 observed market-quarter totals. |
| API, staffing, handovers and greedy allocation | 34 checks passed, including the 19 API checks. |
| Workflow and vacancy dates | 18 checks passed, covering both solvers before, during and after absence. |
| Standard planning pipeline | All eight plans passed independent verification with no unassigned providers. |
| Additional solver comparison | Both methods covered all 500 providers in each of seven scenarios. All seven CP-SAT histories had unique assignment IDs and zero overlaps. |

These groups overlap. Each row describes a separate validation pass.

## Reproduced issues

- In Vertex redeployment the locked provider H0006 retained R014. A separate test forced that rep to resign and confirmed that handovers remained blocked even with fallback enabled. The API, dashboard and pipeline also rejected a simulated false success.
- R003 had nine providers before the temporary vacancy. During January 2025 all nine had other owners. All nine returned to R003 on 1 February. Both methods retained all six requested boundary changes.
- Empty resignations, missing representatives, unknown hiring teams, reversed dates, duplicate IDs and inverted workload bands were rejected. A malformed checklist date returned HTTP 400.
- Equal-total swaps between quarters now fail reconciliation. The importer handles grouped numbers and rejects conflicting sales columns, orphan market IDs, mixed currencies and incorrect period dates. Export validation rejects missing or negative sales and retains declared provenance.

## Scope

The public sample covers four Global Generics regions, with annual checks against [FY25 results](https://www.drreddys.com/cms/cms/sites/default/files/2025-05/Earnings%20Release_Q4FY25_090525_Final.pdf#page=2). Only the two USD-based SQL checks used the fixed convenience rate of ₹85.43 per USD. Imports and exports used full rupees.

Staffing tests used the synthetic planning baseline. A larger benchmark imported 7,400 synthetic reps and aggregated work for 46,267 assigned providers. It did not optimize at that scale. The tests cover Power BI input files, not Desktop rendering. No private company systems or external AI services were used. Time-limited solver results may vary.
