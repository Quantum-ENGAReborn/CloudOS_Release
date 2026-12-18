""".opa runtime - CloudOS apps written in Lua.

Each script runs in its own sandboxed Lua state (via lupa). Dangerous libraries are removed, and every
call into the script is time-boxed so a runaway loop cannot freeze the desktop.

Lua API (global `cloud`):
    cloud.print(...)                 write to the OPA console
    cloud.notify(title, text)        show a desktop notification
    cloud.window(title, w, h)        -> window  (win:label / button / input / checkbox / slider /
                                                  progress / image / space / show / close)
    cloud.timer(ms, fn, repeat)      -> timer   (timer:stop())
    cloud.fs.read / write / list / exists    files, restricted to the CloudOS drive
    cloud.sys.cpu / name / ip / time / os
    cloud.net.peers()                -> list of {id, name, ip}
    cloud.net.send(peer_id, text)
    cloud.open(path)                 open a file in its default CloudOS app
"""
import time
from pathlib import Path
from lupa import LuaRuntime, LuaError
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton, QLineEdit, QCheckBox, QSlider,
                             QProgressBar)
from . import theme
from .theme import USERDATA, OS_NAME

CALL_LIMIT_SECONDS = 3.0

# Runs first inside the fresh Lua state: installs the time guard and the colon-style `cloud` API,
# then strips everything dangerous. `host` is the table of Python callbacks.
PRELUDE = r'''
local host = ...
local sethook, clock, ostime, osdate = debug.sethook, os.clock, os.time, os.date
local limit = host.limit

local function guard(fn, ...)
  local deadline = clock() + limit
  sethook(function()
    if clock() > deadline then sethook(); error("script ran longer than " .. limit .. "s without returning", 0) end
  end, "", 50000)
  local res = table.pack(pcall(fn, ...))
  sethook()
  if not res[1] then error(res[2], 0) end
  return table.unpack(res, 2, res.n)
end
host.guard = guard

local Window = {}; Window.__index = Window
local Widget = {}; Widget.__index = Widget

function Widget:set(v) host.set(self.id, v) end
function Widget:get() return host.get(self.id) end

local function wrap(id) return setmetatable({id = id}, Widget) end

function Window:label(text)        return wrap(host.add(self.id, "label", tostring(text or ""))) end
function Window:button(text, fn)   return wrap(host.add(self.id, "button", tostring(text or ""), fn)) end
function Window:input(placeholder, fn) return wrap(host.add(self.id, "input", tostring(placeholder or ""), fn)) end
function Window:checkbox(text, fn) return wrap(host.add(self.id, "checkbox", tostring(text or ""), fn)) end
function Window:slider(min, max, value, fn) return wrap(host.add_slider(self.id, min or 0, max or 100, value or 0, fn)) end
function Window:progress(value)    local w = wrap(host.add(self.id, "progress", "")); if value then w:set(value) end; return w end
function Window:image(path)        return wrap(host.add(self.id, "image", tostring(path))) end
function Window:space(px)          host.space(self.id, px or 12) end
function Window:show()             host.show(self.id) end
function Window:close()            host.close(self.id) end

local Timer = {}; Timer.__index = Timer
function Timer:stop() host.stop_timer(self.id) end

cloud = {
  print  = function(...) local t = table.pack(...); for i = 1, t.n do t[i] = tostring(t[i]) end; host.print(table.concat(t, " ")) end,
  notify = function(title, text) host.notify(tostring(title or ""), tostring(text or "")) end,
  window = function(title, w, h) return setmetatable({id = host.window(tostring(title or "OPA App"), w or 360, h or 280)}, Window) end,
  timer  = function(ms, fn, rep) return setmetatable({id = host.timer(ms, fn, rep and true or false)}, Timer) end,
  open   = function(path) host.open(tostring(path)) end,
  fs  = { read = host.fs_read, write = host.fs_write, list = host.fs_list, exists = host.fs_exists },
  sys = { cpu = host.sys_cpu, name = host.sys_name, ip = host.sys_ip, time = host.sys_time, os = function() return host.os_name end },
  net = { peers = host.net_peers, send = host.net_send },
}
print = cloud.print
os = { time = ostime, clock = clock, date = osdate }

-- sandbox: no io, debug, package, require, file loaders
io, debug, package, require, dofile, loadfile, python = nil, nil, nil, nil, nil, nil, nil
'''


class OpaRuntime(QObject):
    output = pyqtSignal(str, str)      # text, level ("out" | "err" | "info")
    stopped = pyqtSignal()

    def __init__(self, ctx, path: str | Path, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.path = Path(path)
        self.windows: dict[int, "OpaWindow"] = {}
        self.widgets: dict[int, QWidget] = {}
        self.timers: dict[int, QTimer] = {}
        self._ids = 0
        self.running = False
        self.lua = None
        self.guard = None

    # ------------------------------------------------------------------ lifecycle
    def run(self) -> bool:
        try:
            src = self.path.read_text(encoding="utf-8")
        except Exception as e:
            self.output.emit(f"Cannot read {self.path.name}: {e}", "err")
            return False
        self.lua = LuaRuntime(unpack_returned_tuples=True, register_eval=False, register_builtins=False,
                              attribute_filter=self._no_attrs)
        self.output.emit(f"▶ Running {self.path.name}  ({self.lua.eval('_VERSION')})", "info")
        host = self.lua.table_from({
            "limit": CALL_LIMIT_SECONDS, "os_name": f"{OS_NAME}",
            "print": self._print, "notify": self._notify, "window": self._window, "add": self._add,
            "add_slider": self._add_slider, "set": self._set, "get": self._get, "space": self._space,
            "show": self._show, "close": self._close_window, "timer": self._timer, "stop_timer": self._stop_timer,
            "open": self._open, "fs_read": self._fs_read, "fs_write": self._fs_write, "fs_list": self._fs_list,
            "fs_exists": self._fs_exists, "sys_cpu": self._sys_cpu, "sys_name": self._sys_name,
            "sys_ip": self._sys_ip, "sys_time": self._sys_time, "net_peers": self._net_peers,
            "net_send": self._net_send,
        })
        try:
            self.lua.eval("function(code, h) return load(code, '=prelude')(h) end")(PRELUDE, host)
            self.guard = host["guard"]
            chunk = self.lua.eval("function(code, name) local f, e = load(code, name, 't'); if not f then error(e, 0) end; return f end")
            fn = chunk(src, "@" + self.path.name)
        except LuaError as e:
            self.output.emit(self._clean(e), "err")
            self.stop(announce=False)
            return False
        self.running = True
        ok = self._call(fn)
        return ok

    def stop(self, announce=True):
        for t in self.timers.values():
            t.stop()
            t.deleteLater()
        self.timers.clear()
        for w in list(self.windows.values()):
            w.close_from_script()
        self.windows.clear()
        self.widgets.clear()
        was = self.running
        self.running = False
        self.lua = None
        self.guard = None
        if was and announce:
            self.output.emit("■ Stopped", "info")
        self.stopped.emit()

    @staticmethod
    def _no_attrs(obj, attr_name, is_setting):
        raise AttributeError("access to Python attributes is not allowed in .opa scripts")

    @staticmethod
    def _clean(e) -> str:
        return str(e).replace("error:", "").strip()

    def _call(self, fn, *args):
        """Call a Lua function through the time guard; show errors in the console."""
        if not self.lua or not self.guard:
            return False
        try:
            self.guard(fn, *args)
            return True
        except (LuaError, Exception) as e:
            self.output.emit("✖ " + self._clean(e), "err")
            return False

    # ------------------------------------------------------------------ host callbacks (called from Lua)
    def _next(self):
        self._ids += 1
        return self._ids

    def _print(self, text):
        self.output.emit(str(text), "out")

    def _notify(self, title, text):
        d = getattr(self.ctx, "desktop", None)
        if d:
            d.toast(title, text, "opa")
        self.output.emit(f"[notify] {title}: {text}", "info")

    def _window(self, title, w, h):
        wid = self._next()
        win = OpaWindow(self, title, int(w), int(h))
        self.windows[wid] = win
        return wid

    def _add(self, wid, kind, text, cb=None):
        win = self.windows.get(wid)
        if not win:
            return 0
        w = win.add(kind, text)
        i = self._next()
        self.widgets[i] = w
        if cb is not None:
            if kind == "button":
                w.clicked.connect(lambda _=False: self._call(cb))
            elif kind == "input":
                w.returnPressed.connect(lambda: self._call(cb, w.text()))
            elif kind == "checkbox":
                w.toggled.connect(lambda v: self._call(cb, bool(v)))
        return i

    def _add_slider(self, wid, mn, mx, val, cb=None):
        win = self.windows.get(wid)
        if not win:
            return 0
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(int(mn), int(mx))
        s.setValue(int(val))
        win.layout.addWidget(s)
        i = self._next()
        self.widgets[i] = s
        if cb is not None:
            s.valueChanged.connect(lambda v: self._call(cb, int(v)))
        return i

    def _set(self, i, v):
        w = self.widgets.get(i)
        if isinstance(w, QLabel):
            w.setText(str(v))
        elif isinstance(w, QLineEdit):
            w.setText(str(v))
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, QSlider):
            w.setValue(int(v))
        elif isinstance(w, QProgressBar):
            w.setValue(int(float(v)))
        elif isinstance(w, QPushButton):
            w.setText(str(v))

    def _get(self, i):
        w = self.widgets.get(i)
        if isinstance(w, QLineEdit):
            return w.text()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, (QSlider, QProgressBar)):
            return w.value()
        if isinstance(w, (QLabel, QPushButton)):
            return w.text()
        return None

    def _space(self, wid, px):
        win = self.windows.get(wid)
        if win:
            win.layout.addSpacing(int(px))

    def _show(self, wid):
        win = self.windows.get(wid)
        if win:
            win.present()

    def _close_window(self, wid):
        win = self.windows.pop(wid, None)
        if win:
            win.close_from_script()

    def _timer(self, ms, fn, repeat):
        i = self._next()
        t = QTimer(self)
        t.setInterval(max(16, int(ms)))
        t.setSingleShot(not repeat)
        t.timeout.connect(lambda: self._call(fn))
        t.start()
        self.timers[i] = t
        return i

    def _stop_timer(self, i):
        t = self.timers.pop(i, None)
        if t:
            t.stop()

    def _open(self, path):
        d = getattr(self.ctx, "desktop", None)
        p = self._safe(path)
        if d and p:
            d.open_path(str(p))

    # --- sandboxed filesystem: only inside the CloudOS drive
    def _safe(self, rel) -> Path | None:
        try:
            p = (USERDATA / str(rel).lstrip("/")).resolve()
            p.relative_to(USERDATA.resolve())
            return p
        except Exception:
            return None

    def _fs_read(self, rel):
        p = self._safe(rel)
        try:
            return p.read_text(encoding="utf-8") if p and p.is_file() else None
        except Exception:
            return None

    def _fs_write(self, rel, text):
        p = self._safe(rel)
        if not p or p.name == "system.json":
            return False
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(text), encoding="utf-8")
            return True
        except Exception:
            return False

    def _fs_list(self, rel=""):
        p = self._safe(rel or "")
        names = sorted(x.name + ("/" if x.is_dir() else "") for x in p.iterdir() if not x.name.startswith(".")) if p and p.is_dir() else []
        return self.lua.table_from(names)

    def _fs_exists(self, rel):
        p = self._safe(rel)
        return bool(p and p.exists())

    # --- system info
    def _sys_cpu(self):
        return self.ctx.cfg["cpu"]["name"] or "Unknown CPU"

    def _sys_name(self):
        return self.ctx.cfg["username"]

    def _sys_ip(self):
        return self.ctx.net.ip

    def _sys_time(self):
        return time.strftime("%H:%M:%S")

    def _net_peers(self):
        rows = [self.lua.table_from({"id": p["id"], "name": p["name"], "ip": p["ip"]}) for p in self.ctx.net.peers.values()]
        return self.lua.table_from(rows)

    def _net_send(self, pid, text):
        return bool(self.ctx.net.send_text(str(pid), str(text)))


class OpaWindow:
    """A window created by a script. Hosted in the desktop's window manager."""

    def __init__(self, rt: OpaRuntime, title, w, h):
        self.rt = rt
        self.title = title
        self.size = (max(200, w), max(120, h))
        self.body = QWidget()
        self.body.setStyleSheet(".QWidget{background:white;}")
        self.layout = QVBoxLayout(self.body)
        self.layout.setContentsMargins(24, 22, 24, 22)
        self.layout.setSpacing(10)
        self.osw = None
        self._closing = False

    def add(self, kind, text):
        if kind == "label":
            w = QLabel(text)
            w.setWordWrap(True)
            w.setFont(theme.font(12))
        elif kind == "button":
            w = QPushButton(text)
            w.setProperty("primary", True)
            w.setMinimumHeight(38)
            w.setCursor(Qt.CursorShape.PointingHandCursor)
        elif kind == "input":
            w = QLineEdit()
            w.setPlaceholderText(text)
        elif kind == "checkbox":
            w = QCheckBox(text)
        elif kind == "progress":
            w = QProgressBar()
            w.setRange(0, 100)
        elif kind == "image":
            w = QLabel()
            pm = QPixmap(str(self.rt._safe(text) or text))
            if not pm.isNull():
                w.setPixmap(pm.scaledToWidth(max(80, self.size[0] - 60), Qt.TransformationMode.SmoothTransformation))
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            w = QLabel(text)
        self.layout.addWidget(w)
        return w

    def present(self):
        if self.osw is not None:
            return
        self.layout.addStretch(1)
        self.osw = self.rt.ctx.open_window(self.body, self.title, self.size, icon="opa", on_close=self._closed_by_user)

    def _closed_by_user(self):
        if self._closing:
            return
        self._closing = True
        for k, v in list(self.rt.windows.items()):
            if v is self:
                self.rt.windows.pop(k)

    def close_from_script(self):
        self._closing = True
        if self.osw is not None:
            self.osw.close_window()
            self.osw = None
