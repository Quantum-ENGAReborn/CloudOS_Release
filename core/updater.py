"""System updates.

main.py holds STARTUP_VERSION (the version this copy last started on); core/theme.py holds OS_VERSION (the latest
version) and UPDATE_DELAY_TIME (seconds the update takes). At startup `pending()` compares the two; if they differ
the update screen runs, and `record()` then rewrites STARTUP_VERSION in main.py to the latest version.
"""
import os
import re
import shutil
import sys
from pathlib import Path
from . import theme
from .changelog import CHANGELOG

MAIN_PY = Path(__file__).resolve().parent.parent / "main.py"


def parse(v) -> tuple:
    out = []
    for part in str(v).replace("-", ".").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def current() -> str:
    return theme.OS_VERSION


def delay_seconds() -> float:
    """UPDATE_DELAY_TIME from core/theme.py: how many seconds the update takes."""
    try:
        return max(0.0, float(theme.UPDATE_DELAY_TIME))
    except (TypeError, ValueError):
        return 6.0


def pending(startup_version, cfg):
    """(old, new) if main.py's STARTUP_VERSION differs from theme.OS_VERSION, else None.
    Brand-new systems (setup not finished yet) have nothing to update."""
    if not cfg["setup_done"]:
        return None
    if parse(startup_version) != parse(current()):
        return str(startup_version), current()
    return None


def record(version=None):
    """Rewrite STARTUP_VERSION in main.py to `version` (default: the latest). Returns True on success."""
    v = version or current()
    try:
        src = MAIN_PY.read_text(encoding="utf-8")
        new, n = re.subn(r'(?m)^STARTUP_VERSION\s*=\s*["\'][^"\']*["\']', f'STARTUP_VERSION = "{v}"', src, count=1)
        if n == 0:
            raise RuntimeError("STARTUP_VERSION line not found in main.py")
        if new != src:
            tmp = MAIN_PY.with_suffix(".tmp")
            tmp.write_text(new, encoding="utf-8")
            os.replace(tmp, MAIN_PY)
        return True
    except Exception as e:
        sys.stderr.write(f"[updater] could not save the new version to main.py: {e}\n")
        return False


def notes_between(old, new):
    """Changelog entries for every version after `old` up to and including `new`, newest first."""
    out = [(v, e) for v, e in CHANGELOG.items() if parse(old) < parse(v) <= parse(new)]
    return sorted(out, key=lambda x: parse(x[0]), reverse=True)


# ------------------------------------------------------------------ the update itself
def _folders(ctx):
    for d in ("Documents", "Music", "Videos", "Pictures", "Apps", "Downloads"):
        (theme.USERDATA / d).mkdir(parents=True, exist_ok=True)


def _settings(ctx):
    from .config import DEFAULTS
    import json
    for k, v in DEFAULTS.items():
        ctx.cfg.data.setdefault(k, json.loads(json.dumps(v)))
    ctx.cfg.save()


def _caches(ctx):
    shutil.rmtree(theme.USERDATA / ".browser" / "cache", ignore_errors=True)


def _finish(ctx):
    record()


def steps(old, new):
    """[(label, fn(ctx))] - what the updater does. Add version-specific migrations here when needed."""
    return [("Checking system files", _folders),
            ("Migrating your settings", _settings),
            ("Clearing old caches", _caches),
            (f"Finishing CloudOS {new}", _finish)]
