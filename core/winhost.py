"""Windows-only helpers for running real Windows programs inside CloudOS windows (ctypes, no extra packages).

Programs run as normal native processes, so they use the GPU exactly like they do on the desktop. We ask Windows to
prefer the high-performance GPU for them (Settings > System > Display > Graphics keeps the same per-app list) and
re-parent their main window into a CloudOS window.
Every function is safe to import and call on other systems; they just report that Windows is required.
"""
import os
import subprocess
import sys

IS_WIN = sys.platform.startswith("win")

if IS_WIN:
    import ctypes
    from ctypes import wintypes as wt
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    HWND = ctypes.c_void_p
    LRESULT_PTR = ctypes.c_ssize_t
    _get = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
    _set = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
    _get.restype = LRESULT_PTR
    _get.argtypes = [HWND, ctypes.c_int]
    _set.restype = LRESULT_PTR
    _set.argtypes = [HWND, ctypes.c_int, LRESULT_PTR]
    user32.SetParent.argtypes = [HWND, HWND]
    user32.SetParent.restype = HWND
    user32.IsWindow.argtypes = [HWND]
    user32.IsWindowVisible.argtypes = [HWND]
    user32.GetWindow.argtypes = [HWND, wt.UINT]
    user32.GetWindow.restype = HWND
    user32.GetWindowTextLengthW.argtypes = [HWND]
    user32.GetWindowTextW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetClassNameW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
    user32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.MoveWindow.argtypes = [HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.BOOL]
    user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
    user32.PostMessageW.argtypes = [HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
    user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
    user32.SetFocus.argtypes = [HWND]
    user32.PrintWindow.argtypes = [HWND, wt.HDC, wt.UINT]
    user32.GetDC.argtypes = [HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [HWND, wt.HDC]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    for _n, _res, _args in (("CreateCompatibleDC", ctypes.c_void_p, [ctypes.c_void_p]),
                            ("CreateCompatibleBitmap", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]),
                            ("SelectObject", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]),
                            ("DeleteObject", wt.BOOL, [ctypes.c_void_p]), ("DeleteDC", wt.BOOL, [ctypes.c_void_p]),
                            ("GetDIBits", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT,
                                                         ctypes.c_void_p, ctypes.c_void_p, wt.UINT])):
        getattr(gdi32, _n).restype, getattr(gdi32, _n).argtypes = _res, _args
    kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CHILD, WS_VISIBLE, WS_POPUP = 0x40000000, 0x10000000, 0x80000000
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00020000, 0x00010000
WS_CLIPSIBLINGS, WS_CLIPCHILDREN = 0x04000000, 0x02000000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
WS_EX_WINDOWEDGE, WS_EX_CLIENTEDGE, WS_EX_DLGMODALFRAME = 0x100, 0x200, 0x1
SWP_NOZORDER, SWP_FRAMECHANGED, SWP_SHOWWINDOW, SWP_NOACTIVATE = 0x4, 0x20, 0x40, 0x10
SW_HIDE, SW_SHOW = 0, 5
WM_CLOSE = 0x10
GW_OWNER = 4
PROCESS_QUERY, PROCESS_TERMINATE = 0x1000, 0x1


def available():
    return IS_WIN


# ------------------------------------------------------------------------------------------------ processes
def child_pids(root_pid):
    """root_pid plus every process started (directly or not) by it."""
    if not IS_WIN:
        return {root_pid}

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t),
                    ("mid", wt.DWORD), ("thr", wt.DWORD), ("ppid", wt.DWORD), ("pri", wt.LONG), ("fl", wt.DWORD),
                    ("exe", wt.WCHAR * 260)]
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    kids = {}
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            kids.setdefault(e.ppid, []).append(e.pid)
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(snap)
    out, todo = {root_pid}, [root_pid]
    while todo:
        for c in kids.get(todo.pop(), []):
            if c not in out:
                out.add(c)
                todo.append(c)
    return out


def pid_alive(pid):
    if not IS_WIN:
        return False
    h = kernel32.OpenProcess(PROCESS_QUERY, False, pid)
    if not h:
        return False
    try:
        code = wt.DWORD()
        return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        kernel32.CloseHandle(h)


def terminate(pid):
    if IS_WIN:
        h = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if h:
            kernel32.TerminateProcess(h, 1)
            kernel32.CloseHandle(h)


def set_gpu_preference(exe, high=True):
    """Per-app GPU choice Windows itself uses (Settings > Display > Graphics): 2 = high performance (the discrete GPU
    when there is one), 0 = let Windows decide. Takes effect the next time the program starts."""
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences") as k:
            winreg.SetValueEx(k, os.path.abspath(exe), 0, winreg.REG_SZ, "GpuPreference=2;" if high else "GpuPreference=0;")
        return True
    except Exception:
        return False


def launch(path, args=None):
    """Start `path` as a normal process. Returns subprocess.Popen. Raises OSError (e.g. WinError 740 = needs admin)."""
    cmd = [path] + list(args or [])
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(cmd, cwd=os.path.dirname(os.path.abspath(path)) or None, close_fds=True, creationflags=flags)


# ------------------------------------------------------------------------------------------------ windows
def _text(fn, hwnd, n=256):
    buf = ctypes.create_unicode_buffer(n)
    fn(hwnd, buf, n)
    return buf.value


def title(hwnd):
    if not IS_WIN:
        return ""
    n = user32.GetWindowTextLengthW(hwnd)
    return _text(user32.GetWindowTextW, hwnd, n + 2) if n else ""


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_window(hwnd):
    return bool(IS_WIN and hwnd and user32.IsWindow(hwnd))


def top_windows(include_owned=False):
    """Visible titled top-level windows: [(hwnd, pid, title, class_name, has_caption)]. Owned windows (dialogs) are
    only listed with include_owned; tool windows only when they have a title bar."""
    out = []
    if not IS_WIN:
        return out
    CB = ctypes.WINFUNCTYPE(wt.BOOL, HWND, wt.LPARAM)

    def cb(h, _):
        try:
            if user32.IsWindowVisible(h) and (include_owned or not user32.GetWindow(h, GW_OWNER)):
                ex = _get(h, GWL_EXSTYLE)
                st = _get(h, GWL_STYLE)
                if not ex & WS_EX_TOOLWINDOW or (st & WS_CAPTION) == WS_CAPTION:
                    t = title(h)
                    if t:
                        out.append((h, window_pid(h), t, _text(user32.GetClassNameW, h), bool(st & WS_CAPTION)))
        except Exception:
            pass
        return True
    user32.EnumWindows(CB(cb), 0)
    return out


def embed(hwnd, parent_hwnd, w, h):
    """Strip the title bar/border of `hwnd`, make it a child of `parent_hwnd` filling w x h. Returns the saved
    (style, exstyle) for restore(), or None if Windows refused."""
    try:
        try:
            user32.SetThreadDpiHostingBehavior(2)       # DPI_HOSTING_BEHAVIOR_MIXED: allow apps with another DPI mode
        except Exception:
            pass
        st, ex = _get(hwnd, GWL_STYLE), _get(hwnd, GWL_EXSTYLE)
        new = (st & ~(WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_POPUP)) | \
              WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS | WS_CLIPCHILDREN
        _set(hwnd, GWL_STYLE, new)
        _set(hwnd, GWL_EXSTYLE, ex & ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME))
        if not user32.SetParent(hwnd, parent_hwnd) and ctypes.get_last_error():
            _set(hwnd, GWL_STYLE, st)
            _set(hwnd, GWL_EXSTYLE, ex)
            return None
        user32.SetWindowPos(hwnd, None, 0, 0, w, h, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW | SWP_NOACTIVATE)
        return st, ex
    except Exception:
        return None


def restore(hwnd, saved):
    """Give the window its frame back and detach it (used when its CloudOS window closes)."""
    try:
        user32.ShowWindow(hwnd, SW_HIDE)
        user32.SetParent(hwnd, None)
        if saved:
            _set(hwnd, GWL_STYLE, saved[0])
            _set(hwnd, GWL_EXSTYLE, saved[1])
        user32.SetWindowPos(hwnd, None, 120, 120, 900, 600, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
    except Exception:
        pass


GWL_HWNDPARENT = -8


def track_prepare(hwnd, owner_hwnd, strip_frame=True):
    """For programs that refuse to be re-parented: keep them as separate windows, but owned by CloudOS (so they stay
    above it and hide with it) and, where Windows allows, without their title bar. CloudOS then moves them over its
    own window. Returns the saved (style, exstyle)."""
    try:
        st, ex = _get(hwnd, GWL_STYLE), _get(hwnd, GWL_EXSTYLE)
        if strip_frame:
            _set(hwnd, GWL_STYLE, st & ~(WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX))
            _set(hwnd, GWL_EXSTYLE, (ex & ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME)) | WS_EX_TOOLWINDOW)
        _set(hwnd, GWL_HWNDPARENT, owner_hwnd)
        return st, ex
    except Exception:
        return None


def place(hwnd, x, y, w, h, frame=False):
    """Put a tracked top-level window at screen position x, y (physical pixels)."""
    if is_window(hwnd):
        flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW | (SWP_FRAMECHANGED if frame else 0)
        user32.SetWindowPos(hwnd, None, int(x), int(y), max(1, int(w)), max(1, int(h)), flags)


def untrack(hwnd, saved):
    try:
        _set(hwnd, GWL_HWNDPARENT, 0)
        if saved:
            _set(hwnd, GWL_STYLE, saved[0])
            _set(hwnd, GWL_EXSTYLE, saved[1])
        user32.SetWindowPos(hwnd, None, 120, 120, 900, 600, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
    except Exception:
        pass


def size_of(hwnd):
    r = wt.RECT()
    if IS_WIN and user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return r.right - r.left, r.bottom - r.top
    return 900, 600


def resize(hwnd, w, h):
    if is_window(hwnd):
        user32.MoveWindow(hwnd, 0, 0, max(1, w), max(1, h), True)


def show(hwnd, on):
    if is_window(hwnd):
        user32.ShowWindow(hwnd, SW_SHOW if on else SW_HIDE)


def close(hwnd):
    if is_window(hwnd):
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def focus(hwnd):
    """Move keyboard focus into the embedded program (needs the input queues attached across processes)."""
    if not is_window(hwnd):
        return
    try:
        me = kernel32.GetCurrentThreadId()
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        user32.AttachThreadInput(me, tid, True)
        user32.SetFocus(hwnd)
        user32.AttachThreadInput(me, tid, False)
    except Exception:
        pass


def snapshot(hwnd):
    """Pixels of the window as a QImage (used to keep showing the program while a CloudOS window covers it)."""
    if not is_window(hwnd):
        return None
    try:
        from PyQt6.QtGui import QImage
        r = wt.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if w < 2 or h < 2:
            return None
        hdc = user32.GetDC(None)   # screen DC
        mdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        old = gdi32.SelectObject(mdc, bmp)
        user32.PrintWindow(hwnd, mdc, 0x2)                       # PW_RENDERFULLCONTENT (also GPU-drawn content)

        class BMI(ctypes.Structure):
            _fields_ = [("sz", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("pl", wt.WORD), ("bc", wt.WORD),
                        ("comp", wt.DWORD), ("si", wt.DWORD), ("x", wt.LONG), ("y", wt.LONG), ("u", wt.DWORD),
                        ("i", wt.DWORD)]
        bi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(None, hdc)
        return QImage(buf.raw, w, h, w * 4, QImage.Format.Format_RGB32).copy()
    except Exception:
        return None


def start_menu_apps():
    """[(name, exe path)] from Start Menu shortcuts (resolved with PowerShell; takes a second or two)."""
    if not IS_WIN:
        return []
    ps = ("$s=New-Object -ComObject WScript.Shell;"
          "$d=@([Environment]::GetFolderPath('CommonPrograms'),[Environment]::GetFolderPath('Programs'));"
          "Get-ChildItem $d -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {"
          "$t=$s.CreateShortcut($_.FullName).TargetPath; if($t -like '*.exe'){ $_.BaseName + '|' + $t } }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                             text=True, timeout=40, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:
        return []
    seen, res = set(), []
    for line in out.splitlines():
        if "|" in line:
            n, p = line.split("|", 1)
            n, p = n.strip(), p.strip()
            low = p.lower()
            if n and low not in seen and os.path.exists(p) and "uninstall" not in n.lower() and "uninst" not in low:
                seen.add(low)
                res.append((n, p))
    return sorted(res, key=lambda x: x[0].lower())
