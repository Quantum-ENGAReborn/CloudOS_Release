"""Sample content installed during first-run setup: .opa apps, a PDF and a picture."""
import shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .theme import USERDATA, ASSETS, OS_NAME

HELLO = '''-- hello.opa : a tiny CloudOS app written in Lua
local win = cloud.window("Hello from Lua", 360, 300)
win:label("Hello, " .. cloud.sys.name() .. "!")
win:space(6)
local count = 0
local out = win:label("You clicked 0 times")
win:button("Click me", function()
  count = count + 1
  out:set("You clicked " .. count .. " times")
  cloud.print("clicked", count)
end)
win:space(6)
local name = win:input("Type something...")
win:button("Say it", function()
  cloud.notify("Hello", name:get() ~= "" and name:get() or "(nothing)")
end)
win:show()
'''

SYSINFO = '''-- sysinfo.opa : reads system information through the cloud.sys API
local win = cloud.window("System Info", 400, 300)
win:label("CPU:  " .. cloud.sys.cpu())
win:label("Device:  " .. cloud.sys.name())
win:label("Address:  " .. cloud.sys.ip())
local peers = win:label("Devices on network: ...")
local clock = win:label(cloud.sys.time())
cloud.timer(1000, function()
  clock:set(cloud.sys.time())
  peers:set("Devices on network: " .. #cloud.net.peers())
end, true)
win:show()
'''

STOPWATCH = '''-- stopwatch.opa : timers + widgets
local win = cloud.window("Stopwatch", 300, 230)
local display = win:label("0.0 s")
local t, running, handle = 0, false, nil
win:button("Start / Stop", function()
  running = not running
  if running and not handle then
    handle = cloud.timer(100, function()
      if running then t = t + 0.1; display:set(string.format("%.1f s", t)) end
    end, true)
  end
end)
win:button("Reset", function() t = 0; display:set("0.0 s") end)
win:show()
'''

README = f"""Welcome to {OS_NAME}!

Files in your CloudOS drive:
  Apps/        .opa programs written in Lua - double-click to run
  Documents/   PDFs and notes
  Music/       MP3 / WAV - double-click to play
  Videos/      MP4 / WEBM - double-click to play
  Pictures/    images

Tip: open the Messages app to chat with every other CloudOS device on your network.
"""


def _make_pdf(path: Path):
    W, H = 1240, 1754
    pages = []
    for i, (title, body) in enumerate([
        (f"Welcome to {OS_NAME}", "A desktop operating system written in Python.\n\nThis PDF is rendered by the built-in\nPDF viewer in the Files app."),
        ("What you can do", "- Run .opa programs written in Lua\n- Play MP3 and MP4 files\n- Browse the web and watch videos\n- Message everyone on your network\n- Personalise wallpapers and ringtones"),
    ]):
        im = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(im)
        try:
            big = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 84)
            mid = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Regular.otf", 42)
        except Exception:
            big = mid = ImageFont.load_default()
        if i == 0 and (ASSETS / "logo.png").exists():
            lg = Image.open(ASSETS / "logo.png").convert("RGBA").resize((220, 220))
            im.paste(lg, (110, 120), lg)
        d.text((110, 420), title, fill="#012652", font=big)
        d.text((110, 580), body, fill="#44536B", font=mid, spacing=18)
        pages.append(im)
    pages[0].save(path, "PDF", resolution=150, save_all=True, append_images=pages[1:])


def install_samples():
    apps = USERDATA / "Apps"
    docs = USERDATA / "Documents"
    pics = USERDATA / "Pictures"
    for d in (apps, docs, pics, USERDATA / "Music", USERDATA / "Videos", USERDATA / "Downloads"):
        d.mkdir(parents=True, exist_ok=True)
    for name, src in (("hello.opa", HELLO), ("sysinfo.opa", SYSINFO), ("stopwatch.opa", STOPWATCH)):
        p = apps / name
        if not p.exists():
            p.write_text(src)
    if not (docs / "Welcome.pdf").exists():
        try:
            _make_pdf(docs / "Welcome.pdf")
        except Exception:
            pass
    if not (docs / "README.txt").exists():
        (docs / "README.txt").write_text(README)
    if (ASSETS / "logo.png").exists() and not (pics / "logo.png").exists():
        shutil.copy(ASSETS / "logo.png", pics / "logo.png")
