"""Small synthetic challenge for the pinned checkpoint, separate from 700 ridge trials."""

from pathlib import Path
import tempfile
import json
import numpy as np
from experiments.forecast_bench import SCENARIOS, fixture
from triptych import challenge, lab
from triptych.run import encode
from verification.forecast import start_at

SEED = 987654
N = 128


def main():
    blocks = []
    inputs = []
    for case in SCENARIOS:
        panel = fixture(SEED, case)
        plan = lab.freeze(panel, None)
        block = panel.block(later=True)
        x = block[2]
        t = np.linspace(max(127, start_at(len(x))), len(x) - 2, N, dtype=int)
        inputs.append(np.stack([x[i - 127 : i + 1].T for i in t]).astype("f"))
        blocks.append((case, plan, block, t))
    # Repeat the first batch with every other context poisoned.
    poisoned = inputs[0][:16].copy()
    poisoned[1:] *= -3
    batch = np.concatenate([*inputs, poisoned])
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        challenge.infer(batch, dest, print)
        with np.load(dest / "predictions.npz", allow_pickle=False) as f:
            q = f["q"]
            runtime = {
                k: str(f[k]) for k in ("device", "torch", "chronos", "transformers")
            }
    diff = float(abs(q[0] - q[-16]).max())
    rows = []
    for i, (case, plan, block, t) in enumerate(blocks):
        results = challenge.score(plan, *block, t, q[i * N : (i + 1) * N])
        for r in results:
            row = dict(
                case=case,
                target=r["target"],
                goal=r["goal"],
                n=r["n"],
                choice=r["selected"],
                status=r["status"],
                loss={k: v["brier"] for k, v in r["metrics"].items()},
            )
            rows.append(row)
            if row["target"] == "C":
                print(json.dumps(row))
    report = dict(
        kind="simulation",
        seed=SEED,
        runtime=runtime,
        revision=challenge.REVISION,
        max_diff=diff,
        rows=rows,
    )
    Path("experiments/chronos_trials.json").write_bytes(encode(report))
    if diff != 0:
        raise ValueError(
            "Forecast changed when other contexts changed. Inspect before interpreting."
        )


if __name__ == "__main__":
    main()
