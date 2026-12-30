"""Rolling quarterly target back-test on the synthetic planning portfolio."""

import math

import numpy as np
import pandas as pd
from scipy.stats import linregress

METHODS = (
    "Current",
    "Fair Share",
    "Fair Share + market share",
    "Fair Share + KPIs",
    "Linear trend",
)
QUARTERS = [f"Q{n} {year}" for year in (2023, 2024) for n in range(1, 5)]
FACTORS = (
    "Previous sales",
    "Prior growth",
    "Market potential",
    "Competition",
    "Estimated share",
)
DEFAULTS = {
    "team": "All teams",
    "brand": "All brands",
    "growth": 5,
    "floor": -15,
    "cap": 30,
    "weight": 60,
}


def sales_panel(ds):
    """One row per observed territory, brand, baseline team and calendar quarter."""
    f = ds.fact_sales.copy()
    f["team"] = f.rep_id.map(ds.dim_reps.set_index("rep_id").team_id)
    f["brand"] = f.product_id.map(ds.dim_products.set_index("product_id").name)
    if f[["team", "brand", "territory_id"]].isna().any().any():
        raise ValueError("Unmapped team, brand or territory.")
    if not np.isfinite(f.revenue_usd).all() or (f.revenue_usd < 0).any():
        raise ValueError("Sales must be finite and nonnegative.")
    if not f.territory_id.isin(ds.dim_territories.territory_id).all():
        raise ValueError("Unknown sales territory.")
    periods = pd.to_datetime(f.quarter_start).dt.to_period("Q")
    if set(periods) != set(pd.period_range("2023Q1", "2024Q4", freq="Q")):
        raise ValueError("Expected eight complete portfolio quarters in 2023–24.")
    f["period"] = (periods.dt.year - 2023) * 4 + periods.dt.quarter - 1
    f["cents"] = (f.revenue_usd * 100).round().astype("int64")
    return f.groupby(
        ["territory_id", "brand", "team", "period"], as_index=False
    ).cents.sum()


def mix(values):
    values = np.asarray(values, dtype=float)
    if not len(values) or not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Expected finite, nonnegative weights.")
    if not values.sum():
        return np.full(len(values), 1 / len(values))
    return values / values.sum()


def allocate(weights, budget, low, high):
    """Bounded proportional allocation, with stable largest-remainder rounding in cents."""
    w = mix(weights)
    lo, hi = np.asarray(low), np.asarray(high)
    if (
        lo.shape != w.shape
        or hi.shape != w.shape
        or (lo < 0).any()
        or (lo > hi).any()
        or not lo.sum() <= budget <= hi.sum()
        or not np.isfinite(budget)
        or budget != int(budget)
        or not np.isfinite(hi).all()
        or (lo % 1).any()
        or (hi % 1).any()
    ):
        raise ValueError("Budget is infeasible under the selected floor and cap.")
    # Find a common multiplier for all unbounded territories. Zero-weight
    # territories absorb residual dollars only after positive weights hit caps.
    if budget >= np.where(w > 0, hi, lo).sum():
        lo = np.where(w > 0, hi, lo)
        w = np.ones_like(w)
    left, right = 0.0, float(max(hi[w > 0] / w[w > 0]))
    for _ in range(64):
        mid = (left + right) / 2
        if np.clip(w * mid, lo, hi).sum() < budget:
            left = mid
        else:
            right = mid
    raw = np.clip(w * left, lo, hi)
    result = np.floor(raw).astype("int64")
    remaining = int(budget - result.sum())
    order = np.argsort(result - raw, kind="stable")
    result[order[result[order] < hi[order]][:remaining]] += 1
    if result.sum() != budget or (result > hi).any() or (result < lo).any():
        raise ValueError("Unable to reconcile the budget to cents.")
    return result


def tests_for(ptp, factors, regions):
    """Univariate screens on valid territories, with region treated categorically."""
    tests = []
    for name, x in factors.items():
        ok = np.isfinite(ptp) & np.isfinite(x)
        a, b = x[ok], ptp[ok]
        test = {
            "factor": name,
            "n": len(a),
            "r": None,
            "r2": None,
            "slope": None,
            "p": None,
        }
        if len(a) >= 3 and np.ptp(a) > 1e-12 and np.ptp(b) > 1e-12:
            fit = linregress(a, b)
            test.update(
                r=float(fit.rvalue),
                r2=float(fit.rvalue**2),
                slope=float(fit.slope),
                p=float(fit.pvalue),
            )
        tests.append(test)
    valid = np.isfinite(ptp)
    groups = []
    for region in sorted(set(regions)):
        vals = ptp[(regions == region) & valid]
        if len(vals):
            groups.append(
                {"region": str(region), "n": len(vals), "mean": float(vals.mean())}
            )
    y = ptp[valid]
    eta = None
    if 1 < len(groups) < len(y) and np.ptp(y) > 1e-12:
        between = sum(g["n"] * (g["mean"] - y.mean()) ** 2 for g in groups)
        eta = float(between / ((y - y.mean()) ** 2).sum())
    tests.append(
        {
            "factor": "Region",
            "n": len(y),
            "r": None,
            "r2": eta,
            "slope": None,
            "p": None,
        }
    )
    return tests, groups


def transition(previous, current):
    if previous is None or current is None:
        return "No comparison"
    if previous >= 110 and current <= 90:
        return "Boom → bust"
    if previous <= 90 and current >= 110:
        return "Bust → boom"
    return "No reversal"


def drivers(hist, potential, competition, reach, brand_share, weight):
    """Only data known before the quarter. Market size and share are demo proxies."""
    base = hist.mean(axis=1)
    past, opportunity = mix(base), mix(potential)
    growth = (
        np.divide(
            hist[:, 2:].sum(axis=1),
            hist[:, :2].sum(axis=1),
            out=np.full(len(base), np.nan),
            where=hist[:, :2].sum(axis=1) > 0,
        )
        - 1
    )
    share = np.minimum(1, brand_share * past / np.maximum(opportunity, 1e-12))
    fair = weight * past + (1 - weight) * opportunity
    gap = mix(opportunity * (1 - share))
    kpi = mix(opportunity * (1 - competition) * reach)
    # OLS forecast at x=4 for four equally spaced observations x=0..3.
    trend = np.maximum(0, base + hist @ np.array([-0.75, -0.25, 0.25, 0.75]))
    factors = dict(
        zip(
            FACTORS,
            [base / 100, growth * 100, potential, competition * 100, share * 100],
        )
    )
    return base, factors, [past, fair, (fair + gap) / 2, (fair + kpi) / 2, mix(trend)]


def regional_peak(rows):
    """Within a region, only numeric factors vary. Suppress tiny samples."""
    strongest = None
    for key in ("base", "growth", "potential", "competition", "share"):
        pairs = [
            (r[key], r["ptp"])
            for r in rows
            if r[key] is not None and r["ptp"] is not None
        ]
        if len(pairs) < 5:
            continue
        x, y = np.asarray(pairs).T
        if np.ptp(x) > 1e-12 and np.ptp(y) > 1e-12:
            strongest = max(strongest or 0, float(np.corrcoef(x, y)[0, 1] ** 2))
    return strongest


def comparison(models, region=None):
    board = []
    for name, periods in models.items():
        selected = [
            [r for r in p["rows"] if region is None or r["region"] == region]
            for p in periods
        ]
        rows = [r for quarter in selected for r in quarter]
        total = sum(r["sales"] for r in rows)
        plan = sum(r["current"] for r in rows)
        peaks = (
            [regional_peak(quarter) for quarter in selected]
            if region
            else [
                max(
                    (t["r2"] for t in period["tests"] if t["r2"] is not None),
                    default=None,
                )
                for period in periods
            ]
        )
        bias = sum(peaks) / len(peaks) if all(x is not None for x in peaks) else None
        wape = sum(abs(r["sales"] - r["goal"]) for r in rows) / total if total else None
        shift = (
            sum(abs(r["goal"] - r["current"]) for r in rows) / plan if plan else None
        )
        score = None
        if None not in (wape, bias, shift):
            score = 0.45 * wape + 0.4 * bias + 0.15 * shift
        board.append(
            {"method": name, "wape": wape, "bias": bias, "shift": shift, "score": score}
        )
    return sorted(
        board, key=lambda x: x["score"] if x["score"] is not None else math.inf
    )


def backtest(ds, options=None):
    if options is not None and (
        not isinstance(options, dict) or options.keys() - DEFAULTS.keys()
    ):
        raise ValueError("Unknown target settings.")
    args = {**DEFAULTS, **(options or {})}
    for key, minimum, maximum in (
        ("growth", -50, 100),
        ("floor", -50, 100),
        ("cap", -50, 100),
        ("weight", 0, 100),
    ):
        if isinstance(args[key], bool) or not isinstance(args[key], (str, int, float)):
            raise TypeError(f"Invalid {key} value.")
        value = float(args[key])
        if not value.is_integer() or not minimum <= value <= maximum:
            raise ValueError(
                f"Enter a whole number from {minimum} to {maximum} for {key}."
            )
        args[key] = int(value)
    if not args["floor"] <= args["growth"] <= args["cap"]:
        raise ValueError("Budget growth must fall between the floor and cap.")
    panel = sales_panel(ds)
    products = ds.dim_products.set_index("name").market_share_pct
    brands = ["All brands", *sorted(products.index)]
    teams = ["All teams", *sorted(panel.team.unique())]
    if args["brand"] not in brands or args["team"] not in teams:
        raise ValueError("Unknown brand or team.")
    if args["brand"] != brands[0]:
        panel = panel[panel.brand == args["brand"]]
        products = products.loc[[args["brand"]]]
    if args["team"] != teams[0]:
        panel = panel[panel.team == args["team"]]
    if panel.empty:
        raise ValueError("No sales for the selected team and brand.")
    # Missing transactions within the completed demo extract represent zero sales.
    matrix = panel.groupby(["territory_id", "period"]).cents.sum().unstack(fill_value=0)
    # Fix eligibility from the baseline roster, never from a holdout quarter.
    roster = ds.dim_reps
    if args["team"] != teams[0]:
        roster = roster[roster.team_id == args["team"]]
    eligible = sorted(roster.territory_id.unique())
    if not matrix.index.isin(eligible).all():
        raise ValueError("Sales outside the selected team's baseline roster.")
    matrix = matrix.reindex(index=eligible, columns=range(8), fill_value=0)
    dim = ds.dim_territories.set_index("territory_id").loc[matrix.index]
    pot = dim.market_potential_index.to_numpy(float)
    comp = dim.competitor_intensity.to_numpy(float)
    reach = dim.num_target_hcps.to_numpy(float)
    if (
        not np.isfinite([pot, comp, reach]).all()
        or (pot < 0).any()
        or (reach < 0).any()
        or (comp < 0).any()
        or (comp > 1).any()
        or not products.between(0, 1).all()
    ):
        raise ValueError(
            "Invalid potential, competition, physician count or market share."
        )
    models = {method: [] for method in METHODS}
    for q in range(4, 8):
        hist = matrix.iloc[:, q - 4 : q].to_numpy()
        sales = matrix.iloc[:, q].to_numpy()
        base, factors, weights = drivers(
            hist, pot, comp, reach, products.mean(), args["weight"] / 100
        )
        if not base.sum():
            raise ValueError("No prior sales to establish a quarterly budget.")
        budget = round(base.sum() * (100 + args["growth"]) / 100)
        low = np.floor(base * (100 + args["floor"]) / 100).astype(int)
        high = np.ceil(base * (100 + args["cap"]) / 100).astype(int)
        current = allocate(weights[0], budget, low, high)
        for method, scores in zip(METHODS, weights):
            goals = allocate(scores, budget, low, high)
            ptp = np.divide(
                100.0 * sales, goals, out=np.full(len(base), np.nan), where=goals > 0
            )
            tests, groups = tests_for(ptp, factors, dim.region.to_numpy())
            periods = models[method]
            rows = []
            for i, territory in enumerate(matrix.index):
                prior = periods[-1]["rows"][i]["ptp"] if periods else None
                value = float(ptp[i]) if goals[i] else None
                rows.append(
                    {
                        "territory": territory,
                        "region": str(dim.region.iloc[i]),
                        "sales": float(sales[i] / 100),
                        "goal": float(goals[i] / 100),
                        "current": float(current[i] / 100),
                        "ptp": value,
                        "prior": prior,
                        "change": transition(prior, value),
                        "base": float(base[i] / 100),
                        "potential": float(pot[i]),
                        "share": float(factors["Estimated share"][i]),
                        "growth": float(factors["Prior growth"][i])
                        if np.isfinite(factors["Prior growth"][i])
                        else None,
                        "competition": float(comp[i] * 100),
                        "doctors": int(reach[i]),
                        "bound": "No history"
                        if not base[i]
                        else "Floor"
                        if goals[i] == low[i]
                        else "Cap"
                        if goals[i] == high[i]
                        else "Within",
                    }
                )
            periods.append(
                {
                    "period": QUARTERS[q],
                    "rows": rows,
                    "tests": tests,
                    "groups": groups,
                    "budget": budget / 100,
                    "actual": float(sales.sum() / 100),
                }
            )
    return {
        "options": args,
        "brands": brands,
        "teams": teams,
        "models": models,
        "comparison": comparison(models),
        "regional": [
            {
                "region": region,
                "n": int((dim.region == region).sum()),
                **comparison(models, region)[0],
            }
            for region in sorted(dim.region.unique())
        ],
        "total": len(ds.dim_territories),
    }
