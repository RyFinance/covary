"""Run one fixed pilot and reproduce it from its saved inventory."""

import argparse
from contextlib import closing
from pathlib import Path
import json

from triptych import autonomy as a, links
from experiments.liquid_challenge import evaluate, save


def launch(db):
    feeds = sorted(k for k, v in a.FEEDS.items() if v["asset"] == "stocks")
    out = []
    for round_no in (0, 1):
        for name in feeds:
            opts = a.FEEDS[name]
            others = [
                k
                for k in feeds
                if k != name
                and a.FEEDS[k]["interval"] == opts["interval"]
                and len(set(a.FEEDS[k]["symbols"]) - set(opts["symbols"])) >= 2
            ]
            driver = others[round_no % len(others)]
            ident = links.cycle(db, name, seed=95000 + len(out), pilot_driver=driver)
            row = links.evidence(db, ident)
            print(ident, name, driver, row["phase"], row["problem"], flush=True)
            out.append(ident)
    return out


def rebuild(db, ids):
    rows = []
    for i in ids:
        r = links.evidence(db, i)
        if r["phase"] != "done":
            raise ValueError(f"Check failed study C{i}")
        links.reproduce(db, i)
        panel = links.frame(db, r)
        for v in (2, 3, 4):
            result = evaluate(panel, r["seed"], v, i)
            if v == 4:
                assert result["forecasts"] == r["forecasts"]
                assert result["verdict"] == r["verdict"]
            rows.append(dict(case=r["target"], driver=r["driver"], study=i, **result))
    save(rows, "liquid_pilot")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    inventory = Path("experiments/liquid_ids.json")
    with closing(a.connect(read=not args.launch)) as db:
        if args.launch:
            with inventory.open("x") as fp:
                json.dump(launch(db), fp)
                fp.write("\n")
        rebuild(db, json.loads(inventory.read_text()))
