"""Local-only interactive workspace for the same diagnostic bundles as the CLI."""

import csv
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import urlsplit
import webbrowser
import zipfile

import numpy as np

from . import feeds, markets
from .panel import MAX_BYTES, Input, digest, parse
from .report import follow_up
from .run import RECORDS, replay, run, validate

HERE = Path(__file__).parent
FILES = ("manifest.json", "input.csv", *RECORDS, "report.html")
ASSETS = {
    "/": ("workspace.html", "text/html; charset=utf-8"),
    "/app.js": ("workspace.js", "text/javascript; charset=utf-8"),
    "/app.css": ("workspace.css", "text/css; charset=utf-8"),
    "/api/studies": ("data/studies.json", "application/json"),
    "/example.csv": ("data/h10.csv", "text/csv"),
}
SCENARIOS = {
    "planted": "Planted interaction",
    "reversal": "Reversing interaction",
    "noise": "Independent noise",
}


def simulation(case):
    """A reproducible teaching fixture. No code or parameters come from the client."""
    rng = np.random.default_rng(433)
    x = rng.normal(0, 0.01, (4000, 5))
    if case != "noise":
        x[:, 2] = (
            np.sign(x[:, 0] * x[:, 1])
            * np.where(rng.random(len(x)) < 0.2, -1, 1)
            * abs(x[:, 2])
        )
        if case == "reversal":
            x[2000:, 2] *= -1
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", *"ABCDE"])
    for i, row in enumerate(x):
        writer.writerow([date(2000, 1, 1) + timedelta(days=i), *row])
    raw = buf.getvalue().encode()
    return Input(
        raw,
        "returns",
        "simulation",
        dict(
            title=SCENARIOS[case],
            source=f"Covary synthetic example · {case} · seed 433 · dates are row labels",
            sha256=digest(raw),
        ),
    )


def imported(raw, options):
    units, kind = options["units"], options["kind"]
    title, source = options["title"], options["source"]
    if (
        not isinstance(title, str)
        or not isinstance(source, str)
        or len(title) > 160
        or len(source) > 500
    ):
        raise ValueError("Invalid dataset title or source.")
    return Input(
        raw,
        units,
        kind,
        dict(
            title=title.strip() or "Imported CSV",
            source=source.strip() or "Local CSV • provenance not supplied",
            sha256=digest(raw),
        ),
    )


def directory(root, key):
    folder = root / key
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", key)
        or not folder.is_dir()
        or folder.is_symlink()
        or any((folder / f).is_symlink() or not (folder / f).is_file() for f in FILES)
    ):
        raise FileNotFoundError("No complete run with that ID.")
    return folder


def history(root):
    records = []
    for path in root.iterdir():
        try:
            folder = directory(root, path.name)
            m = json.loads((folder / "manifest.json").read_bytes())
            if m["schema"] == 1:
                records.append(
                    dict(
                        key=folder.name,
                        title=m["source"]["title"],
                        kind=m["kind"],
                        created=m["created"],
                        series=len(m["panel"]["series"]),
                        rows=m["panel"]["rows"],
                    )
                )
        except (OSError, TypeError, KeyError, ValueError):
            continue
    return sorted(records, key=lambda item: item["created"], reverse=True)


def contents(folder):
    files = {name: (folder / name).read_bytes() for name in FILES}
    m = json.loads(files["manifest.json"])
    for name in FILES[1:]:
        if digest(files[name]) != m["sha256"][name]:
            raise ValueError(
                f"Checksum mismatch for {name}. The original run is unchanged."
            )
    return files


def workspace(folder):
    files = contents(folder)
    m = json.loads(files["manifest.json"])
    search, plan, ev = [json.loads(files[name]) for name in RECORDS]
    validate(search, ev)
    if (
        plan["report"] != search
        or plan["plan_id"] != ev["plan_id"]
        or ev["provenance"] != plan["provenance"]
        or m["kind"] != ev["provenance"]["kind"]
    ):
        raise ValueError("Inconsistent run records.")
    data = Input(files["input.csv"], m["units"], m["kind"], m["source"])
    panel = parse(data)
    if panel.summary() != m["panel"] or digest(data.raw) != m["source"]["sha256"]:
        raise ValueError("Inconsistent panel metadata.")
    # Display the recorded observations. Never compound across missing returns.
    if data.units == "prices":
        reader = csv.reader(io.StringIO(data.raw.decode("utf-8-sig"), newline=""))
        next(reader)
        next(reader)  # Align prices to the first return date.
        points = [
            [
                None
                if x.strip().upper() in ("", "NA", "ND", "N/A", "NAN")
                else float(x)
                for x in row[1:]
            ]
            for row in reader
        ]
    else:
        points = np.where(np.isnan(panel.values), None, panel.values).tolist()
    return dict(
        key=folder.name,
        feed=feeds.status(folder.parent, m["source"])
        if "market" in m["source"]
        else None,
        manifest=m,
        search=search,
        evaluation=ev,
        study=follow_up(m, ev),
        dates=panel.times,
        points=points,
    )


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            z.writestr(name, files[name])
    return output.getvalue()


class Handler(BaseHTTPRequestHandler):
    def send(self, body, content_type="application/json", status=200, attachment=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        if attachment:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{attachment}"'
            )
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self):
        host = self.headers.get("Host")
        if (
            host
            not in (
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            )
            or self.headers.get("Origin", f"http://{host}") != f"http://{host}"
        ):
            return self.send({"error": "Use the local workspace address."}, status=403)
        try:
            path = urlsplit(self.path).path
            if self.command == "GET":
                self.read(path)
            elif self.headers.get("X-Triptych") != "workspace":
                self.send({"error": "Invalid request."}, status=403)
            elif not self.server.job.acquire(blocking=False):
                self.send(
                    {"error": "Another run is in progress. Try again shortly."},
                    status=409,
                )
            else:
                try:
                    self.write(path)
                finally:
                    self.server.job.release()
        except FileNotFoundError:
            self.send({"error": "Run or file not found."}, status=404)
        except (KeyError, TypeError, IndexError):
            self.send({"error": "Incomplete or invalid record."}, status=400)
        except (ValueError, RuntimeError, csv.Error, OSError, ArithmeticError) as exc:
            self.send({"error": str(exc)}, status=400)

    do_GET = do_POST = dispatch

    def read(self, path):
        if path in ASSETS:
            name, mime = ASSETS[path]
            return self.send(
                (HERE / name).read_bytes(),
                mime,
                attachment="h10.csv" if path == "/example.csv" else None,
            )
        if path == "/api/markets":
            return self.send(markets.catalog())
        if path == "/api/feeds":
            return self.send(list(feeds.load(self.server.root).values()))
        if path == "/api/runs":
            return self.send(history(self.server.root))
        match = re.fullmatch(r"/api/runs/([^/]+)(?:/(report|bundle|evidence))?", path)
        if not match:
            raise FileNotFoundError
        key, action = match.groups()
        folder = directory(self.server.root, key)
        if not action:
            return self.send(workspace(folder))
        files = contents(folder)
        if action == "bundle":
            return self.send(
                archive(files), "application/zip", attachment=f"covary-{key}.zip"
            )
        if action == "report":
            return self.send(
                files["report.html"],
                "application/octet-stream",
                attachment=f"covary-{key}.html",
            )
        result = {
            name.split(".")[0]: json.loads(files[name])
            for name in ("manifest.json", *RECORDS)
        }
        result["published_follow_up"] = follow_up(
            result["manifest"], result["evaluation"]
        )
        self.send(result, attachment=f"covary-{key}.json")

    def write(self, path):
        root = self.server.root
        if path == "/api/market":
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 4096:
                raise ValueError("Supply a market panel.")
            options = json.loads(self.rfile.read(size))
            if not isinstance(options, dict):
                raise ValueError("Invalid market panel.")
            return self.send(
                feeds.refresh(root, options, options.get("daily")), status=201
            )
        match = re.fullmatch(r"/api/runs/([^/]+)/(refresh|watch|pause)", path)
        if match:
            folder = directory(root, match.group(1))
            source = json.loads(contents(folder)["manifest.json"])["source"]
            if match.group(2) == "refresh":
                return self.send(feeds.refresh(root, source["market"]))
            return self.send(feeds.remember(root, folder, match.group(2) == "watch"))
        match = re.fullmatch(r"/api/runs/([^/]+)/replay", path)
        if match:
            result = replay(directory(root, match.group(1)), lambda msg: None)
            if result == "legacy":
                return self.send({"matched": True, "legacy": True})
            return self.send({"matched": True})
        if path == "/api/demo":
            data = Input.demo()
        elif path.removeprefix("/api/simulate/") in SCENARIOS and path.startswith(
            "/api/simulate/"
        ):
            data = simulation(path.split("/")[-1])
        elif path == "/api/upload":
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_BYTES:
                raise ValueError("Choose a nonempty CSV up to 32 MiB.")
            from urllib.parse import unquote

            options = json.loads(unquote(self.headers["X-Options"] or "{}"))
            data = imported(self.rfile.read(size), options)
        else:
            raise FileNotFoundError
        dest, _ = run(data, root / ("run-" + secrets.token_hex(8)), lambda msg: None)
        self.send({"key": dest.name}, status=201)


class WorkspaceServer(ThreadingHTTPServer):
    def __init__(self, root, port):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.job = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)


def watch(server, stop):
    while not stop.is_set():
        if server.job.acquire(blocking=False):
            try:
                feeds.sync_due(server.root)
            except (OSError, ValueError, KeyError, TypeError):
                print(
                    "Unable to sync the market feed registry. Check the local run library.",
                    flush=True,
                )
            finally:
                server.job.release()
        stop.wait(300)


def serve(root, port, open_browser):
    with WorkspaceServer(root, port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Covary  {url}  ·  {server.root}  ·  Ctrl+C to stop", flush=True)
        stop = threading.Event()
        threading.Thread(target=watch, args=(server, stop), daemon=True).start()
        if open_browser:
            threading.Timer(0.2, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
