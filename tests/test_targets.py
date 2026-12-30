"""Synthetic target budgets, holdouts, fairness screens and failure paths."""

import copy
import json

import numpy as np
import pytest

from src.app.planning import load_dataset
from src.sfe import targets


@pytest.fixture(scope="module")
def ds():
    return load_dataset(42)


def test_grain_and_reconciliation(ds):
    facts = targets.sales_panel(ds)
    assert not facts.duplicated(["territory_id", "brand", "team", "period"]).any()
    assert facts.cents.sum() == round(ds.fact_sales.revenue_usd.sum() * 100)
    assert facts.period.nunique() == 8
    assert facts.team.nunique() == 3 and facts.brand.nunique() == 6
    report = targets.backtest(ds)
    assert sum(q["actual"] for q in report["models"]["Current"]) == pytest.approx(
        7064693.71
    )
    assert len(report["comparison"]) == 5
    assert (
        next(m for m in report["comparison"] if m["method"] == "Current")["shift"] == 0
    )
    assert [m["score"] for m in report["comparison"]] == sorted(
        m["score"] for m in report["comparison"]
    )


def test_all_teams_brands_and_bounds(ds):
    for team in ["All teams", *sorted(ds.dim_reps.team_id.unique())]:
        for brand in ["All brands", *ds.dim_products.name]:
            output = targets.backtest(ds, {"team": team, "brand": brand})
            json.dumps(output, allow_nan=False)
            for periods in output["models"].values():
                assert len(periods) == 4
                for q in periods:
                    rows = q["rows"]
                    for key in ("goal", "current"):
                        assert sum(round(r[key] * 100) for r in rows) == round(
                            q["budget"] * 100
                        )
                    for r in rows:
                        assert (
                            r["base"] * 0.85 - 0.01
                            <= r["goal"]
                            <= r["base"] * 1.3 + 0.01
                        )
                        if r["goal"]:
                            assert r["ptp"] == pytest.approx(
                                100 * r["sales"] / r["goal"]
                            )
                    assert sum(g["n"] for g in q["groups"]) == sum(
                        r["goal"] > 0 for r in rows
                    )
                assert all(r["change"] == "No comparison" for r in periods[0]["rows"])


def test_holdout_sales_never_change_their_targets(ds):
    other = copy.copy(ds)
    other.fact_sales = ds.fact_sales.copy()
    mask = (other.fact_sales.year == 2024) & (other.fact_sales.month_num >= 10)
    other.fact_sales.loc[mask, "revenue_usd"] *= 10
    before, after = targets.backtest(ds), targets.backtest(other)
    for method in targets.METHODS:
        left, right = before["models"][method], after["models"][method]
        assert left[:-1] == right[:-1]
        assert left[-1]["actual"] != right[-1]["actual"]
        assert [r["goal"] for r in left[-1]["rows"]] == [
            r["goal"] for r in right[-1]["rows"]
        ]


def test_known_allocations_and_trend():
    base, _, scores = targets.drivers(
        np.array([[60] * 4, [40] * 4]),
        np.array([80, 80]),
        np.array([0.2, 0.3]),
        np.array([10, 15]),
        0.2,
        0.5,
    )
    assert base.tolist() == [60, 40]
    assert scores[1] == pytest.approx([0.55, 0.45])
    assert targets.allocate(scores[1], 11000, [0, 0], [11000, 11000]).tolist() == [
        6050,
        4950,
    ]
    assert targets.allocate([1, 0, 0], 100, [10] * 3, [40, 25, 70]).tolist() == [
        40,
        25,
        35,
    ]
    assert targets.allocate([0] * 3, 10, [0] * 3, [10] * 3).tolist() == [4, 3, 3]
    assert targets.allocate([1, 2], 30, [10, 20], [10, 20]).tolist() == [10, 20]
    with pytest.raises(ValueError):
        targets.allocate([0, 1], 20, [15] * 2, [30] * 2)
    _, _, scores = targets.drivers(
        np.array([[1, 2, 3, 4], [4, 4, 4, 4]]),
        np.ones(2),
        np.zeros(2),
        np.ones(2),
        0.2,
        0.5,
    )
    assert scores[-1] == pytest.approx([5 / 9, 4 / 9])


def test_random_cent_budgets_and_ties():
    rng = np.random.default_rng(42)
    for _ in range(150):
        low = rng.integers(0, 100, 12)
        high = low + rng.integers(0, 100, 12)
        amount = int(rng.integers(low.sum(), high.sum() + 1))
        out = targets.allocate(rng.integers(0, 5, 12), amount, low, high)
        assert out.sum() == amount and (out >= low).all() and (out <= high).all()


@pytest.mark.parametrize(
    "opts",
    [
        {"floor": 6},
        {"cap": 4},
        {"growth": "nan"},
        {"weight": "inf"},
        {"weight": 101},
        {"growth": 3.5},
        {"team": "invalid"},
        {"brand": "unknown"},
        {"floor": -51},
    ],
)
def test_invalid_simulations_rejected(ds, opts):
    with pytest.raises(ValueError):
        targets.backtest(ds, opts)


def test_no_history_and_missing_quarter(ds):
    altered = copy.copy(ds)
    f = altered.fact_sales = ds.fact_sales.copy()
    f.loc[(f.territory_id == "T001") & (f.year == 2023), "revenue_usd"] = 0
    out = targets.backtest(altered, {"weight": 0, "floor": 5, "cap": 5})
    for periods in out["models"].values():
        first = periods[0]["rows"][0]
        assert (
            first["territory"] == "T001" and first["ptp"] is None and first["goal"] == 0
        )
        assert periods[1]["rows"][0]["change"] == "No comparison"
    json.dumps(out, allow_nan=False)
    f.loc[f.year == 2023, "revenue_usd"] = 0
    with pytest.raises(ValueError, match="prior sales"):
        targets.backtest(altered)
    altered.fact_sales = f[f.year == 2024]
    with pytest.raises(ValueError, match="eight"):
        targets.backtest(altered)


def test_bias_and_transitions():
    ptp = np.array([80.0, 80.0, 120.0, 120.0, np.nan])
    tests, groups = targets.tests_for(
        ptp, {"x": ptp, "constant": np.ones(5)}, np.array(list("AABBC"))
    )
    assert tests[0]["r2"] == pytest.approx(1) and tests[0]["n"] == 4
    assert tests[1]["r2"] is None and tests[2]["r2"] == pytest.approx(1)
    assert len(groups) == 2
    tests, _ = targets.tests_for(
        np.array([90.0, 100.0]), {"x": np.arange(2)}, np.array(["A", "B"])
    )
    assert all(t["r2"] is None for t in tests)
    assert targets.transition(110, 90) == "Boom → bust"
    assert targets.transition(90, 110) == "Bust → boom"
    assert targets.transition(109.99, 90) == "No reversal"
    assert targets.transition(None, 110) == "No comparison"


def test_region_recommendations_require_enough_data(ds):
    full = targets.backtest(ds)
    assert sum(g["n"] for g in full["regional"]) == 40
    for g in full["regional"]:
        assert g["score"] is not None
        assert g["method"] in targets.METHODS
    subset = targets.backtest(ds, {"team": "PAIN-1"})
    sparse = [g for g in subset["regional"] if g["n"] < 5]
    assert sparse and all(g["score"] is None for g in sparse)


def test_invalid_source_data_and_no_outcomes(ds):
    altered = copy.copy(ds)
    altered.dim_territories = ds.dim_territories.copy()
    altered.dim_territories.loc[
        altered.dim_territories.territory_id == "T001", "competitor_intensity"
    ] = np.nan
    with pytest.raises(ValueError, match="Invalid potential"):
        targets.backtest(altered)
    altered = copy.copy(ds)
    altered.fact_sales = ds.fact_sales.copy()
    altered.fact_sales.loc[altered.fact_sales.year == 2024, "revenue_usd"] = 0
    report = targets.backtest(altered)
    assert all(r["wape"] is None and r["score"] is None for r in report["comparison"])
    altered.fact_sales.loc[altered.fact_sales.index[0], "revenue_usd"] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        targets.backtest(altered)
