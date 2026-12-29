"""Integrated product tests. All generated panels in this file are simulations."""

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

import discovery_engine
import verification
from triptych.cli import main
from triptych.panel import Input, digest, parse
from triptych.run import replay, run, validate

ROOT = Path(__file__).resolve().parents[1]


def simulated(raw, units="returns"):
    return Input(
        raw,
        units,
        "simulation",
        dict(title="Simulation", source="Test simulation", sha256=digest(raw)),
    )


def simulated_panel(n=4000, reverse=False):
    rng = np.random.default_rng(433)
    x = rng.normal(0, 0.01, (n, 5))
    sign = np.sign(x[:, 0] * x[:, 1]) * np.where(rng.random(n) < 0.2, -1, 1)
    if reverse:
        sign[n // 2 :] *= -1
    x[:, 2] = sign * abs(x[:, 2])
    body = "".join(
        f"{date(2000, 1, 1) + timedelta(days=i)}," + ",".join(map(str, row)) + "\n"
        for i, row in enumerate(x)
    )
    return simulated(("date,A,B,C,D,E\n" + body).encode())


@pytest.mark.parametrize(
    "row",
    [
        "2024-01-01,1,2,3",
        "2024-02-30,1,2,3",
        "2024-01-02,1,2",
        "2024-01-02,1,2,inf",
        "2024-01-02,1,2,0.1%",
        "2024-01-02,1,-1.1,0",
    ],
)
def test_bad_imports(row):
    with pytest.raises(ValueError, match="Line 3"):
        parse(simulated(f"date,A,B,C\n2024-01-01,1,2,3\n{row}\n".encode()))


def test_no_interpolation_and_unique_names():
    raw = b"date,A,B,C\n2020-02-01,10,20,10\n2020-02-02,,20,12\n2020-02-03,12,10,9\n2020-02-09,6,10,9\n"
    p = parse(simulated(raw, "prices"))
    assert p.times == ["2020-02-02", "2020-02-03", "2020-02-09"]
    np.testing.assert_allclose(
        p.values, [[np.nan, 0, 0.2], [np.nan, -0.5, -0.25], [-0.5, 0, 0]]
    )
    with pytest.raises(ValueError, match="unique"):
        parse(simulated(raw.replace(b"A,B", b"A,A")))
    with pytest.raises(ValueError, match="positive"):
        parse(simulated(raw.replace(b"10,20", b"0,20"), "prices"))


def test_demo_release_and_replay(tmp_path, monkeypatch):
    data = Input.demo()
    calls = []
    originals = discovery_engine.discover, verification.freeze, verification.evaluate

    def discover(times, names, x):
        calls.append((len(x), times[-1]))
        assert x.base is None
        return originals[0](times, names, x)

    def freeze(s, t, n, x, **kw):
        calls.append((len(x), t[-1]))
        return originals[1](s, t, n, x, **kw)

    def evaluate(plan, t, n, x):
        calls.append((len(x), t[0]))
        assert x.base is None
        return originals[2](plan, t, n, x)

    monkeypatch.setattr(discovery_engine, "discover", discover)
    monkeypatch.setattr(verification, "freeze", freeze)
    monkeypatch.setattr(verification, "evaluate", evaluate)
    dest, ev = run(data, tmp_path / "demo")
    assert calls == [(3258, "2012-12-14"), (3258, "2012-12-14"), (3259, "2012-12-17")]
    assert ev["attempted"] == 10400 and ev["mode"] == "diagnostic"
    [v] = ev["verdicts"]
    assert v["status"] == "consistent" and v["n_complete"] == 3202
    assert v["effect"] == pytest.approx(1.32926122488)
    assert sum(g["effect"] < 0 for g in v["groups"]) == 1
    assert (dest / "input.csv").read_bytes() == data.raw
    html = (dest / "report.html").read_text(encoding="utf-8")
    assert "84.0%" in html and "72.9%" in html and "1.34 to 0.29" in html
    assert "No independent confirmation" in html and "script src" not in html
    replay(dest)
    with pytest.raises(FileExistsError):
        run(data, dest)
    (dest / "search.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        replay(dest)


def test_study_attached_to_matching_snapshot():
    study = json.loads((ROOT / "triptych/data/h10.study.json").read_bytes())
    original = json.loads((ROOT / "experiments/verification_fx.json").read_bytes())
    assert study["post_hoc"] == original["post_hoc"]
    assert study["snapshot_sha256"] == original["snapshot_sha256"]
    assert study["counts"] == original["replay"]["verdicts"][0]["counts"]


def test_reverse_simulated_relationship_does_not_change_search(tmp_path):
    first, result = run(simulated_panel(), tmp_path / "stable")
    other, reverse = run(simulated_panel(reverse=True), tmp_path / "reverse")
    assert (first / "search.json").read_bytes() == (other / "search.json").read_bytes()
    assert (first / "plan.json").read_bytes() == (other / "plan.json").read_bytes()
    assert result["verdicts"][0]["status"] == "consistent"
    assert reverse["verdicts"][0]["status"] == "not_replicated"
    html = (other / "report.html").read_text(encoding="utf-8")
    assert "Simulated data" in html and "Did not replicate" in html
    assert "without the dollar" not in html


def test_untrusted_source_and_empty_report(tmp_path):
    path = tmp_path / "local.csv"
    path.write_text(
        "date,A,B,C\n"
        + "".join(f"{date(2020, 1, 1) + timedelta(days=i)},0,0,0\n" for i in range(850))
    )
    dest = tmp_path / "run"
    assert (
        main(
            [
                "run",
                str(path),
                "--units",
                "returns",
                "--source",
                "</script><script>window.hacked=true</script>",
                "--simulation",
                "-o",
                str(dest),
            ]
        )
        == 0
    )
    html = (dest / "report.html").read_text(encoding="utf-8")
    assert "No candidates advanced" in html and "<script>window.hacked" not in html
    assert main(["replay", str(dest)]) == 0
    assert (
        main(["run", str(path), "--units", "prices", "-o", str(tmp_path / "bad")]) == 1
    )
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize(
    "ids,status,mode",
    [
        ([], "consistent", "diagnostic"),
        (["a", "a"], "consistent", "diagnostic"),
        (["b"], "consistent", "diagnostic"),
        (["a"], "supported", "diagnostic"),
        (["a"], "consistent", "sealed"),
    ],
)
def test_fail_closed(ids, status, mode):
    with pytest.raises(ValueError):
        validate(
            dict(candidates=[dict(id="a", status="exploratory")]),
            dict(
                mode=mode,
                verdicts=[dict(id=i, status=status, reason="simulated") for i in ids],
            ),
        )


def test_component_failure_cannot_publish(tmp_path, monkeypatch):
    def broken(*args):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(verification, "evaluate", broken)
    with pytest.raises(RuntimeError, match="simulated"):
        run(simulated_panel(), tmp_path / "run")
    assert not list(tmp_path.iterdir())
