"""Exercise the local HTTP interface against temporary run folders."""

import io
import json
import threading
import zipfile
from http.client import HTTPConnection
from urllib.parse import quote

import pytest

from scripts.build_studies import extract
from triptych.web import FILES, WorkspaceServer, simulation


@pytest.fixture
def client(tmp_path):
    with WorkspaceServer(tmp_path, 0) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()

        def send(path, body=None, status=200, **headers):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
            if body is not None:
                headers.setdefault("X-Triptych", "workspace")
            try:
                conn.request("GET" if body is None else "POST", path, body, headers)
                response = conn.getresponse()
                raw = response.read()
                assert response.status == status, raw[:1000]
                if response.getheader("Content-Type") == "application/json":
                    return json.loads(raw)
                return raw
            finally:
                conn.close()

        try:
            yield send
        finally:
            server.shutdown()
            thread.join()


def test_home_and_research_extract(client):
    assert b"Covary" in client("/")
    assert b"workspace" in client("/app.js")
    assert b"grid" in client("/app.css")
    assert client("/api/studies") == extract()
    assert client("/api/runs") == []


@pytest.mark.parametrize(
    "case,expected",
    [("noise", []), ("planted", ["consistent"]), ("reversal", ["not_replicated"])],
)
def test_run_and_reproduce(client, case, expected):
    key = client("/api/simulate/" + case, b"", 201)["key"]
    base = "/api/runs/" + key
    data = client(base)
    assert data["manifest"]["kind"] == "simulation"
    assert [v["status"] for v in data["evaluation"]["verdicts"]] == expected
    assert data["study"] is None
    assert client(base + "/replay", b"") == {"matched": True}
    assert len(client("/api/runs")) == 1


def test_import_and_exports(client, tmp_path):
    raw = simulation("planted").raw
    opts = {
        "title": "test <tag>",
        "kind": "simulation",
        "source": "é",
        "units": "returns",
    }
    headers = {"X-Options": quote(json.dumps(opts))}
    client("/api/upload", b"bad", 400, **headers)
    assert not client("/api/runs")
    key = client("/api/upload", raw, 201, **headers)["key"]
    base = "/api/runs/" + key
    result = client(base)
    assert result["manifest"]["source"]["source"] == "é"
    assert result["search"] == client(base + "/evidence")["search"]
    with zipfile.ZipFile(io.BytesIO(client(base + "/bundle"))) as archive:
        assert set(archive.namelist()) == set(FILES)
        assert archive.read("input.csv") == raw
        report = client(base + "/report")
        assert report == archive.read("report.html") and b"test &lt;tag&gt;" in report
    (tmp_path / key / "input.csv").write_bytes(b"changed")
    for endpoint in (base, base + "/bundle", base + "/report", base + "/evidence"):
        assert "Checksum" in client(endpoint, status=400)["error"]
    client(base + "/replay", b"", 400)


def test_local_boundary(client, tmp_path):
    client("/api/runs", status=403, Host="other.example")
    client("/api/demo", b"", 403, Origin="https://other.example")
    client("/api/demo", b"", 403, **{"X-Triptych": ""})
    for path in (
        "/api/runs/..",
        "/api/runs/%2e%2e",
        "/api/runs/../../pyproject.toml",
        "/data/h10.csv",
    ):
        client(path, status=404)
    assert not client("/api/runs")


def test_market_routes(client, monkeypatch):
    from triptych import markets
    from datetime import datetime, timezone
    from dataclasses import replace

    data = simulation("noise")
    options = dict(
        provider="lse", asset="stocks", symbols=list("ABCDE"), start="2000-01-01"
    )
    source = dict(
        data.source,
        market=options,
        retrieved=datetime.now(timezone.utc).isoformat(),
        coverage={"A": {"last": "2010-12-13"}},
    )
    monkeypatch.setattr(markets, "fetch", lambda _: replace(data, source=source))
    monkeypatch.setattr(markets, "credential", lambda _: "secret-literal")
    assert "secret-literal" not in json.dumps(client("/api/markets"))
    key = client("/api/market", json.dumps({**options, "daily": True}).encode(), 201)[
        "key"
    ]
    base = "/api/runs/" + key
    assert client(base)["feed"]["daily"]
    assert client(base + "/refresh", b"") == dict(key=key, unchanged=True)
    assert not client(base + "/pause", b"")["daily"]
    assert client(base + "/watch", b"")["daily"]
    assert len(client("/api/feeds")) == 1
