"""Bundle a small, read-only extract of the archived research for the offline app."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def extract():
    def read(name):
        return json.loads((ROOT / "experiments" / (name + ".json")).read_bytes())

    summary = read("verification_summary")
    industry = read("verification_industry")
    search = read("engine_results")["industry"]
    titles = {c["id"]: c["title"] for c in search["candidates"]}
    return {
        "simulation": {
            world: {
                "panels": item["panels"],
                "submitted": item["counts"]["engine_selected"],
                "engine": item["counts"]["engine_agrees"],
                "simple": item["counts"]["baseline_agrees"],
                "interval": item["wilson95"]["engine_agrees"],
            }
            for world, item in summary.items()
        },
        "industry": [
            dict(title=titles[v["id"]], status=v["status"], reason=v["reason"])
            for v in industry["verdicts"]
        ],
        "calibration": {
            world: dict(n=len(v["trials"]), counts=v["counts"])
            for world, v in read("verification_calibration").items()
        },
    }


if __name__ == "__main__":
    (ROOT / "triptych/data/studies.json").write_text(
        json.dumps(extract(), indent=2) + "\n"
    )
