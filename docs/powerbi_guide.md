# Power BI Integration Guide & DAX Measures

> **Note:** Power BI Desktop is not available on macOS, so this repository exports clean CSVs, schema relationships, and DAX measures ready to import. No fabricated `.pbix` file is included.

## 1. Import Steps
1. Open Power BI Desktop → **Get Data → Text/CSV**.
2. Load all CSVs from `exports/powerbi/`.
3. Keep existing `Data/analysis/*.csv` pages intact if refreshing the original workbook.

## 2. Star-Schema Relationships
| From Table (Many) | Column | To Table (One) | Cardinality | Cross Filter |
|---|---|---|---|---|
| `fact_assignments` | `hcp_id` | `dim_hcps` | `*:1` | Single |
| `fact_assignments` | `rep_id` | `dim_reps` | `*:1` | Single |
| `fact_assignments` | `team_id` | `dim_teams` | `*:1` | Single |
| `fact_assignments` | `territory_id` | `dim_territories` | `*:1` | Single |
| `fact_rep_capacity` | `rep_id` | `dim_reps` | `*:1` | Single |
| `fact_sales` | `territory_id` | `dim_territories` | `*:1` | Single |
| `fact_sales` | `product_id` | `dim_products` | `*:1` | Single |

> **Important:** Do **not** join `fact_sales` directly to `dim_hcps` on `territory_id` (prevents many-to-many sales inflation).

## 3. Core DAX Measures

```dax
Total Revenue USD = SUM(fact_sales[revenue_usd])

Available Field Hours = SUM(fact_rep_capacity[available_field_hours])

Planned Workload Hours = SUM(mart_rep_baseline_metrics[planned_workload_hours])

Avg Utilization % =
DIVIDE([Planned Workload Hours], [Available Field Hours], BLANK())

Workload Index =
VAR UnitWL = AVERAGE(mart_rep_baseline_metrics[planned_workload_hours])
VAR PeerMean = CALCULATE(AVERAGE(mart_rep_baseline_metrics[planned_workload_hours]), ALLSELECTED(dim_reps[rep_id]))
RETURN DIVIDE(UnitWL * 100, PeerMean, BLANK())

Overloaded Reps =
CALCULATE(COUNTROWS(mart_rep_baseline_metrics), mart_rep_baseline_metrics[load_status] = "Overloaded")

Underloaded Reps =
CALCULATE(COUNTROWS(mart_rep_baseline_metrics), mart_rep_baseline_metrics[load_status] = "Underloaded")

R4 HCP Count =
CALCULATE(COUNTROWS(dim_hcps), dim_hcps[r_tier] = "R4")

Unassigned HCPs = SUM(mart_territory_baseline_metrics[unassigned_hcps])
```
