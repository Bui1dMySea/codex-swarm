"""Resolve the checkout and private host state independently of the caller's cwd."""

import shutil
import sys
import tomllib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CONFIG = PROJECT / "config.local.toml"
settings = tomllib.loads(CONFIG.read_text()) if CONFIG.is_file() else {}


def absolute_path(key, default):
    value = Path(settings.get(key, default))
    if not value.is_absolute():
        raise ValueError(f"{key} must be an absolute path in {CONFIG}")
    return value


ROOT = absolute_path("workspace", PROJECT).resolve(strict=True)
BASE = ROOT / ".codex" / "dual-source"
RUNTIME = BASE / "tal-swarm-runtime"
GUEST_PYTHON = absolute_path("guest_python", sys.executable)
CODEX_CLI = absolute_path("codex_cli", shutil.which("codex") or ROOT / "local/bin/codex")
PORT = settings.get("port", 8642)
if type(PORT) is not int or not 1 <= PORT <= 65535:
    raise ValueError(f"Invalid dashboard port in {CONFIG}")
