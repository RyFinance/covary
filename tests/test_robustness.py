import numpy as np
from triptych.robustness import schedules
from verification import economics


def test_start_grid_matches_explicit_slices():
    times = [f"2025-{i // 28 + 1:02d}-{i % 28 + 1:02d}" for i in range(100)]
    rng = np.random.default_rng(781)
    x = rng.normal(size=(100, 4)) * 0.01
    z = rng.normal(size=x.shape)
    pick = dict(policy="fade", hold=12)
    s = schedules(times, x, z, pick)
    expected = []
    for i in range(12):
        path = economics.path(times[i:], x[i:], economics.positions(z[i:], "fade"), 12)
        expected.append(economics.metrics(path)["returns"]["5"])
    np.testing.assert_allclose([p["rule"] for p in s["starts"]], expected)
    assert (s["status"] == "screen passed") == bool(
        np.median(expected) > 0 and s["wins"] > 6
    )
    assert schedules(times, x, x, pick)["status"] == "schedule fragile"
    assert schedules(times, x, np.zeros_like(x), pick)["status"] == "unavailable"
