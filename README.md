# Pharma Sales Force Effectiveness & Territory Optimization

**End-to-End Pharma Analytics Project using Python, SQL & Power BI**

An analytics project focused on **pharmaceutical sales force effectiveness, territory performance, physician coverage, product performance, and revenue opportunity identification**.

The project uses a synthetic pharmaceutical dataset to analyze whether sales-force deployment is aligned with market potential and to identify territories and healthcare professionals (HCPs) where additional coverage could improve business performance.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB-yellow?logo=duckdb)
![Pandas](https://img.shields.io/badge/Pandas-2.0-150458?logo=pandas)
![Power BI](https://img.shields.io/badge/Power%20BI-Dashboard-yellow?logo=powerbi)

---

## Project Overview

Pharmaceutical companies need to ensure that their sales representatives are deployed toward territories and healthcare professionals with the greatest business potential.

This project analyzes:

* Territory-level revenue performance
* Market potential vs. realized revenue
* Sales representative productivity
* HCP coverage and visit frequency
* Product portfolio performance
* Promotional channel effectiveness

The workflow follows an end-to-end analytics pipeline:

**Raw Data → Python → SQL Analysis → Power BI → Business Insights**

---

## Business Objectives

The main objectives of the project are to:

1. Identify territories where market potential is significantly higher than realized revenue.
2. Evaluate sales representative productivity across territories.
3. Identify high-value HCPs with potential coverage gaps.
4. Analyze product performance and portfolio positioning.
5. Compare promotional channels based on conversion and cost efficiency.
6. Develop data-driven recommendations for improving sales-force allocation.

---

## Dataset

The project uses a **synthetic pharmaceutical dataset** designed to represent a mid-size pharmaceutical company's sales operations.

| Table       | Records | Description                                         |
| ----------- | ------: | --------------------------------------------------- |
| Territories |      50 | Territory, region, market potential and competition |
| Reps        |      80 | Sales representatives and productivity information  |
| Physicians  |     500 | HCP profiles, specialties and prescribing volume    |
| Products    |       6 | Products, therapeutic areas and market information  |
| Sales       |   5,701 | Monthly sales transactions                          |
| Call Logs   |  17,019 | Rep-HCP interactions and outcomes                   |

**Analysis period:** January 2023 – December 2024
**FY2024 Revenue:** ~$14.3M
**Geographic coverage:** 23 US states

---

## Key Business Questions

### Territory Performance

* Which territories generate the highest revenue?
* Which territories have high market potential but low revenue realization?
* Where are the largest revenue opportunity gaps?
* Is sales performance aligned with market potential?

### Sales Force Effectiveness

* Which representatives have the highest productivity?
* How frequently are representatives interacting with HCPs?
* What is the relationship between sales activity and conversion?
* Are sales resources concentrated in the right territories?

### HCP Coverage

* Which high-value physicians receive insufficient sales coverage?
* How does visit frequency vary across HCP tiers?
* Which HCPs represent the largest potential revenue opportunity?

### Product Performance

* Which products contribute the most revenue?
* Which products have high growth potential?
* How can products be categorized using a BCG-style portfolio framework?

### Promotional Effectiveness

* Which promotional channels generate the best conversion rates?
* What is the cost per conversion?
* Which channels provide the strongest return on promotional spending?

---

## Analytical Methodology

### 1. Data Generation & Preparation

Python was used to generate and prepare the synthetic dataset.

Key activities include:

* Creating relational datasets representing pharma sales operations
* Generating territory, rep, HCP, product, sales and call-log data
* Introducing realistic differences in territory potential and sales performance
* Creating relationships between representatives, territories and HCPs
* Preparing data for SQL-based analysis

The dataset follows a **star-schema-style structure** suitable for analytical workloads.

---

### 2. SQL Analysis

**DuckDB SQL** was used to perform the main analytical calculations.

Six analytical modules were developed:

| Module | Analysis                  | Output                               |
| ------ | ------------------------- | ------------------------------------ |
| M1     | Sales Performance         | Territory performance and rankings   |
| M2     | Whitespace Analysis       | Market potential vs. revenue         |
| M3     | Sales Force Effectiveness | Rep productivity and activity        |
| M4     | HCP Coverage              | Coverage gaps and opportunity        |
| M5     | Product Portfolio         | Product performance and BCG analysis |
| M6     | Promotional Response      | Channel conversion and ROI           |

SQL techniques used include:

* Aggregations
* `GROUP BY`
* `CASE WHEN`
* CTEs
* Window functions
* Ranking
* Joins
* Revenue and KPI calculations

---

## Whitespace Analysis

One of the main analyses compares **market potential with actual revenue**.

### Key Metrics

**Potential Revenue**

```text
Potential Revenue = Market Potential Index × $8,500
```

**Realization Rate**

```text
Realization Rate = Actual Revenue / Potential Revenue × 100
```

**Opportunity Gap**

```text
Opportunity Gap = Potential Revenue − Actual Revenue
```

Territories are then classified into four groups:

| Quadrant   | Market Potential | Revenue | Interpretation                  |
| ---------- | ---------------- | ------- | ------------------------------- |
| Whitespace | High             | Low     | High opportunity                |
| Star       | High             | High    | Strong performance              |
| Saturated  | Low              | High    | Potentially diminishing returns |
| Abandon    | Low              | Low     | Lower priority                  |

This helps identify where additional sales-force attention could potentially generate greater returns.

---

## HCP Coverage Analysis

HCPs are segmented into **Tier A, B and C** based on prescribing volume.

The analysis evaluates:

* Monthly prescription volume
* Number of representative interactions
* Average visit frequency
* Conversion activity
* Potential revenue contribution

A key objective is to identify **high-value HCPs receiving relatively low sales coverage**.

This provides a data-driven approach to prioritizing field-force activity.

---

## Product Portfolio Analysis

Products are evaluated using a **BCG-style portfolio framework** based on market growth and market share.

The portfolio is divided into:

* ⭐ **Stars** — high growth, high market share
* 💰 **Cash Cows** — low growth, high market share
* ❓ **Question Marks** — high growth, lower market share
* 🐕 **Dogs** — low growth, low market share

This analysis helps identify products that may require additional sales and promotional attention.

---

## Power BI Dashboard

The analysis outputs are connected to **Power BI** to create an interactive management dashboard.

### Page 1 — Executive Overview

Includes:

* FY2024 revenue
* YoY growth
* Total whitespace opportunity
* Active territories
* Revenue by region
* Top-performing territories

![Executive Overview](screenshots/dashboard1_executive_summary.png)

---

### Page 2 — Whitespace & Territory Analysis

Includes:

* Number of whitespace territories
* Total opportunity gap
* Star territories
* Average realization rate
* Market potential vs. revenue scatter plot
* State-level opportunity analysis

![Whitespace Analysis](screenshots/dashboard2_whitespace_analysis.png)

---

## Key Findings

The analysis identified several important patterns:

### 1. Territory Performance Gap

Some territories have substantially higher market potential but significantly lower realized revenue.

This indicates potential opportunities for improving sales-force allocation rather than treating all territories equally.

### 2. HCP Coverage Gaps

A number of high-volume prescribers receive relatively low representative coverage.

Prioritizing these HCPs could potentially improve revenue protection and sales-force effectiveness.

### 3. Promotional Channel Efficiency

Different promotional channels have significantly different conversion costs.

Comparing cost per conversion provides a basis for reallocating promotional resources toward more efficient channels.

### 4. Product Growth Opportunities

Some products show stronger market growth but relatively lower market share.

These products can be evaluated for additional sales-force and promotional investment.

### 5. Uneven Rep Productivity

Representative productivity varies across territories, highlighting the importance of considering both **market potential and sales-force effectiveness** when allocating resources.

---

## Business Recommendations

Based on the analysis:

1. **Prioritize high-potential, underperforming territories** for additional sales-force attention.
2. **Increase coverage of high-value HCPs** where visit frequency is below the desired level.
3. **Evaluate promotional channels using cost-per-conversion and ROI** before reallocating spending.
4. **Focus product detailing on high-growth opportunities** while maintaining strong-performing products.
5. **Use territory-level KPIs to continuously monitor sales-force effectiveness.**

---

## Project Architecture

```text
Pharma-SFE-Territory-Optimization/
│
├── data/
│   ├── raw/
│   │   ├── territories.csv
│   │   ├── products.csv
│   │   ├── reps.csv
│   │   ├── physicians.csv
│   │   ├── sales.csv
│   │   └── call_logs.csv
│   │
│   └── analysis/
│       ├── m1_sales_performance.csv
│       ├── m2_whitespace_analysis.csv
│       ├── m3_sfe_metrics.csv
│       ├── m4_hcp_coverage_gap.csv
│       ├── m5_product_portfolio.csv
│       ├── m6_promotional_response.csv
│       ├── state_map_data.csv
│       └── kpi_summary.csv
│
├── src/
│   ├── generate_pharma_data.py
│   └── pharma_sql_analysis.py
│
├── screenshots/
│   ├── dashboard1_executive_summary.png
│   └── dashboard2_whitespace_analysis.png
│
├── requirements.txt
└── README.md
```

---

## Tech Stack

| Area              | Tools         |
| ----------------- | ------------- |
| Programming       | Python        |
| Data Manipulation | Pandas, NumPy |
| Data Generation   | Faker         |
| SQL Analytics     | DuckDB        |
| Visualization     | Power BI      |
| BI Calculations   | DAX           |
| Version Control   | Git, GitHub   |

---

## Skills Demonstrated

### Technical Skills

* Python data analysis
* Pandas & NumPy
* SQL
* CTEs and window functions
* Data cleaning and transformation
* Data modeling
* KPI development
* Power BI dashboard development
* DAX
* Business intelligence

### Business & Analytical Skills

* Sales force effectiveness analysis
* Territory optimization
* Whitespace analysis
* HCP segmentation
* Product portfolio analysis
* Promotional ROI analysis
* Opportunity sizing
* Data-driven business recommendations

---

## How to Run

```bash
# Clone the repository
git clone https://github.com/Hitanshubansal45/Pharma-SFE-Territory-Optimization.git

cd Pharma-SFE-Territory-Optimization

# Install dependencies
pip install -r requirements.txt

# Generate the synthetic dataset
python src/generate_pharma_data.py

# Run the SQL analysis
python src/pharma_sql_analysis.py
```

The generated analytical outputs are stored in:

```text
data/analysis/
```

These outputs can then be loaded into Power BI for dashboard development.

---

## Future Enhancements

Possible improvements include:

* Automated Power BI data refresh
* Additional territory optimization algorithms
* Predictive sales forecasting
* Rep-to-territory optimization
* HCP response prediction
* Time-series forecasting
* Automated KPI reporting

---

## Disclaimer

This project uses **synthetic data** created for educational and portfolio purposes. It does not represent actual pharmaceutical company data, physician information, or commercial performance.
