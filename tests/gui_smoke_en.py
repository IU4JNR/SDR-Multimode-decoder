"""Interfaccia in inglese: lingua da lang.txt dell'installer, menu/schede/pulsanti tradotti, guida in inglese."""
import json, os, sys, tempfile
d = tempfile.mkdtemp()
os.environ["APPDATA"] = d
os.environ["HOME"] = d
os.environ["FMD_NO_STARTUP_DIALOG"] = "1"
os.environ["FMD_NO_UPDATE_CHECK"] = "1"
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, root)
from flexcw import i18n
i18n.read_install_lang = lambda: "en"            # come se l'installer avesse scritto lang.txt = en
from flexcw.gui import App
app = App("flex")
app.update()
assert app.cfg.ui_lang == "en" and app.cfg.help_lang == "en"


def texts(w, out):
    for k in ("text", "label"):
        try:
            v = str(w.cget(k))
            if v:
                out.add(v)
        except Exception:
            pass
    for c in w.winfo_children():
        texts(c, out)


t = set(); texts(app, t)
for must in ("Help", "Connect", "Search", "Band", "Decoding", "Filter", "Maritime", "Not connected"):
    assert must in t, (must, sorted(t)[:60])
for gone in ("Aiuto", "Connetti", "Cerca", "Modi", "Cerca"):
    assert gone not in t, gone
tabs = [app.nb.tab(i, "text") for i in range(app.nb.index("end"))]
assert "Active channels" in tabs and "DX spots" in tabs and "Aeronautical" in tabs and "Maritime decoder" in tabs and "V/UMaritime decoder" in tabs, tabs
heads = [app.spot_tv.heading(c, "text") for c in app.spot_tv["displaycolumns"]]
assert "Country" in heads and "Mode" in heads and "Callsign" in heads, heads
app._help(); app.update()
assert app._help_win.lang == "en"
app._help_win.destroy()
app._settings(); app.update()
st = set(); texts(app._dlg, st)
assert "Callsign (spotter)" in st and "Your locator (Maidenhead)" in st, sorted(st)[:30]
app._dlg.destroy()
app.destroy()
print("OK")
