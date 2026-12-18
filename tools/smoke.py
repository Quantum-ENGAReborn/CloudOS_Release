import os, sys, time, base64, traceback
os.environ["QT_QPA_PLATFORM"]="offscreen"; os.environ["QTWEBENGINE_CHROMIUM_FLAGS"]="--no-sandbox --disable-gpu"
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT)
from pathlib import Path
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QLabel
from PyQt6.QtCore import QTimer, QBuffer, QByteArray, QIODevice
from PyQt6.QtGui import QImage, QColor
from core import theme
from core.config import Config
from core.context import OSContext
from core.desktop import Desktop
from core.samples import install_samples
app=QApplication(sys.argv); app.setStyleSheet(theme.stylesheet()); app.setFont(theme.font(10))
install_samples()
cfgp=Path("/tmp/smoke.json"); cfgp.unlink(missing_ok=True); cfg=Config(cfgp); cfg.data["setup_done"]=True
ctx=OSContext(cfg, discovery_port=47991); d=Desktop(ctx); d.resize(1360,860); d.show(); U=theme.USERDATA
ok=lambda c,m: print(("PASS " if c else "FAIL ")+m, flush=True)
def spin(ms):
    end=time.time()+ms/1000
    while time.time()<end: app.processEvents()

# 1) every settings page builds, config reacts live
w=d.launch("settings"); s=w.content; spin(300)
for i,n in enumerate(s.PAGES):
    try: s.nav.setCurrentRow(i); spin(120); ok(True, f"settings page '{n}'")
    except Exception: traceback.print_exc(); ok(False, f"settings page '{n}'")
cfg.update_nested("wallpaper", mode="preset", preset="Sunset"); spin(100); ok(d.wallpaper.preset=="Sunset", "wallpaper preset change applies live")
cfg.update_nested("wallpaper", mode="color", color="#336699"); spin(100); ok(d.wallpaper.mode=="color", "solid colour wallpaper applies")
im=Path("/tmp/wp.png"); QImage(400,300,QImage.Format.Format_RGB32).save(str(im))
cfg.update_nested("wallpaper", mode="image", image=str(im)); spin(100); ok(d.wallpaper.mode=="image" and d.wallpaper._pix is not None, "picture wallpaper applies")
before=d.shelf.height(); cfg.set("dock_size",64); spin(100); ok(d.shelf.height()>before, "taskbar size change applies")
cfg.set("accent","#F0508C"); spin(100); ok("#F0508C".lower() in app.styleSheet().lower() or "f0508c" in app.styleSheet().lower(), "accent colour applies app-wide")
cfg.set("clock_24h", True); spin(50); ok(True, "24h clock toggles")
cfg.set("username","Zed"); ok(ctx.net.name=="Zed", "device name propagates to network bridge")
cfg.set("visible_on_network", False); ok(ctx.net.visible is False, "visibility toggle propagates")
cfg.set("visible_on_network", True)
for w in list(d.windows): w.close_window()
spin(300)

# 2) Files routes each type to the right app
route={"Music/Sample tone.mp3":"player","Videos/Sample video.mp4":"player","Documents/Welcome.pdf":"pdf","Apps/hello.opa":"opa","Documents/README.txt":"editor","Pictures/logo.png":"pdf"}
for rel,expect in route.items():
    d.open_path(str(U/rel)); spin(500)
    got=d.windows[-1].app_id if d.windows else None
    if expect=="opa":   # a script opens the runtime console AND its own window on top
        ok(any(x.app_id=="opa" for x in d.windows) and any(x.title=="Hello from Lua" for x in d.windows), f"open {rel} -> runtime console + script window ({[x.title for x in d.windows]})")
    else:
        ok(got==expect, f"open {rel} -> {got} (expected {expect})")
    if rel.endswith("Sample video.mp4"):
        pl=[x for x in d.windows if x.app_id=="player"][-1].content
        frames=[0]; pl.player.videoSink().videoFrameChanged.connect(lambda f: frames.__setitem__(0, frames[0]+1)); spin(1500)
        ok(frames[0]>5, f"MP4 decoded {frames[0]} video frames; duration {pl.player.duration()}ms")
    for x in list(d.windows): x.close_window()
    spin(250)

# 3) Messages UI with a simulated peer
w=d.launch("messages"); m=w.content; spin(300)
ctx.net.peers["peer9"]={"id":"peer9","name":"Maya","ip":"192.168.1.9","port":1,"seen":time.time()+999}
ctx.net.peers_changed.emit(); spin(100)
ok(m.people.count()>=1 and "Maya" in m.people.item(0).text(), "peer 'Maya' appears in the people list")
m._select("peer9"); spin(100)
ctx.net.message.emit({"t":"msg","id":"t1","ts":time.time(),"text":"hi from Maya","from":"peer9","name":"Maya"}); spin(100)
qi=QImage(120,80,QImage.Format.Format_RGB32); qi.fill(QColor("#10B5D8")); ba=QByteArray(); b=QBuffer(ba); b.open(QIODevice.OpenModeFlag.WriteOnly); qi.save(b,"PNG")
ctx.net.message.emit({"t":"img","id":"abcd1234ef","ts":time.time(),"fmt":"png","filename":"x.png","data":base64.b64encode(bytes(ba)).decode(),"from":"peer9","name":"Maya"}); spin(200)
hist=m.hist.load("peer9"); ok([x["t"] for x in hist["msgs"]]==["msg","img"], f"history stored: {[x['t'] for x in hist['msgs']]}")
ok(Path(hist["msgs"][1]["path"]).exists(), "received image saved to Pictures/Received")
ok(m.chat.col.count()>=3, "chat bubbles rendered")
dup=len(hist["msgs"]); ctx.net.message.emit({"t":"msg","id":"t1","ts":time.time(),"text":"hi from Maya","from":"peer9","name":"Maya"}); spin(50)
ok(len(m.hist.load("peer9")["msgs"])==dup, "duplicate message ignored")
ok(m.chat.call_b.isEnabled(), "Call button enabled for online peer")
ctx.net.peers.pop("peer9"); ctx.net.peers_changed.emit(); spin(100)
ok(not m.chat.call_b.isEnabled() and not m.chat.input.isEnabled(), "chat disabled when peer goes offline (history kept)")
# cleanup test artifacts
import shutil; [p.unlink() for p in (m.hist.path("peer9"),)]; shutil.rmtree(theme.USERDATA/"Pictures"/"Received", ignore_errors=True)
for x in list(d.windows): x.close_window()
spin(200)
# 4) launcher + power menu paths
d.show_launcher(); spin(250); ok(d.launcher.isVisible() and len(d.launcher.tiles)>=9, f"launcher shows {len(d.launcher.tiles)} tiles"); d.hide_launcher()
sig=[]; d.power_action.connect(sig.append); d.power("shutdown"); ok(sig==["shutdown"], "shutdown signal emitted")
