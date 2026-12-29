from datetime import datetime, timezone
import json
import shutil
import subprocess

import numpy as np
import pytest

from triptych import long_history as h, pension, mcp_server
from verification import retirement as r, reconciliation as audit


def flat(n, rate=0.0, inflation=0.0):
    return [
        dict(year=1900 + i, returns=[rate] * 3, inflation=inflation) for i in range(n)
    ]


def run(rows, *, years=2, spend=0.0, account="sheltered", expense=0.0, trade=0.0):
    return r.simulate(rows, years, spend, account, "60/40", 0.0, expense, trade=trade)


def test_beginning_withdrawals_inflation_and_terminal_tax():
    assert run(flat(2), spend=0.1)["median"] == pytest.approx(0.8)
    assert run(flat(2, 0, 0.10), spend=0.1)["median"] == pytest.approx(0.79 / 1.21)
    assert run(flat(2), spend=0.1, account="deferred")["median"] == pytest.approx(0.6)
    assert run(flat(2, 0.1, 0.1), spend=0.1)["median"] == pytest.approx(0.8)
    assert run(flat(2), trade=0.01, expense=0.01)["median"] == pytest.approx(
        0.99**3 / 1.01
    )
    assert run(flat(2), spend=0.6)["first_shortfall"] == [2]
    assert run(flat(2), spend=0.5)["first_shortfall"] == [0]
    assert run(flat(2), spend=0.9, account="deferred")["first_shortfall"] == [1]


def test_calendar_gaps_and_no_selection():
    series = flat(6)
    del series[2]
    assert run(series)["starts"] == [1900, 1903, 1904]
    with pytest.raises(ValueError):
        run(series, years=4)
    with pytest.raises(ValueError):
        run(flat(2, -1))
    with pytest.raises(ValueError):
        run(flat(2), trade=-1)
    with pytest.raises(ValueError):
        run(flat(2), expense=np.nan)


def test_basis_tax_and_sale_order():
    rows = flat(2)
    rows[0]["returns"] = [0.5, 0, 0]
    pro = run(rows, account="taxable", spend=0.1)
    aware = run(rows, account="tax-aware", spend=0.1)
    assert pro["through_final_year_tax"][0] > 0
    # Price gain tax applies on sales, with net distributions separately added to basis.
    base = run(flat(2), account="taxable")
    assert base["through_final_year_tax"][0] == pytest.approx((1 + 0.9958) * 0.0042)
    assert base["median"] == pytest.approx(0.9958**2)
    assert aware["median"] >= pro["median"] - 1e-12
    assert run(flat(2), account="tax-aware")["median"] == pytest.approx(base["median"])


def test_annual_rounding_conflict_and_missing_cpi():
    def tr(values):
        return "<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>"

    page = tr(
        [
            "Year",
            "Stocks (includes dividends)",
            "",
            "T.Bill",
            "10-year",
            "",
            "",
            "",
            "includes dividends",
            "",
            "T.Bill",
            "T. Bond",
        ]
    )
    page += tr([1928, "10%", "", "1%", "2%", "", "", "", "$110", "", "101", "102"])
    page += tr([1929, "10%", "", "1%", "2%", "", "", "", "$121", "", "102.01", "109"])
    cpi = "observation_date,CPIAUCNS\n1927-12-01,100\n1928-12-01,110\n1929-12-01,120"
    rows, issues = h.annual(page, cpi)
    assert len(rows) == 1 and rows[0]["inflation"] == pytest.approx(0.1)
    assert issues[0]["year"] == 1929 and issues[0]["reason"] == "wealth discrepancy"
    with pytest.raises(ValueError):
        h.annual(page, cpi.replace("1927-12", "1927-10"))
    with pytest.raises(ValueError):
        h.annual(page.replace("1929", "1931"), cpi)


def test_dividend_reconciliation_and_splits():
    metadata = dict(symbol="AAA", currency="USD")
    chart = dict(
        meta=metadata,
        events=dict(
            dividends={"0": dict(date=0, amount=0.24)},
            splits={"a": dict(date=1e8, denominator=4, numerator=1)},
        ),
    )
    div = dict(
        id="1",
        ticker="AAA",
        currency="USD",
        split_adjusted_cash_amount=0.23812,
        ex_dividend_date="1970-01-01",
    )

    def check(payload):
        return h.reconcile("AAA", chart, payload, "1970", "1971")

    assert check([div])[0]["1970-01-01"] == 0.23812
    with pytest.raises(ValueError):
        check([div, div])
    with pytest.raises(ValueError):
        check([])
    with pytest.raises(ValueError):
        check([dict(div, split_adjusted_cash_amount=1.0)])


def test_fill_validation_and_unfilled_orders():
    orders = dict(
        currency="USD",
        account="sample",
        issued="2001-01-02T12:00Z",
        orders=[
            dict(
                id=k,
                side=s,
                symbol="ABC",
                price="100",
                quantity="10",
                decision="2001-01-02T11:59Z",
            )
            for k, s in [("a", "buy"), ("b", "sell"), ("c", "buy")]
        ],
    )

    def fill(key, px, qty):
        return dict(id=key, price=px, quantity=qty, fee="1", at="2001-01-02T12:02Z")

    broker = dict(
        currency="USD",
        account="sample",
        environment="live",
        issued="2001-01-02T13:00Z",
        orders=[
            dict(
                id="a",
                symbol="ABC",
                side="buy",
                status="filled",
                fills=[fill("1", "101", "10")],
            ),
            dict(
                id="b",
                symbol="ABC",
                side="sell",
                status="partial",
                fills=[fill("2", "99", "5")],
            ),
            dict(id="c", symbol="ABC", side="buy", status="canceled", fills=[]),
        ],
    )
    result = audit.reconcile(orders, broker)
    assert result["executed_cost_bp"] == pytest.approx(17 / 1500 * 10000)
    assert result["partial"] == 1 and result["unfilled"] == 1
    with pytest.raises(ValueError):
        audit.reconcile(orders, dict(broker, environment="paper"))
    with pytest.raises(ValueError):
        audit.reconcile(orders, dict(broker, orders=broker["orders"][:-1]))
    for change in (
        dict(id="1"),
        dict(price="nan"),
        dict(at="2000-01-01T00:00Z"),
        dict(quantity="11"),
    ):
        prior = broker["orders"][1]["fills"][0]
        broker["orders"][1]["fills"][0] = dict(prior, **change)
        with pytest.raises(ValueError):
            audit.reconcile(orders, broker)
        broker["orders"][1]["fills"][0] = prior


@pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="OpenSSH unavailable")
def test_test_only_signatures_and_role_separation(tmp_path):
    folder = tmp_path / "records"
    folder.mkdir()
    trust = tmp_path / "public.json"
    now = datetime(2020, 2, 1, tzinfo=timezone.utc)

    def check():
        return audit.inspect(folder, trust, "fixture", now)

    assert check()["custody"] == "absent"
    pins = {}

    def sign(role, when, **kwargs):
        k = tmp_path / role
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(k)], check=True
        )
        pins[role] = k.with_suffix(".pub").read_text().split()[1]
        data = dict(
            role=role,
            report="fixture",
            issued=f"2020-01-0{when}T00:00Z",
            expires="2021-01-01T00:00Z",
            **kwargs,
        )
        path = folder / (role + ".json")
        path.write_text(json.dumps(data))
        subprocess.run(
            [
                "ssh-keygen",
                "-Y",
                "sign",
                "-f",
                str(k),
                "-n",
                "triptych-" + role,
                str(path),
            ],
            check=True,
            capture_output=True,
        )
        return audit.sha256(path.read_bytes()).hexdigest()

    h1 = sign(
        "instructions",
        1,
        currency="USD",
        account="test",
        orders=[
            dict(
                id="i",
                symbol="XYZ",
                side="buy",
                price="10",
                quantity="1",
                decision="2019-12-31T12:00Z",
            )
        ],
    )
    h2 = sign(
        "broker",
        2,
        currency="USD",
        account="test",
        environment="live",
        instructions_sha256=h1,
        orders=[dict(id="i", symbol="XYZ", side="buy", status="canceled", fills=[])],
    )
    h3 = sign("custodian", 3, account="test", broker_sha256=h2, decision="reconciled")
    sign("risk", 4, custodian_sha256=h3, decision="rejected")
    trust.write_text(json.dumps(pins))
    assert check()["risk"] == "rejected" and not check()["live_authorized"]
    assert check()["execution"]["executed_cost_bp"] is None
    assert audit.inspect(folder, trust, "other", now)["execution"] == "absent"
    assert (
        audit.inspect(
            folder, trust, "fixture", datetime(2025, 1, 1, tzinfo=timezone.utc)
        )["execution"]
        == "absent"
    )
    (folder / "broker.json").write_bytes(b"{}")
    assert check()["execution"] == "absent"
    trust.write_text(json.dumps(dict(pins, risk=pins["custodian"])))
    assert check()["state"].startswith("missing")


def test_bad_report_not_silently_used(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    assert mcp_server.retirement_evidence() == dict(status="no report")
    with pytest.raises(ValueError):
        mcp_server.retirement_evidence(years=31)
    base = tmp_path / ".retirement"
    folder = base / "snapshot"
    folder.mkdir(parents=True)
    (folder / "result.z").write_bytes(b"changed")
    (base / "latest.json").write_text(
        json.dumps(dict(folder="snapshot", checksum="bad"))
    )
    assert pension.overview(base)["status"] == "report unavailable"
    with pytest.raises(ValueError):
        pension.read(base)


def test_schedule_cooldown_worker_and_failed_intake(tmp_path, monkeypatch):
    base = tmp_path / ".retirement"
    calls = []

    class Worker:
        def poll(self):
            return None

    def launch(command, **kwargs):
        calls.append(command)
        return Worker()

    monkeypatch.setattr(pension.subprocess, "Popen", launch)
    current = pension.schedule(tmp_path, None)
    assert calls[0][-3:] == ["refresh", "--root", str(tmp_path)]
    assert pension.schedule(tmp_path, current) is current
    assert pension.schedule(tmp_path, None) is None
    assert len(calls) == 1
    (base / "latest.json").write_bytes(b"prior report")

    def fail(folder, until):
        folder.mkdir()
        (folder / "partial").write_bytes(b"incomplete")
        raise ValueError("provider unavailable")

    monkeypatch.setattr(h, "fetch", fail)
    with pytest.raises(ValueError, match="provider unavailable"):
        pension.refresh(base)
    state = json.loads((base / "refresh.json").read_bytes())
    assert state["status"] == "failed"
    assert state["next"] > pension.time.time() + 86300
    assert json.loads((base / state["folder"] / "attempt.json").read_bytes()) == state
    assert (base / "latest.json").read_bytes() == b"prior report"
    assert pension.schedule(tmp_path, None) is None


def test_sequence_risk_and_withdrawal_order_counterexample():
    # Same buy-and-hold wealth, different ability to pay for spending.
    rows = flat(3)
    rows[0]["returns"] = [-0.6] * 3
    rows[2]["returns"] = [1.5] * 3
    assert run(rows, years=3, spend=0.2)["completed"] == 0
    rows[0]["returns"], rows[2]["returns"] = rows[2]["returns"], rows[0]["returns"]
    assert run(rows, years=3, spend=0.2)["completed"] == 1
    # Overweight selling can reduce exposure to an asset that keeps appreciating.
    rows = flat(3)
    rows[0]["returns"] = [0.12, 0.0, 0.0]
    rows[1]["returns"] = [0.5, 0.0, 0.0]

    def compare(account):
        return r.simulate(rows, 3, 0.05, account, "60/40", 0.05, 0)["median"]

    assert compare("tax-aware") < compare("taxable")
