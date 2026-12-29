"""Install or remove only Covary's local per-user discovery service."""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time

from triptych.autonomy import LABEL, ROOT


def install(remove=False):
    if sys.platform != "darwin":
        raise SystemExit("This installer requires macOS")
    target = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    target.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    args = [
        str(ROOT.parent / ".venv/bin/python"),
        "-I",
        "-B",
        "-m",
        "triptych.autonomy",
        "serve",
    ]
    if target.is_symlink() or (
        target.exists()
        and plistlib.loads(target.read_bytes()).get("ProgramArguments") != args
    ):
        raise SystemExit("Existing file belongs to another installation")
    loaded = (
        subprocess.run(
            ["launchctl", "print", f"{domain}/{LABEL}"], capture_output=True
        ).returncode
        == 0
    )
    if loaded:
        if not target.exists():
            raise SystemExit("Existing service has no matching configuration")
        subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], check=True)
    if remove:
        target.unlink(missing_ok=True)
        print("Service removed. Research records preserved.")
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    config = dict(
        Label=LABEL,
        ProgramArguments=args,
        WorkingDirectory=str(ROOT.parent),
        ProcessType="Background",
        KeepAlive=True,
        RunAtLoad=True,
        ThrottleInterval=60,
        Umask=0o077,
        StandardErrorPath=str(ROOT / ".discovery-errors.log"),
        EnvironmentVariables={
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        },
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        f = Path(temp) / "agent.plist"
        f.write_bytes(plistlib.dumps(config))
        f.chmod(0o600)
        f.replace(target)
    # bootout may return while launchd is still releasing the previous job.
    for delay in (0, 0.5, 1, 2):
        time.sleep(delay)
        started = subprocess.run(
            ["launchctl", "bootstrap", domain, str(target)],
            capture_output=True,
            text=True,
        )
        if started.returncode == 0:
            break
        if started.returncode != 5:
            raise SystemExit(started.stderr)
    else:
        raise SystemExit(started.stderr)
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--remove", action="store_true")
    install(parser.parse_args().remove)
