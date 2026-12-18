"""Battery and Wi-Fi status for the taskbar tray. Everything is best-effort and never raises."""
import os
import subprocess
import sys
import threading
import time

_WIN = sys.platform.startswith("win")
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def battery():
    """-> (percent 0-100, charging) or None when this computer has no battery."""
    try:
        if _WIN:
            import ctypes

            class SPS(ctypes.Structure):
                _fields_ = [("AC", ctypes.c_ubyte), ("Flag", ctypes.c_ubyte), ("Pct", ctypes.c_ubyte),
                            ("Saver", ctypes.c_ubyte), ("Life", ctypes.c_ulong), ("Full", ctypes.c_ulong)]
            s = SPS()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
                return None
            if s.Flag == 128 or s.Pct == 255:          # no battery / unknown
                return None
            return int(s.Pct), bool(s.AC == 1 and (s.Flag & 8 or s.Pct < 100))
        base = "/sys/class/power_supply"
        for n in sorted(os.listdir(base)):
            p = os.path.join(base, n)
            if open(os.path.join(p, "type")).read().strip() == "Battery":
                pct = int(open(os.path.join(p, "capacity")).read())
                st = open(os.path.join(p, "status")).read().strip()
                return pct, st in ("Charging", "Full")
    except Exception:
        pass
    return None


def _wifi_now():
    """-> dict(kind='wifi'|'wired'|'offline', ssid, signal 0-100)."""
    try:
        if _WIN:
            out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                                 timeout=4, creationflags=_NOWIN).stdout
            info = {}
            for line in out.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    info[k.strip().lower()] = v.strip()
            if info.get("state", "").lower() == "connected":
                sig = int(info.get("signal", "0").strip("% ") or 0)
                return {"kind": "wifi", "ssid": info.get("ssid", ""), "signal": sig}
        else:
            for line in open("/proc/net/wireless").read().splitlines()[2:]:
                parts = line.split()
                if parts:
                    q = float(parts[2].strip("."))
                    return {"kind": "wifi", "ssid": parts[0].rstrip(":"), "signal": int(min(100, q / 70 * 100))}
    except Exception:
        pass
    try:
        from PyQt6.QtNetwork import QNetworkInterface
        for i in QNetworkInterface.allInterfaces():
            f = i.flags()
            if (f & QNetworkInterface.InterfaceFlag.IsUp) and (f & QNetworkInterface.InterfaceFlag.IsRunning) \
                    and not (f & QNetworkInterface.InterfaceFlag.IsLoopBack) and i.addressEntries():
                return {"kind": "wired", "ssid": i.humanReadableName(), "signal": 100}
    except Exception:
        pass
    return {"kind": "offline", "ssid": "", "signal": 0}


class Status:
    """Cached battery/Wi-Fi; refresh() is cheap and runs the slow Wi-Fi query on a worker thread."""

    def __init__(self):
        self.battery = battery()
        self.wifi = {"kind": "offline", "ssid": "", "signal": 0}
        self._busy = False
        self._last = 0.0

    def refresh(self):
        self.battery = battery()
        if self._busy or time.time() - self._last < 8:
            return
        self._busy = True

        def work():
            try:
                self.wifi = _wifi_now()
            finally:
                self._last = time.time()
                self._busy = False
        threading.Thread(target=work, daemon=True).start()
