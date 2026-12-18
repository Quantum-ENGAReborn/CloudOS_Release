"""Browser: tabs, address/search bar, downloads, fullscreen video. Built on QtWebEngine (Chromium)."""
import re
from pathlib import Path
from urllib.parse import quote_plus
from PyQt6.QtGui import QColor
from PyQt6.QtCore import Qt, QUrl, QTimer
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineDownloadRequest
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QTabBar, QProgressBar,
                             QStackedWidget, QMenu)
from core import theme
from core.inapp import QMenu, message, confirm, get_text, QFileDialog   # in-window UI instead of OS dialogs
from core.theme import USERDATA, MUTED, LINE

HOME = "cloudos://home"
SEARCH = "https://duckduckgo.com/?q={}"

HOME_HTML = """<!doctype html><html><head><meta charset=utf-8><style>
body{margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;
font-family:Inter,'Segoe UI',sans-serif;background:linear-gradient(135deg,#eaf1ff,#f6f0ff);color:#012652}
h1{font-size:44px;margin:0 0 6px;letter-spacing:-1px}p{color:#6b7a90;margin:0 0 28px}
form{width:min(560px,86vw)}input{width:100%;box-sizing:border-box;font-size:17px;padding:16px 22px;border:1px solid #d8e1f0;
border-radius:30px;outline:none;box-shadow:0 6px 24px rgba(1,38,82,.08)}input:focus{border-color:#2f6bff}
.q{display:flex;gap:14px;margin-top:30px;flex-wrap:wrap;justify-content:center}
.q a{background:white;border-radius:16px;padding:14px 20px;text-decoration:none;color:#012652;font-weight:600;
box-shadow:0 2px 10px rgba(1,38,82,.07)}.q a:hover{background:#2f6bff;color:white}
</style></head><body><h1>CloudOS</h1><p>Search the web or type an address</p>
<form onsubmit="var v=this.q.value.trim();if(v){location.href=/^[\\w-]+(\\.[\\w-]+)+(\\/.*)?$/.test(v)?'https://'+v:'https://duckduckgo.com/?q='+encodeURIComponent(v)}return false">
<input name=q autofocus placeholder="Search DuckDuckGo or enter a URL"></form>
<div class=q><a href="https://www.youtube.com">YouTube</a><a href="https://en.wikipedia.org">Wikipedia</a>
<a href="https://news.ycombinator.com">Hacker News</a><a href="https://archive.org">Archive</a></div></body></html>"""


def to_url(text: str) -> QUrl:
    t = text.strip()
    if not t:
        return QUrl(HOME)
    if t.startswith(("http://", "https://", "file://", "about:", "cloudos://", "data:")):
        return QUrl(t)
    if " " not in t and re.match(r"^(localhost|[\w-]+(\.[\w-]+)+|\d{1,3}(\.\d{1,3}){3})(:\d+)?(/.*)?$", t):
        return QUrl("https://" + t if "." in t and not t.startswith("localhost") else "http://" + t)
    return QUrl(SEARCH.format(quote_plus(t)))


_PROFILE = None


def shared_profile() -> QWebEngineProfile:
    """One persistent profile (cookies, cache, logins) shared by every Browser window."""
    global _PROFILE
    if _PROFILE is None:
        from PyQt6.QtWidgets import QApplication
        _PROFILE = QWebEngineProfile("cloudos", QApplication.instance())
        store = USERDATA / ".browser"
        store.mkdir(parents=True, exist_ok=True)
        _PROFILE.setPersistentStoragePath(str(store))
        _PROFILE.setCachePath(str(store / "cache"))
        _PROFILE.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
    return _PROFILE


class Page(QWebEnginePage):
    def __init__(self, profile, tab):
        super().__init__(profile, tab)
        self.tab = tab
        self.fullScreenRequested.connect(lambda r: (r.accept(), tab.browser.set_fullscreen(r.toggleOn())))
        self.featurePermissionRequested.connect(self._perm) if hasattr(self, "featurePermissionRequested") else None

        self.authenticationRequired.connect(self._auth)
        self.proxyAuthenticationRequired.connect(lambda *a: None)
        if hasattr(self, "certificateError"):
            self.certificateError.connect(lambda err: err.rejectCertificate())

    # JavaScript dialogs and file pickers are drawn inside CloudOS, never as OS windows
    def javaScriptAlert(self, origin, msg):
        message(self.tab, origin.host() or "This page says", msg)

    def javaScriptConfirm(self, origin, msg):
        return confirm(self.tab, origin.host() or "This page asks", msg, "OK", "Cancel")

    def javaScriptPrompt(self, origin, msg, default):
        text, ok = get_text(self.tab, origin.host() or "This page asks", msg, default)
        return ok, text

    def chooseFiles(self, mode, old, mimes):
        M = QWebEnginePage.FileSelectionMode
        if mode == M.FileSelectOpenMultiple:
            return QFileDialog.getOpenFileNames(self.tab, "Choose files", str(USERDATA))[0]
        f = QFileDialog.getOpenFileName(self.tab, "Choose a file", str(USERDATA))[0]
        return [f] if f else []

    def _auth(self, url, auth):
        u, ok = get_text(self.tab, "Sign in", f"{url.host()} requires a username:")
        if not ok:
            return
        p, ok = get_text(self.tab, "Sign in", "Password:", password=True)
        if ok:
            auth.setUser(u)
            auth.setPassword(p)

    def _perm(self, origin, feature):
        # media playback needs no prompt; deny camera/mic/location by default
        self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser)

    def createWindow(self, kind):
        return self.tab.browser.new_tab(None, background=False).page()


class Tab(QWebEngineView):
    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.setPage(Page(browser.profile, self))
        s = self.settings()
        for a in (QWebEngineSettings.WebAttribute.PluginsEnabled, QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,
                  QWebEngineSettings.WebAttribute.JavascriptEnabled, QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled):
            s.setAttribute(a, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

    def load_home(self):
        html = HOME_HTML
        if theme.DARK:                      # the start page follows the light / dark theme
            for a, b in (("linear-gradient(135deg,#eaf1ff,#f6f0ff)", "linear-gradient(135deg,#121826,#1d1a33)"),
                         ("color:#012652}", "color:#E8EEF8}"), ("color:#6b7a90", "color:#93A1B8"),
                         ("border:1px solid #d8e1f0;", "border:1px solid #33425F;background:#1A2233;color:#E8EEF8;"),
                         (".q a{background:white;", ".q a{background:#1A2233;"), ("text-decoration:none;color:#012652", "text-decoration:none;color:#E8EEF8")):
                html = html.replace(a, b)
        self.page().setBackgroundColor(QColor(theme.pal.surface))
        self.setHtml(html, QUrl("about:blank"))

    def contextMenuEvent(self, e):
        req = self.lastContextMenuRequest()
        m = QMenu(self)
        A = QWebEnginePage.WebAction
        link = req.linkUrl() if req else QUrl()
        if link.isValid() and not link.isEmpty():
            m.addAction("Open link in new tab", lambda: self.browser.new_tab(link.toString(), background=True))
        if req and req.selectedText():
            m.addAction("Copy", lambda: self.triggerPageAction(A.Copy))
        if req and req.isContentEditable():
            m.addAction("Cut", lambda: self.triggerPageAction(A.Cut))
            m.addAction("Paste", lambda: self.triggerPageAction(A.Paste))
        if m.items:
            m.addSeparator()
        m.addAction("Back", self.back).setEnabled(self.history().canGoBack())
        m.addAction("Forward", self.forward).setEnabled(self.history().canGoForward())
        m.addAction("Reload", self.reload)
        m.addSeparator()
        m.addAction("Select all", lambda: self.triggerPageAction(A.SelectAll))
        m.exec(e.globalPos())


class BrowserApp(QWidget):
    def __init__(self, ctx, url=None):
        super().__init__()
        self.ctx = ctx
        self.window_title = "Browser"
        self.profile = shared_profile()
        self.profile.downloadRequested.connect(self._download)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.chrome = QWidget()
        cv = QVBoxLayout(self.chrome)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        self.tabs = QTabBar()
        self.tabs.setTabsClosable(False)
        self.tabs.setMovable(True)
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setStyleSheet(f"""
            QTabBar::tab{{background:transparent;padding:8px 14px;margin:6px 2px 0 2px;border-radius:10px;min-width:110px;max-width:200px;color:{MUTED};}}
            QTabBar::tab:selected{{background:{theme.SURFACE_2};color:{theme.INK};font-weight:600;}}
            QTabBar::tab:hover:!selected{{background:#F0F4FA;}}
            QTabBar::close-button{{subcontrol-position:right;}}""")
        row = QHBoxLayout()
        row.setContentsMargins(10, 0, 10, 0)
        row.addWidget(self.tabs, 1)
        plus = QPushButton("＋")
        plus.setProperty("flat", True)
        plus.setFixedWidth(34)
        plus.clicked.connect(lambda: self.new_tab(None))
        row.addWidget(plus)
        cv.addLayout(row)
        bar = QHBoxLayout()
        bar.setContentsMargins(10, 4, 10, 8)
        bar.setSpacing(4)
        self.b_back, self.b_fwd, self.b_reload, self.b_home = QPushButton("←"), QPushButton("→"), QPushButton("⟳"), QPushButton("⌂")
        for b in (self.b_back, self.b_fwd, self.b_reload, self.b_home):
            b.setProperty("flat", True)
            b.setFixedWidth(36)
            bar.addWidget(b)
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("Search or enter address")
        self.addr.setStyleSheet("QLineEdit{border-radius:18px;padding:8px 16px;background:#F4F7FB;}QLineEdit:focus{background:white;}")
        bar.addWidget(self.addr, 1)
        self.b_menu = QPushButton("⋯")
        self.b_menu.setProperty("flat", True)
        self.b_menu.setFixedWidth(36)
        bar.addWidget(self.b_menu)
        cv.addLayout(bar)
        self.prog = QProgressBar()
        self.prog.setFixedHeight(3)
        self.prog.setTextVisible(False)
        self.prog.setStyleSheet(f"QProgressBar{{background:transparent;border:none;height:3px;}}QProgressBar::chunk{{background:{ctx.cfg['accent']};border-radius:0;}}")
        cv.addWidget(self.prog)
        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{LINE};")
        cv.addWidget(sep)
        v.addWidget(self.chrome)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)

        self.tabs.currentChanged.connect(self._switch)
        self.tabs.tabMoved.connect(self._moved)
        self.addr.returnPressed.connect(lambda: self.navigate(self.addr.text()))
        self.b_back.clicked.connect(lambda: self.cur() and self.cur().back())
        self.b_fwd.clicked.connect(lambda: self.cur() and self.cur().forward())
        self.b_reload.clicked.connect(self._reload)
        self.b_home.clicked.connect(lambda: self.cur() and self.cur().load_home())
        self.b_menu.clicked.connect(self._menu)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=lambda: self.new_tab(None))
        QShortcut(QKeySequence("Ctrl+W"), self, activated=lambda: self.close_tab(self.tabs.currentIndex()))
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: (self.addr.setFocus(), self.addr.selectAll()))
        QShortcut(QKeySequence("F5"), self, activated=self._reload)
        self.new_tab(url)

    # ---------------------------------------------------------------- tabs
    def cur(self) -> Tab | None:
        w = self.stack.currentWidget()
        return w if isinstance(w, Tab) else None

    def new_tab(self, url=None, background=False) -> Tab:
        t = Tab(self)
        i = self.tabs.addTab("New tab")
        self.stack.insertWidget(i, t)
        x = QPushButton("✕")
        x.setFixedSize(20, 20)
        x.setProperty("compact", True)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet("QPushButton{background:transparent;border:none;border-radius:10px;color:#8C99AE;font-size:10px;}"
                        "QPushButton:hover{background:#DDE5F2;color:#012652;}")
        x.clicked.connect(lambda _=False, t=t: self.close_tab(self.stack.indexOf(t)))
        self.tabs.setTabButton(i, QTabBar.ButtonPosition.RightSide, x)
        t.titleChanged.connect(lambda title, t=t: self._title(t, title))
        t.urlChanged.connect(lambda u, t=t: self._url(t, u))
        t.loadProgress.connect(lambda p, t=t: self.prog.setValue(p) if t is self.cur() else None)
        t.loadFinished.connect(lambda ok, t=t: self.prog.setValue(0))
        t.iconChanged.connect(lambda ic, t=t: self._icon(t, ic))
        if url:
            t.load(to_url(url) if isinstance(url, str) else url)
        else:
            t.load_home()
        if not background:
            self.tabs.setCurrentIndex(i)
        return t

    def handle_args(self, url=None, **kw):
        if url:
            self.new_tab(url)

    def _index(self, t):
        return self.stack.indexOf(t)

    def _title(self, t, title):
        i = self._index(t)
        if i >= 0:
            self.tabs.setTabText(i, (title or "New tab")[:28])
            if t is self.cur():
                self._set_window_title(title)

    def _set_window_title(self, title):
        self.window_title = title or "Browser"
        w = self.window()
        if hasattr(w, "set_title"):
            w.set_title(f"{title} — Browser" if title else "Browser")

    def _icon(self, t, ic):
        i = self._index(t)
        if i >= 0:
            self.tabs.setTabIcon(i, ic)

    def _url(self, t, u):
        if t is self.cur():
            self._show_url(u)

    def _show_url(self, u):
        s = u.toString()
        self.addr.setText("" if s.startswith(("about:blank", "data:")) else s)

    def _switch(self, i):
        if i < 0:
            return
        self.stack.setCurrentIndex(i)
        t = self.cur()
        if t:
            self._show_url(t.url())
            self._set_window_title(t.title())

    def _moved(self, frm, to):
        w = self.stack.widget(frm)
        self.stack.removeWidget(w)
        self.stack.insertWidget(to, w)

    def close_tab(self, i):
        if i < 0:
            return
        if self.tabs.count() <= 1:
            w = self.window()
            if hasattr(w, "close_window"):
                return w.close_window()
        w = self.stack.widget(i)
        self.tabs.removeTab(i)
        self.stack.removeWidget(w)
        w.setUrl(QUrl("about:blank"))   # stop any playing video
        w.deleteLater()

    def navigate(self, text):
        t = self.cur()
        if t:
            u = to_url(text)
            t.load_home() if u.toString() == HOME else t.load(u)
            t.setFocus()

    def _reload(self):
        t = self.cur()
        if t:
            t.reload()

    def set_fullscreen(self, on):
        """Page-requested fullscreen (YouTube etc.): hide chrome, ask the window to cover the screen."""
        self.chrome.setVisible(not on)
        w = self.window()
        if hasattr(w, "set_fullscreen"):
            w.set_fullscreen(on)

    # ---------------------------------------------------------------- menu / downloads
    def _menu(self):
        m = QMenu(self)
        m.addAction("New tab", lambda: self.new_tab(None))
        m.addAction("Zoom in", lambda: self._zoom(0.1))
        m.addAction("Zoom out", lambda: self._zoom(-0.1))
        m.addAction("Reset zoom", lambda: self.cur() and self.cur().setZoomFactor(1.0))
        m.addSeparator()
        m.addAction("Open Downloads folder", lambda: self.ctx.desktop and self.ctx.desktop.launch("files", force_new=True, path=str(USERDATA / "Downloads")))
        m.addAction("Clear browsing data", self._clear)
        m.exec(self.b_menu.mapToGlobal(self.b_menu.rect().bottomLeft()))

    def _zoom(self, d):
        t = self.cur()
        if t:
            t.setZoomFactor(max(0.3, min(4.0, t.zoomFactor() + d)))

    def _clear(self):
        self.profile.clearHttpCache()
        self.profile.cookieStore().deleteAllCookies()
        if self.ctx.desktop:
            self.ctx.desktop.toast("Browser", "Browsing data cleared", "browser")

    def _download(self, d: QWebEngineDownloadRequest):
        folder = USERDATA / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        d.setDownloadDirectory(str(folder))
        name = d.downloadFileName()
        d.accept()
        desk = self.ctx.desktop
        if desk:
            desk.toast("Downloading", name, "browser")
        full = folder / name
        d.isFinishedChanged.connect(lambda: desk and d.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted and
                                    desk.toast("Download complete", name, "browser", action=lambda: desk.open_path(str(full))))

    def on_window_close(self):
        try:
            self.profile.downloadRequested.disconnect(self._download)
        except TypeError:
            pass
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            if isinstance(w, Tab):
                w.setUrl(QUrl("about:blank"))   # silence any playing video
                w.page().deleteLater()


def create(ctx, url=None, **kw):
    return BrowserApp(ctx, url)
