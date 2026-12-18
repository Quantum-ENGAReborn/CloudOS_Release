"""App registry. Each app module exposes create(ctx, **kwargs) -> QWidget."""

# id, display name, module, default size, single-instance?, shown in dock?
APPS = [
    dict(id="files", name="Files", module="apps.files", size=(1120, 640), single=False, dock=True),
    dict(id="browser", name="Browser", module="apps.browser", size=(1120, 720), single=False, dock=True),
    dict(id="messages", name="Messages", module="apps.messenger", size=(1000, 660), single=True, dock=True),
    dict(id="editor", name="Notepad", module="apps.editor", size=(860, 600), single=False, dock=True),
    dict(id="opa", name="OPA Runtime", module="apps.opa_console", size=(720, 460), single=False, dock=True),
    dict(id="settings", name="Settings", module="apps.settings", size=(920, 640), single=True, dock=True),
    dict(id="winapps", name="WinApps", module="apps.winapps", size=(900, 600), single=True, dock=True),
    # opened on demand (from Files, Browser downloads, …)
    dict(id="player", name="Media Player", module="apps.player", size=(900, 580), single=False, dock=False),
    dict(id="winhost", name="Windows app", module="apps.winrun", size=(1000, 680), single=False, dock=False),
    dict(id="pdf", name="PDF Viewer", module="apps.pdfviewer", size=(820, 760), single=False, dock=False),
]
BY_ID = {a["id"]: a for a in APPS}
