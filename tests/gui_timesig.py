"""1.31: pulsanti DCF77/MSF, ordine della barra, scheda Time Signals (IT/EN), spostamento del ricevitore, novita' al primo avvio."""
import os, sys, time, tempfile
os.environ["FLEXCW_NO_DISCLAIMER"] = "1"
os.environ["FMD_NO_UPDATE_CHECK"] = "1"
os.environ["FMD_NO_STARTUP_DIALOG"] = "1"
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["HOME"] = os.environ["APPDATA"]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from flexcw import i18n, __version__
from flexcw.gui import App
from test_sdrconnect import FakeSdrConnect


def pump(app, s):
    t = time.time()
    while time.time() - t < s:
        app.update(); time.sleep(0.03)


def run(lang):
    i18n.read_install_lang = lambda l=lang: l
    app = App("flex")
    app.update()
    L = lambda it, en: en if lang == "en" else it
    tabs = [app.nb.tab(t, "text") for t in app.nb.tabs()]
    assert tabs[:4] == [L("Spot DX", "DX spots"), L("Canali attivi", "Active channels"), "Time Signals", "Maritime decoder"], tabs
    # ordine della barra: Ham Band < Decodifica < Filtro < DCF77 < MSF < LF/NDB < MW < GEN HF
    xs = []
    for w in (app.band_cb, app.mode_menu_btn if hasattr(app, "mode_menu_btn") else None, app.time_btns["DCF77"], app.time_btns["MSF"],
              app.band_btns["LF/NDB"], app.band_btns["MW"], app.band_btns["GEN HF"]):
        if w is not None:
            xs.append(w.winfo_rootx())
    assert xs == sorted(xs) and len(set(xs)) == len(xs), xs
    # Modi: DCF77 e MSF nel menu
    assert hasattr(app.cfg, "mode_dcf77") and "mode_dcf77" in app.mv and "mode_msf" in app.mv
    # senza ricevitore collegato: i modi si accendono, il tab si apre, il clic ripetuto ripristina
    app._timesig_pick("DCF77"); app.update()
    assert app.cfg.mode_dcf77 and not app.cfg.mode_msf and app.cfg.wide_band == "LF/NDB"
    assert app.nb.tab(app.nb.select(), "text") == "Time Signals"
    assert app._sel == "DCF77"
    app._timesig_pick("MSF"); app.update()
    assert app.cfg.mode_msf and not app.cfg.mode_dcf77 and app._sel == "MSF"
    app._timesig_pick("MSF"); app.update()
    assert not app.cfg.mode_msf and not app.cfg.mode_dcf77 and app.cfg.wide_band == "" and app._sel is None
    # scheda: elementi iniettati
    now = time.time()
    app._wide_item({"kind": "TIME", "key": ("TIME", "DCF77"), "station": "DCF77", "event": "tick", "time": now, "ok": True,
                    "text": "", "state": "locked", "second": 12, "contrast": 0.8, "level": 0.5, "bits": "0" * 12, "freq_khz": 77.5})
    app.update()
    app.destroy()
    print("ok", lang)


run("it")
run("en")

# --- SDRconnect: il ricevitore viene portato su 77,5 / 60 kHz in AM
fake = FakeSdrConnect(secs=30, stations=[])
app = App("flex")
app.proto_v.set("SDRconnect"); app._proto_changed(); app.update()
app.ctl.wait_s = 2.0
app.ip.set(f"127.0.0.1:{fake.port}")
app._toggle()
t0 = time.time()
while time.time() - t0 < 25 and not app.ctl.engine:
    app.update(); time.sleep(0.05)
assert app.ctl.engine, "non collegato"
for name, khz in (("DCF77", 77500), ("MSF", 60000)):
    n0 = len(fake.cmds)
    app._timesig_pick(name)
    pump(app, 2.5)
    new = fake.cmds[n0:]
    assert any(c.get("event_type") == "set_property" and c.get("property") == "device_center_frequency" and int(c["value"]) == khz for c in new), (name, new)
    assert any(c.get("property") == "demodulator" and c.get("value") == "AM" for c in new), (name, new)
    assert getattr(app.cfg, "mode_" + name.lower()) and app.cfg.wide_band == "LF/NDB"
    assert app.nb.tab(app.nb.select(), "text") == "Time Signals"
app._toggle(); pump(app, 1)
app.destroy()
print("ok sdrconnect")

# --- novita' al primo avvio: compare una volta, poi non piu'
os.environ.pop("FMD_NO_STARTUP_DIALOG", None)
os.environ["FMD_NO_UPDATE_CHECK"] = "1"
import re
ver = re.sub(r"[^0-9.]", "", __version__).strip(".")
assert "RC" not in __version__ and ver == "1.31", __version__
app = App("flex")
app.cfg.ask_client = False; app.cfg.seen_version = ""
app._changelog_when_free(); app.update()
assert app.cfg.seen_version == ver, app.cfg.seen_version
assert app._news_dlg.winfo_exists()
titles = app._news_dlg.title()
assert ver in titles, titles
app._news_dlg.destroy()
app._news_dlg = None
app._changelog_when_free(); app.update()
assert app._news_dlg is None, "il changelog non deve riapparire"
app.destroy()
print("ok changelog")
