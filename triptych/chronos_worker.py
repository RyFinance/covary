"""Isolated offline inference process. No provider credentials, model hub or labels."""

import hashlib
import os
from pathlib import Path
import sys

ROOT = Path.home() / "Library/Application Support/Triptych/models/chronos-3-base"
REVISION = "b65dbfd2bd25406babf520e5da5a13a5e94beca2"
FILES = {
    "config.json": "1ddbfda3e4cdd21e7c00868d15e23a2d4ae7ec2c6afef832cd487518b246322b",
    "model.safetensors": "ff8ec0605f8fa6114fa8b9a379a016babb547c7dada91c007ac9bea7643a8ccc",
}


def verify(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected Chronos file hash for {path.name}")


def install():
    import tempfile
    from urllib.request import urlopen
    from shutil import copyfileobj

    ROOT.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        path = ROOT / name
        if not path.is_file():
            print(f"Downloading {name} to {ROOT}", flush=True)
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                out = Path(tmp) / name
                url = f"https://huggingface.co/amazon/chronos-3-base/resolve/{REVISION}/{name}"
                with urlopen(url, timeout=120) as src, out.open("wb") as dst:
                    copyfileobj(src, dst, 1024**2)
                verify(out, sha)
                out.replace(path)
        verify(path, sha)
        print(f"Verified {name} · {path.stat().st_size:,} bytes")


def mps_compat(torch):
    # Chronos 3.0.0 uses float64 and int64 scatter_reduce here, unsupported
    # on MPS. Preserve the upstream implementations in this child process.
    from chronos.chronos3 import model, text_layers

    def local(fn):
        def call(*args):
            return fn(*(x.cpu() if torch.is_tensor(x) else x for x in args)).to(
                args[0].device
            )

        return call

    text_layers.context_scale_features = local(text_layers.context_scale_features)
    model._first_observed_position = local(model._first_observed_position)


def infer(src, dst, steps="1"):
    steps = int(steps)
    if steps not in (1, 3):
        raise ValueError("Unsupported horizon")
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_PROGRESS_BARS="1"
    )
    for name, sha in FILES.items():
        verify(ROOT / name, sha)
    from importlib.metadata import version
    import torch
    import numpy as np
    from chronos import Chronos3Pipeline

    if version("chronos-forecasting") != "3.0.0":
        raise ValueError("Expected chronos-forecasting 3.0.0")
    torch.set_num_threads(3)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "mps":
        mps_compat(torch)
    pipe = Chronos3Pipeline.from_pretrained(
        str(ROOT),
        device_map=device,
        dtype=torch.float16 if device == "mps" else torch.float32,
        local_files_only=True,
    )
    a = np.load(src, allow_pickle=False)
    step = max(1, 64 // a.shape[1])
    out = []
    for i in range(0, len(a), step):
        q, _ = pipe.predict_quantiles(
            a[i : i + step],
            prediction_length=steps,
            quantile_levels=[j / 100 for j in range(1, 100)],
            cross_learning=False,
            context_upsampling=False,
            clip_nonnegative=False,
            snap_integers=False,
            batch_size=64,
        )
        out.extend(x.detach().float().cpu().numpy()[:, steps - 1, :] for x in q)
        print(
            f"Chronos-3 Base · {device.upper()} · {len(out):,} / {len(a):,} origins",
            flush=True,
        )
    np.savez(
        dst,
        q=np.stack(out),
        device=device,
        torch=str(torch.__version__),
        chronos=version("chronos-forecasting"),
        transformers=version("transformers"),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        install()
    else:
        infer(*sys.argv[1:])
