"""Refresh watched daily panels without mutating or reusing saved analyses."""

import json
import os
import tempfile

from . import markets
from .panel import digest
from .run import run


def feed_id(spec):
    return digest(json.dumps(spec, sort_keys=True).encode())


def load(root):
    path = root / ".feeds.json"
    if not path.exists():
        return {}
    return json.loads(path.read_bytes())


def save(root, feeds):
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as tmp:
        json.dump(feeds, tmp, indent=2)
    os.replace(tmp.name, root / ".feeds.json")


def status(root, source):
    return load(root).get(feed_id(source["market"]), {})


def remember(root, folder, daily):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    source = manifest["source"]
    if "market" not in source:
        raise ValueError("Only a downloaded market panel can be refreshed.")
    options = markets.spec(source["market"])
    feeds = load(root)
    item = feeds.setdefault(
        feed_id(options),
        dict(
            options=options,
            key=folder.name,
            checked=source["retrieved"],
            sha256=source["sha256"],
            end=manifest["panel"]["end"],
        ),
    )
    if type(daily) is not bool:
        raise ValueError("Choose whether to refresh daily.")
    item["daily"] = daily
    save(root, feeds)
    return item


def refresh(root, options, daily=None):
    opts = markets.spec(options)
    feeds = load(root)
    ident = feed_id(opts)
    previous = feeds.get(ident, {})
    enabled = previous.get("daily", False) if daily is None else daily
    if type(enabled) is not bool:
        raise ValueError("Invalid daily refresh setting.")
    data = markets.fetch(opts)
    source = data.source
    end = min(c["last"] for c in source["coverage"].values())
    if end < previous.get("end", ""):
        raise ValueError("Feed returned older data. Keeping the previous snapshot.")
    key = previous.get("key", "")
    unchanged = (
        previous.get("sha256") == source["sha256"]
        and (root / key / "manifest.json").is_file()
    )
    if not unchanged:
        dest, _ = run(
            data,
            root / ("market-" + markets.now().strftime("%Y%m%d-%H%M%S-%f")),
            lambda _: None,
        )
        key = dest.name
    feeds[ident] = dict(
        options=opts,
        key=key,
        daily=enabled,
        checked=source["retrieved"],
        sha256=source["sha256"],
        end=end,
    )
    save(root, feeds)
    return dict(key=key, unchanged=unchanged)


def sync_due(root):
    """One attempt per watched set per UTC day. The server job lock guards all writes."""
    current = markets.now()
    # Give providers time to finalize the previous UTC day.
    if current.hour < 6:
        return
    today = current.date().isoformat()
    for ident, item in load(root).items():
        if not item["daily"] or item["checked"][:10] >= today:
            continue
        try:
            refresh(root, item["options"])
        except Exception as exc:
            # Keep failures visible without persisting response bodies or credentials.
            feeds = load(root)
            feeds[ident].update(
                checked=markets.now().isoformat(),
                error=(
                    str(exc)
                    if isinstance(exc, ValueError)
                    else "Refresh failed. Retry manually."
                ),
            )
            save(root, feeds)
