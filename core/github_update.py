"""Online updates from GitHub.

remote_version()  reads OS_VERSION from core/theme.py in the configured repository (theme.GITHUB_REPO / GITHUB_BRANCH).
install()         downloads every .py file of theme.UPDATE_FOLDERS, syntax-checks them, backs up the current files to
                  userdata/backups/ and swaps the new ones in. If anything fails the old files are put back.
Updater (QObject) runs both in a background thread and reports through signals; CloudOS then restarts, and the normal
update screen (STARTUP_VERSION != OS_VERSION) shows the changelog.

Only https hosts on ALLOWED_HOSTS are contacted, only files named like  name.py  inside UPDATE_FOLDERS are written,
and nothing is deleted. You are trusting the repository you point GITHUB_REPO at: its code runs on this computer.
"""
import json
import os
import re
import shutil
import threading
import time
import urllib.request
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal
from . import theme

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
ALLOWED_HOSTS = ("api.github.com", "raw.githubusercontent.com")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NAME_RE = re.compile(r"^[A-Za-z0-9_]+\.py$")
FOLDER_RE = re.compile(r"^[A-Za-z0-9_]+$")
MAX_FILE = 2_000_000
REQUIRED = ("theme.py", "updater.py", "github_update.py")     # a core without these is refused
KEEP_BACKUPS = 3


class UpdateError(Exception):
    pass


def configured():
    repo = str(theme.GITHUB_REPO)
    return bool(REPO_RE.match(repo)) and not repo.upper().startswith("YOUR-")


def _get(url, timeout=10.0):
    host = url.split("/")[2] if url.startswith(("http://", "https://")) else ""
    if host not in ALLOWED_HOSTS or not (url.startswith("https://") or host.startswith(("127.", "localhost"))):
        raise UpdateError(f"refusing to contact {host or url}")
    req = urllib.request.Request(url, headers={"User-Agent": "CloudOS-updater", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise UpdateError("file too large")
    return data


def _raw_url(path):
    return f"{RAW}/{theme.GITHUB_REPO}/{theme.GITHUB_BRANCH}/{path}"


def remote_version(timeout=6.0):
    if not configured():
        return None
    try:
        text = _get(_raw_url("core/theme.py"), timeout).decode("utf-8", "replace")
        m = re.search(r'(?m)^OS_VERSION\s*=\s*["\']([^"\']+)["\']', text)
        return m.group(1) if m else None
    except Exception:
        return None


def _list_folder(folder):
    url = f"{API}/repos/{theme.GITHUB_REPO}/contents/{folder}?ref={theme.GITHUB_BRANCH}"
    items = json.loads(_get(url).decode("utf-8"))
    if not isinstance(items, list):
        raise UpdateError(f"{folder}/ is not a folder in the repository")
    out = []
    for it in items:
        if it.get("type") == "file" and NAME_RE.match(it.get("name", "")):
            out.append(it["name"])
    return out


def install(root=ROOT, progress=None):
    """Download + swap in the new files. Returns the list of replaced file names. Raises UpdateError."""
    say = progress or (lambda s: None)
    root = Path(root)
    staged = {}                                   # (folder, name) -> bytes
    for folder in theme.UPDATE_FOLDERS:
        if not FOLDER_RE.match(folder):
            raise UpdateError(f"bad folder name {folder!r}")
        say(f"Looking at {folder}/")
        names = _list_folder(folder)
        if not names:
            raise UpdateError(f"no .py files found in {folder}/")
        for i, n in enumerate(names, 1):
            say(f"Downloading {folder}/{n}  ({i}/{len(names)})")
            data = _get(_raw_url(f"{folder}/{n}"))
            try:
                compile(data, f"{folder}/{n}", "exec")         # syntax check only; nothing is executed
            except SyntaxError as e:
                raise UpdateError(f"{folder}/{n} has a syntax error (line {e.lineno}); update cancelled")
            staged[(folder, n)] = data
    have = {n for (f, n) in staged if f == "core"}
    missing = [r for r in REQUIRED if "core" in theme.UPDATE_FOLDERS and r not in have]
    if missing:
        raise UpdateError("the downloaded core is incomplete (missing " + ", ".join(missing) + ")")

    say("Backing up the current files")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = root / "userdata" / "backups" / f"v{theme.OS_VERSION}-{stamp}"
    done, tmp_files = [], []
    try:
        for (folder, n), data in staged.items():
            dest = root / folder / n
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                (bdir / folder).mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, bdir / folder / n)
        say("Installing")
        for (folder, n), data in staged.items():
            dest = root / folder / n
            tmp = dest.with_name(n + ".new")
            tmp.write_bytes(data)
            tmp_files.append(tmp)
            os.replace(tmp, dest)
            done.append((folder, n))
    except Exception as e:
        for folder, n in done:                       # roll back
            b = bdir / folder / n
            try:
                if b.exists():
                    shutil.copy2(b, root / folder / n)
            except Exception:
                pass
        for t in tmp_files:
            try:
                t.unlink()
            except Exception:
                pass
        raise UpdateError(f"could not install ({e}); your old files were restored")
    # keep only the newest backups
    try:
        base = root / "userdata" / "backups"
        for old in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime)[:-KEEP_BACKUPS]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass
    for folder, n in staged:                          # stale bytecode must not outlive the new source
        pyc = root / folder / "__pycache__"
        shutil.rmtree(pyc, ignore_errors=True)
    return [f"{f}/{n}" for f, n in staged]


class Updater(QObject):
    """Background check/install. Signals fire on the GUI thread."""
    status = pyqtSignal(str)          # progress text
    up_to_date = pyqtSignal(str)      # current version
    installed = pyqtSignal(str)       # new version, restart needed
    failed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.busy = False
        self.installed_version = None

    def check(self, auto_install=True):
        if self.busy:
            return
        if not configured():
            self.failed.emit("Set GITHUB_REPO in core/theme.py to your repository (owner/name) to enable online updates.")
            return
        self.busy = True
        threading.Thread(target=self._work, args=(auto_install,), daemon=True).start()

    def _work(self, auto_install):
        from .updater import parse
        try:
            self.status.emit("Checking for updates…")
            new = remote_version()
            if new is None:
                raise UpdateError("Couldn't reach GitHub (offline, or the repository/branch wasn't found).")
            have = self.installed_version or theme.OS_VERSION
            if parse(new) <= parse(have):
                self.up_to_date.emit(theme.OS_VERSION)
                return
            if not auto_install:
                self.status.emit(f"Version {new} is available")
                return
            install(progress=self.status.emit)
            self.installed_version = new
            self.installed.emit(new)
        except Exception as e:
            self.failed.emit(str(e) or e.__class__.__name__)
        finally:
            self.busy = False


_u = None


def updater():
    global _u
    if _u is None:
        _u = Updater()
    return _u
