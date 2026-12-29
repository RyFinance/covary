"""Build a local macOS application bound to this checkout and Python environment."""

import json
from pathlib import Path
import plistlib
import subprocess
import sys
import sysconfig
import tempfile

from mac_icon import build_icon

if sys.platform != "darwin":
    raise SystemExit("This installer requires macOS.")
root = Path(__file__).resolve().parents[1]
dest = Path.home() / "Applications" / "Covary.app"
dest.parent.mkdir(exist_ok=True)
identifier = "org.triptych.research.local"
if dest.is_symlink() or (
    dest.exists()
    and plistlib.loads((dest / "Contents/Info.plist").read_bytes()).get(
        "CFBundleIdentifier"
    )
    != identifier
):
    raise SystemExit("Another application occupies this path.")
lib = Path(sysconfig.get_config_var("LIBDIR"))
dylib = lib / f"libpython{sysconfig.get_python_version()}.dylib"
if not dylib.is_file():
    raise SystemExit(f"Shared Python runtime required at {dylib}")
with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
    work = Path(temp)
    bundle = work / dest.name
    content = bundle / "Contents"
    (content / "MacOS").mkdir(parents=True)
    (content / "Resources").mkdir()
    build_icon(work, content / "Resources/Covary.icns")
    (content / "Info.plist").write_bytes(
        plistlib.dumps(
            dict(
                CFBundleExecutable="Covary",
                CFBundleIdentifier=identifier,
                CFBundleName="Covary",
                CFBundleIconFile="Covary.icns",
                CFBundlePackageType="APPL",
                CFBundleVersion="2",
                CFBundleShortVersionString="0.1.0",
                NSHighResolutionCapable=True,
            )
        )
    )
    subprocess.run(
        [
            "clang",
            "-O2",
            "-I" + sysconfig.get_path("include"),
            "-DCHECKOUT=" + json.dumps(str(root)),
            "-DINTERPRETER=" + json.dumps(sys.executable),
            str(root / "scripts/launcher.c"),
            str(dylib),
            "-Wl,-rpath," + str(lib),
            "-o",
            str(content / "MacOS/Covary"),
        ],
        check=True,
    )
    subprocess.run(["codesign", "--force", "--sign", "-", str(bundle)], check=True)
    backup = work / "old.app"
    if dest.exists():
        dest.rename(backup)
    try:
        bundle.rename(dest)
    except OSError:
        if backup.exists():
            backup.rename(dest)
        raise
print(dest)
