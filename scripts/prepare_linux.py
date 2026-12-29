"""Build the read-only pure-Python runtime from the existing, trusted vllm environment."""

import hashlib
import json
import os
import sys
import sysconfig
import zipfile
from pathlib import Path
from importlib.metadata import version

from swarm_paths import RUNTIME as RUNTIME_ROOT
RUNTIME = RUNTIME_ROOT / "linux"
PACKAGES = ("pytest", "_pytest", "pluggy", "packaging", "iniconfig", "pygments")
SKIP = {
    "__pycache__",
    "site-packages",
    "test",
    "tests",
    "idlelib",
    "ensurepip",
    "turtledemo",
    "tkinter",
    "venv",
}


def collect(archive, root, path):
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name in SKIP or entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                collect(archive, root, Path(entry.path))
            elif entry.name.endswith(".py") and entry.is_file(follow_symlinks=False):
                archive.write(entry.path, Path(entry.path).relative_to(root))


def main():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("use the trusted Python 3.12 runtime")
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    std = Path(sysconfig.get_path("stdlib"))
    site = Path(sysconfig.get_path("purelib"))
    target = RUNTIME / "runtime.zip"
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        collect(archive, std, std)
        for package in PACKAGES:
            collect(archive, site, site / package)
        if (site / "py.py").is_file():
            archive.write(site / "py.py", "py.py")
    target.chmod(0o444)
    info = dict(
        python=sys.version.split()[0],
        packages={p: version(p) for p in PACKAGES if not p.startswith("_")},
        sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
    )
    (RUNTIME / "runtime.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info))


if __name__ == "__main__":
    main()
