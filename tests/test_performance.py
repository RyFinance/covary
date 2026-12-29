from datetime import date, timedelta

import numpy as np
import pytest

from triptych import performance as p


def test_annual_compounding_and_risk():
    dates = [str(date(2022, 7, 1) + timedelta(days=i)) for i in range(731)]
    daily = np.tile([0.01, -0.005, 0.0, 0.003], 183)[:731]
    wealth = np.cumprod(1 + daily)
    s = p.measure(dates, wealth - 1)
    assert s["cagr"] == pytest.approx(wealth[-1] ** (365.2425 / 730) - 1)
    assert s["total"] == pytest.approx(wealth[-1] - 1)
    assert s["drawdown"] == pytest.approx(-0.005)
    assert s["calmar"] == pytest.approx(s["cagr"] / 0.005)
    assert s["sharpe"] == pytest.approx(
        np.sqrt(252) * np.mean(daily) / np.std(daily, ddof=1)
    )
    assert s["sortino"] == pytest.approx(
        np.sqrt(252) * np.mean(daily) / np.sqrt(np.mean(np.minimum(daily, 0) ** 2))
    )
    assert s["vol"] == pytest.approx(np.sqrt(252) * np.std(daily, ddof=1))
    assert [v["partial"] for v in s["years"].values()] == [True, False, True]
    assert np.prod([1 + y["total"] for y in s["years"].values()]) == pytest.approx(
        wealth[-1]
    )
    assert s["years"]["2023"]["total"] == pytest.approx(
        np.prod(
            [1 + r for r, t in zip(daily, dates, strict=True) if t.startswith("2023")]
        )
        - 1
    )


def test_no_annualization_of_short_history_or_division_by_zero():
    s = p.measure(["2024-12-31", "2025-01-02"], [0.1, -0.01])
    assert s["years"]["2025"]["total"] == pytest.approx(-0.1)
    assert s["cagr"] is s["sharpe"] is s["sortino"] is s["vol"] is None
    dates = [str(date(2023, 1, 1) + timedelta(days=i)) for i in range(400)]
    s = p.measure(dates, np.zeros(400))
    assert s["cagr"] == s["vol"] == 0
    assert s["sharpe"] is s["sortino"] is s["calmar"] is None
    with pytest.raises(ValueError):
        p.measure(dates, [np.nan] * 400)
