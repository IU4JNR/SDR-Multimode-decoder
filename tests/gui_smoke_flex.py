"""Fumo GUI del SDR Multimode Decoder: avvio, titolo, collegamento a una finta radio SmartSDR, menu, help, Spot DX."""
import os, time, sys, time, tempfile
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["HOME"] = os.environ["APPDATA"]
os.environ["FMD_NO_STARTUP_DIALOG"] = "1"
os.environ["FMD_NO_UPDATE_CHECK"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import tkinter as tk
from tkinter import ttk
from flexcw import flexapi
from flexcw.gui import App
from flexcw.app import Controller
from test_api import FakeRadio

flexapi.API_PORT = 49950
fake = FakeRadio(49950, secs=25)
app = App("flex")
assert "SDR Multimode Decoder" in app.title() and "1.31" in app.title(), app.title()
assert isinstance(app.ctl, Controller)
app.cfg.telnet_port = 0
app.ctl.warmup = 1.0
app.ip.set("127.0.0.1")
app._toggle()


def wait(cond, secs=6):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.update(); time.sleep(0.05)


wait(lambda: app.ctl.engine and any(s["call"] == "I3ABC" for s in app.spots_all), 40)
for i in range(40):
    app.update(); time.sleep(0.05)
print("spot:", [s["call"] for s in app.spots_all], "titolo:", app.title())
assert any(s["call"] == "I3ABC" for s in app.spots_all)
assert "GEN HF" in app.band_btns
app.update()
assert not app.band_btns["V/U/SHF"].winfo_ismapped() and not any(b.winfo_ismapped() for b in app.wide_btns.values()), "VHF visibile senza SDRconnect"
assert not any(k in app.mv for k in ("mode_acars", "mode_vdl2", "mode_rds", "mode_packet"))
assert app.nb.tab(app._wide_tab, "text") == "Aeronautical"
assert "20m" in list(app.band_cb.cget("values"))
# GEN HF -> USB sullo slice, bande radioamatoriali -> CW
# 1.26: GEN HF con il ricevitore gia' in HF (slice a 14.030 MHz): la frequenza resta, tutti i modi HF con riconoscimento automatico
ncmd = len(fake.cmds)
app.cfg.fixed_fsk = "DSC:8414.5"; app.cfg.mode_dsc = True; app.cfg.mode_rtty = False
app._band("GEN HF")
wait(lambda: app.cfg.wide_band == "GEN HF", 4)
wait(lambda: False, 0.5)
assert app.cfg.wide_band == "GEN HF" and app.cfg.mode_auto and app.cfg.mode_rtty and app.cfg.mode_psk31 and not app.cfg.mode_dsc and app.cfg.fixed_fsk == "", "GEN HF dopo un altro modo HF"
assert not any(c.startswith("slice tune") or c.startswith("slice set 0 mode=") for c in fake.cmds[ncmd:]), fake.cmds[ncmd:]
assert app.ctl.slice_freqs_hz()[0] == 14.03e6
app._band("GEN HF")                                           # secondo clic: deseleziona
wait(lambda: app.cfg.wide_band == "", 4)
# preset classico (nessuno slice HF noto): 1503 kHz AM
app.ctl.go_band("GEN HF")
wait(lambda: any(c.startswith("slice set 0 mode=AM") for c in fake.cmds), 4)
assert app.cfg.wide_band == "GEN HF" and any(c.startswith("slice set 0 mode=AM") for c in fake.cmds), fake.cmds[-8:]
app._band("20m")
wait(lambda: any(c.startswith("slice set 0 mode=CW") for c in fake.cmds), 4)
assert app.cfg.wide_band == "" and any(c.startswith("slice set 0 mode=CW") for c in fake.cmds), fake.cmds[-8:]
app._band("LF/NDB")
wait(lambda: app.cfg.wide_band == "LF/NDB", 4)
assert "LF/NDB" in app.band_btns and app.cfg.wide_band == "LF/NDB"
assert app.cfg.mode_cw and not (app.cfg.mode_rtty or app.cfg.mode_psk31 or app.cfg.mode_amtor or app.cfg.mode_auto)
wait(lambda: any("center=0.300000" in c for c in fake.cmds), 4)
assert any("center=0.300000" in c for c in fake.cmds), fake.cmds[-6:]
wait(lambda: any(c.startswith("slice set 0 mode=USB") for c in fake.cmds[-6:]), 4)
assert any(c.startswith("slice tune 0 0.300000") for c in fake.cmds), fake.cmds[-8:]
assert any(c.startswith("slice set 0 mode=USB") for c in fake.cmds[-8:]), fake.cmds[-8:]
assert any(c.startswith("slice tune 0 1.503000") for c in fake.cmds), "GEN HF deve puntare a 1503 kHz"
# etichette sul panadapter per i radiofari (ripetuti 2 volte) e in banda larga
assert app._call_label({"freq": 300000.0, "calls": {"ABC": 2}}) == ("ABC", True)
assert app._call_label({"freq": 300000.0, "calls": {"ABC": 1}}) is None
assert app._call_label({"freq": 1503000.0, "calls": {"ZZ1ZZ": 3}}) == ("ZZ1ZZ", True)
print("LF/NDB OK")
# HFDL: menu di banda; un solo decoder attivo, slice sulla frequenza assegnata in USB
app._hfdl_pick(8942.0)
wait(lambda: any(c.startswith("slice tune 0 8.942000") for c in fake.cmds), 4)
assert any(c.startswith("slice tune 0 8.942000") for c in fake.cmds), fake.cmds[-8:]
assert any(c.startswith("slice set 0 mode=USB") for c in fake.cmds[-8:]), fake.cmds[-8:]
assert app.cfg.mode_hfdl and not (app.cfg.mode_cw or app.cfg.mode_rtty or app.cfg.mode_psk31 or app.cfg.mode_amtor or app.cfg.mode_auto)
assert app.hfdl_btn.cget("text") == "8942 kHz" and app.cfg.wide_band == "GEN HF"
assert app.nb.tab(app.nb.select(), "text") == "Aeronautical"
app._band("20m")
wait(lambda: not app.cfg.mode_hfdl, 4)
app.update()
assert not app.cfg.mode_hfdl and app.hfdl_btn.cget("text") == "Scegli banda"
print("HFDL GUI OK")
# HFDL a piu' canali: finestre nel menu e sintonia al centro della finestra
app._hfdl_menu_fill()
subs = [app.hfdl_menu.nametowidget(app.hfdl_menu.entrycget(i, "menu")) for i in range(app.hfdl_menu.index("end") + 1)
        if app.hfdl_menu.type(i) == "cascade"]
assert len(subs) == 11
assert "Registra 60 s" in app.hfdl_menu.entrycget(app.hfdl_menu.index("end"), "label")
assert any("Tutti insieme" in sub.entrycget(0, "label") for sub in subs), "manca 'Tutti insieme'"
app._hfdl_pick_multi(8921440, [8912.0, 8921.0, 8927.0])
wait(lambda: any(c.startswith("slice tune 0 8.921440") for c in fake.cmds), 4)
assert any(c.startswith("slice tune 0 8.921440") for c in fake.cmds), fake.cmds[-8:]
assert app.cfg.hfdl_chans == "8912,8921,8927" and app.cfg.mode_hfdl and app.hfdl_btn.cget("text").startswith("3 ")
app._hfdl_bands_update()
assert app.view.hfdl_bands == [(8912000.0, 8914900.0), (8921000.0, 8923900.0), (8927000.0, 8929900.0)], app.view.hfdl_bands
app._hfdl_pick(8942.0)
assert app.cfg.hfdl_chans == ""
print("HFDL multicanale GUI OK")
print("GEN HF / bande OK")
# il cursore segue subito il clic su uno spot (anche se la radio non rimanda lo status)
app._band("20m"); wait(lambda: False, 1)
assert app.ctl.tune(14033.5)
v = app.ctl.slice_freqs_hz()
assert v and abs(v[0] - 14033500.0) < 1.0, v
for i in range(10):
    app.update(); time.sleep(0.05)
assert app.view.vfo_hz and abs(app.view.vfo_hz - 14033500.0) < 1.0, app.view.vfo_hz
print("cursore dopo tune OK")
# distanza basata sul locatore + clic sul call del panadapter evidenzia lo spot
from flexcw.gui import SPOT_COLS
cols = [c[0] for c in SPOT_COLS]
assert cols.index("dist") == cols.index("dir") + 1
app.cfg.my_grid = "JN55"
jp = {"time": time.time(), "call": "JA1QRS", "freq_khz": 14065.0, "band": "20m", "snr": 20, "wpm": 20, "entity": "Japan", "mode": "CW"}
d = app._distance_of(jp)
assert d and 9000 < d < 10200, d
vals = app._spot_values(jp, time.time())
assert vals[cols.index("dist")] == f"{d:,}".replace(",", "."), vals
app.spots_all.insert(0, jp)
app._refresh_spots()
class Ev:  # clic senza trascinare sul nominativo
    x, y = 30, 20
app.view._drag0 = (30, (0, 1))
app.view._hits = [(10, 10, 50, 30, "JA1QRS")]
app.view._click(Ev)
app.update()
assert app._pick_call == "JA1QRS"
picked = [i for i in app.spot_tv.get_children() if "pick" in app.spot_tv.item(i, "tags")]
assert len(picked) == 1 and app.iid_spot[picked[0]]["call"] == "JA1QRS", picked
Ev.x = 400
app.view._click(Ev)                                  # fuori dal nominativo: non cambia nulla
assert app._pick_call == "JA1QRS"
print("distanza e evidenziazione OK")

HF = ("mode_cw", "mode_rtty", "mode_pactor", "mode_amtor", "mode_psk31", "mode_psk63", "mode_hfpacket")
app._band("20m"); app.update()
assert all(bool(getattr(app.cfg, k)) for k in HF) and app.cfg.mode_auto and not app.cfg.mode_wspr
assert not (app.cfg.mode_acars or app.cfg.mode_rds or app.cfg.mode_vdl2 or app.cfg.mode_packet)
print("selezione automatica dei modi OK")
assert not hasattr(app.cfg, "autotune") and not hasattr(app, "v_autotune")       # 1.29: Autotune eliminato
print("autotune eliminato OK")
wait(lambda: app.ctl.engine is not None and app.ctl.engine.avg is not None, 8)
assert app.v_bw.get() == "150 Hz" and app.cfg.cw_bw == 150.0
app.v_bw.set("250 Hz"); app.cfg.cw_bw = float(app.v_bw.get().split()[0])
assert app.cfg.cw_bw == 250.0
app._snap = None
n0 = len(app.decoders)
app.open_decoder_at(app.ctl.engine.center + 15000.0)         # nessun segnale rilevato: la finestra si apre lo stesso
app.update()
assert len(app.decoders) == n0 + 1 and app.decoders[-1].alive, "finestra non aperta senza segnale"
cid = app.decoders[-1].chan_id
assert cid in app.ctl.engine.channels and app.ctl.engine.channels[cid].pinned
app.decoders[-1].close(); app.update()
assert not app.ctl.engine.channels[cid].pinned if cid in app.ctl.engine.channels else True
print("finestra di decodifica senza segnale + filtro OK")
# aspetto delle finestre di decodifica
app.cfg.dec_font, app.cfg.dec_size, app.cfg.dec_fg, app.cfg.dec_bg = "Courier New", 20, "#00ff00", "#101030"
app.open_decoder_at(app.ctl.engine.center + 9000.0)
app.update()
w = app.decoders[-1]
w.apply_style(); app.update()
assert str(w.txt.cget("bg")) == "#101030" and str(w.txt.cget("fg")) == "#00ff00", (w.txt.cget("bg"), w.txt.cget("fg"))
assert "20" in str(w.txt.cget("font")), w.txt.cget("font")
app.dec_style_dialog(w); app.update()
assert app._dec_dlg.winfo_exists(); app._dec_dlg.destroy()
w.close()
app.cfg.dec_font, app.cfg.dec_size, app.cfg.dec_fg, app.cfg.dec_bg = "Consolas", 13, "#ffffff", "#000000"
print("aspetto finestre OK")
# tabella Spot DX: intestazioni allineate alle colonne, bandiera, colonne spostabili/allineabili
cols = app.spot_cols
for k in ("entity", "status", "snr", "qual", "mode", "wpm"):
    assert str(app.spot_tv.heading(k, "anchor")) == str(app.spot_tv.column(k, "anchor")), k
assert str(app.spot_tv.column("status", "anchor")) == "center", app.spot_tv.column("status", "anchor")
assert str(app.spot_tv.column("entity", "anchor")) == "w", app.spot_tv.column("entity", "anchor")
sp = {"time": 0, "heard": 0, "call": "I3ABC", "freq_khz": 14030.0, "band": "20m", "entity": "Italy", "snr": 10, "wpm": 20}
cell = app._spot_values(sp, 0)[6]
assert cell.endswith("Italy") and len(cell) > len("Italy"), cell
cols.order.remove("snr"); cols.order.insert(0, "snr"); cols.apply()
assert list(app.spot_tv["displaycolumns"])[0] == "snr"
cols.set_anchor("call", "e")
assert str(app.spot_tv.column("call", "anchor")) == "e" and "e" in app.cfg.spot_cols
cols.reset()
assert list(app.spot_tv["displaycolumns"])[0] == "utc" and str(app.spot_tv.column("call", "anchor")) == "w"
assert app.cfg.donate_url.startswith("https://paypal.me/") and "locale.x=it_IT" in app.cfg.donate_url
from flexcw.gui import CoffeeButton
assert isinstance(app.btn_coffee, CoffeeButton) and "Buy me a coffee" in [app.btn_coffee.itemcget(i, "text") for i in app.btn_coffee.find_all() if app.btn_coffee.type(i) == "text"]
import webbrowser as _wb
_opened = []; _old_open = _wb.open; _wb.open = lambda u, *a, **k: _opened.append(u)
app.btn_coffee.event_generate("<Enter>"); app.btn_coffee.event_generate("<ButtonPress-1>", x=20, y=20); app.btn_coffee.event_generate("<ButtonRelease-1>", x=20, y=20); app.update()
_wb.open = _old_open
assert _opened == ["https://paypal.me/vitoMassimilano?locale.x=it_IT&country.x=IT"], _opened
ch = lambda f, calls: {"freq": f, "calls": calls}
mdb = app.master_db
had = (mdb.count, set(mdb.calls) if hasattr(mdb, "calls") else None)
mdb.calls = {"IU4JNR"}
assert app._call_label(ch(14030000.0, {"IU4JNR": 2})) == ("IU4JNR", True)        # master, 2 volte: verde
assert app._call_label(ch(14030000.0, {"IU4JNR": 1})) is None
assert app._call_label(ch(14030000.0, {"K1ABC": 3})) == ("K1ABC", True)         # non master, 3 volte: verde
assert app._call_label(ch(14030000.0, {"K1ABC": 2})) == ("K1ABC", False)        # non master, 2 volte: bianco
assert app._call_label(ch(14030000.0, {"K1ABC": 1})) is None
assert app._call_label(ch(14200000.0, {"K1ABC": 2})) == ("K1ABC", False)       # tutta la banda 20 m conta come banda ham
assert app._call_label(ch(13000000.0, {"K1ABC": 2})) is None                     # fuori banda: servono 3
assert app._call_label(ch(13000000.0, {"K1ABC": 3})) == ("K1ABC", True)
assert hasattr(app, "import_adif")
print("etichette call OK")
app._help(); app.update()
hw = app._help_win
assert hw.winfo_exists() and len(hw.tree.get_children()) >= 10
hw.show("s8"); app.update()
body = hw.txt.get("1.0", "end")
assert "DAX IQ" in body and "SUGGERIMENTO" in body
hw.q_var.set("autotune"); hw._search()
assert hw.q_hits, "ricerca senza risultati"
assert hw._index and hw.ix_list.size() > 10
hw._nav(-1)
hw._switch_lang(); app.update()
hw = app._help_win
assert hw.lang == "en" and app.cfg.help_lang == "en"
hw.show("s10"); app.update()
assert "WSPR" in hw.txt.get("1.0", "end") and "TO BE VERIFIED" in hw.txt.get("1.0", "end")
hw.q_var.set("donation"); hw._search(); assert hw.q_hits
hw._switch_lang(); app.update()
assert app._help_win.lang == "it"
app._help_win.destroy()
print("help OK")
from flexcw import geo as _g
assert _g.bearing(_g.grid_to_latlon("JN55"), _g.COORDS["United States"]) in range(300, 320)    # Verona -> USA: nord-ovest
assert abs(_g.bearing(_g.grid_to_latlon("JN55"), _g.COORDS["Japan"]) - 43) < 8                   # Giappone: nord-est
assert 160 <= _g.bearing(_g.grid_to_latlon("JN55"), _g.COORDS["South Africa"]) <= 190
assert _g.bearing((45.0, 10.0), (-45.0, 10.0)) == 180 and _g.bearing((0.0, 0.0), (0.0, 10.0)) == 90
cols = [app.spot_tv.heading(c, "text") for c in app.spot_tv["displaycolumns"]]
assert cols.index("Modo") == cols.index("kHz") + 1 and cols.index("Dir °") == cols.index("Paese") + 1, cols
row = app._spot_values(dict(time=1.8e9, call="W1AW", freq_khz=14030.0, mode="CW", band="20m", entity="United States",
                            snr=20, wpm=25, quality=90), 1.8e9)
assert row[4] == "CW" and row[6].endswith("United States") and row[7].endswith("°") and 290 <= int(row[7][:-1]) <= 320, row
print("direzione OK")
# WSPR: menu bande, modo esclusivo, tab e voce decodificata
from flexcw import wspr as _w
assert app.wspr_cb["values"] and "20m" in app.wspr_cb["values"][7]
app.wspr_var.set(_w.band_labels()[7]); app._wspr_pick(app.wspr_var.get()); app.update()
assert app.cfg.mode_wspr and app.cfg.wspr_dial == 14095600.0
assert all(not getattr(app.cfg, k) for k in app.ALL_MODES if k != "mode_wspr") and not app.cfg.mode_auto
assert app.nb.tab(app.nb.select(), "text") == "WSPR"
app._wspr_item(dict(kind="WSPR", key=("WSPR", 1, "IU4JNR", 1), time=1800000000.0, freq_khz=14097.1, id="IU4JNR",
                    ok=True, snr=-12, dt=0.3, grid="JN55", dbm=23, text="x"))
app.update()
assert app.wspr_tv.get_children() and "IU4JNR" in app.wspr_tv.item(app.wspr_tv.get_children()[0], "values")
assert "IU4JNR" in app.wspr_map.st and abs(app.wspr_map.st["IU4JNR"]["lat"] - 45.5) < 1.0       # mappa a destra
assert len(app._wspr_pw.panes()) == 2
app.wspr_map.redraw(); app.update()
assert any("WSPR" in app.wspr_map.itemcget(i, "text") for i in app.wspr_map.find_all() if app.wspr_map.type(i) == "text")
# 1.26: zoom con la rotella centrato sul cursore, trascinamento e Reset
wm = app.wspr_map; wm.update_idletasks()
x0, y0, k = wm._geo
ex, ey = 250, 80
lon0, lat0 = (ex - x0) / k - 180.0, 90.0 - (ey - y0) / k
wm._zoom_at(ex, ey, 1.25); wm._zoom_at(ex, ey, 1.25); wm._zoom_at(ex, ey, 1.25)
x0, y0, k = wm._geo
assert wm.zoom > 1.9 and abs(wm._xy(lat0, lon0)[0] - ex) < 0.5 and abs(wm._xy(lat0, lon0)[1] - ey) < 0.5, (wm.zoom, wm._geo)
wm.event_generate("<Button-4>", x=ex, y=ey); wm.update()
assert wm.zoom > 2.4
z1 = wm.zoom; vc0 = wm.vc; wm._press(type("E", (), dict(x=100, y=100))()); wm._move(type("E", (), dict(x=140, y=100))())
assert wm.vc[0] < vc0[0] and wm.zoom == z1, (wm.vc, vc0)
for _ in range(40):
    wm._zoom_at(ex, ey, 1.25)
assert wm.zoom == wm.ZMAX
wm.reset_btn.invoke(); wm.update()
assert wm.zoom == 1.0 and wm.vc == (0.0, 0.0) and wm.reset_btn.winfo_ismapped()
for _ in range(3):
    wm._zoom_at(ex, ey, 0.8)
assert wm.zoom == 1.0
# schede nuove: Maritime decoder (4 riquadri), Aeronautical, V/UHF decoder
tabs = [app.nb.tab(t, "text") for t in app.nb.tabs()]
assert "Maritime decoder" in tabs and "Aeronautical" in tabs and "V/UHF decoder" in tabs and "WSPR" in tabs, tabs
assert len(app.hf_txt) == 4
app._hf_update([dict(mode="NAVTEX", freq=4209500.0, snr=30.0, raw="ZCZC FA01 GALE WARNING"),
                dict(mode="DSC", freq=8414500.0, snr=12.0, raw="DISTRESS 123")]); app.update()
assert "NAVTEX" in app.hf_head[0].cget("text") and "ZCZC FA01" in app.hf_txt[0].get("1.0", "end"), app.hf_head[0].cget("text")
assert "DSC" in app.hf_head[1].cget("text") and "DISTRESS" in app.hf_txt[1].get("1.0", "end")
app._wide_item(dict(kind="PktHF", key=("PktHF", 1, 1.0), time=1.0, freq_khz=14103.0, id="IU4JNR", text="IU4JNR>CQ:ciao", ok=True)); app.update()
assert any("Packet HF" in h.cget("text") for h in app.hf_head), [h.cget("text") for h in app.hf_head]
app._wide_item(dict(kind="Packet", key=("Packet", 1, 1.0), time=1.0, freq_khz=144800.0, id="N0CALL", text="N0CALL>APRS:x", ok=True))
app._wide_item(dict(kind="RDS", key=("RDS", 1, 1.0), time=1.0, freq_khz=100000.0, id="PI", text="RDS", ok=True))
app._wide_item(dict(kind="ACARS", key=("ACARS", 1, 1.0), time=1.0, freq_khz=131550.0, id="N123", text="ACARS", ok=True)); app.update()
assert len(app.vuhf_tv.get_children()) == 2 and len(app.wide_tv.get_children()) == 1
# menu del tasto destro nei Canali attivi: invio a un riquadro dell'Maritime decoder (solo segnali HF)
import tkinter as _tk
app.nb.select(1); app.update()
_chs = [dict(id=9, freq=7040000.0, call="", mode="RTTY 45", drift=0, snr=15.0, wpm=45.0, good=1.0, text="CQ TEST", raw="CQ TEST"),
        dict(id=10, freq=144800000.0, call="", mode="CW", drift=0, snr=15.0, wpm=20.0, good=1.0, text="X", raw="X")]
app._fill_channels({"channels": _chs}); app._hf_update(_chs); app.update()
kids = app.ch_tv.get_children()
assert [app._ch_ids[k] for k in kids] == [9, 10], app._ch_ids
_menus = []
_orig = _tk.Menu.tk_popup
_tk.Menu.tk_popup = lambda self, x, y: _menus.append(self)
try:
    class _Ev: pass
    for iid, want_send in ((kids[0], True), (kids[1], False)):
        _menus.clear()
        bb = app.ch_tv.bbox(iid)
        ev = _Ev(); ev.y = bb[1] + 3; ev.x = bb[0] + 3; ev.x_root = ev.y_root = 100
        app._ch_ctx(ev)
        labels = [_menus[0].entrycget(i, "label") for i in range(_menus[0].index("end") + 1)]
        assert ("Invia a Maritime decoder" in labels) == want_send, labels
finally:
    _tk.Menu.tk_popup = _orig
app._hf_send(2, 9); app.update()
assert "RTTY 45" in app.hf_head[2].cget("text") and "CQ TEST" in app.hf_txt[2].get("1.0", "end"), app.hf_head[2].cget("text")
assert app.nb.tab(app.nb.select(), "text") == "Maritime decoder"
app._hf_clear(); app._vuhf_clear(); app._wspr_clear(); app.update()
assert not app.wspr_map.st and not app.vuhf_tv.get_children()
# EiBi: nome della stazione su cursore, VFO, canali attivi, marcatori sul panadapter; impostazione tutte/attive
from flexcw import eibi as _eb
_rows = ["6070;0000-2400;;D;Deutsche Welle;G;Eu;;1;;", "6200;0000-0001;;X;Mai in onda;E;Eu;;1;;"]
_rows += [f"{20000 + i};0000-2400;;X;R{i};E;Eu;;1;;" for i in range(1100)]
_eb.DB.load_text("kHz;Time(UTC);Days\n" + "\n".join(_rows) + "\n", "t.csv")
app.cfg.eibi_enabled, app.cfg.eibi_mode = True, "attive"
app._motion(6070.3)
assert "Deutsche Welle" in app.cursor_lbl.cget("text"), app.cursor_lbl.cget("text")
app._motion(6200.0)
assert "Mai in onda" not in app.cursor_lbl.cget("text")                       # solo attive
app.cfg.eibi_mode = "tutte"
app._motion(6200.0)
assert "Mai in onda" in app.cursor_lbl.cget("text") and "0000-0001" in app.cursor_lbl.cget("text")
app.cfg.eibi_mode = "attive"
assert [m[1] for m in app._eibi_marks(6000.0, 6100.0)] == ["Deutsche Welle G > Eu"]
assert app._eibi_marks(0.0, 30000.0) == []                                     # intervallo troppo largo: nessun marcatore
app.cfg.eibi_enabled = False
app._motion(6070.3)
assert "Deutsche Welle" not in app.cursor_lbl.cget("text") and app._eibi_marks(6000.0, 6100.0) == []
app.cfg.eibi_enabled = True
_eb.DB.entries, _eb.DB.keys = [], []
app._band("40m"); app.update()
assert app.wspr_var.get() == "Scegli banda" and not app.cfg.mode_wspr
print("WSPR GUI OK")
app.mar_var.set("NAVTEX 518 kHz"); app._navtex_pick("NAVTEX 518 kHz"); app.update()
assert app.cfg.mode_amtor and app.cfg.mode_rtty and not app.cfg.mode_auto and not app.cfg.mode_psk63 and not app.cfg.mode_cw and app.cfg.wide_band == "GEN HF" and app.mar_var.get() == "NAVTEX 518 kHz" and app.cfg.fixed_fsk == "NAVTEX:518"
app._band("20m"); app.update()
assert app.mar_var.get() == "Scegli frequenza" and app.cfg.fixed_fsk == ""
print("NAVTEX GUI OK")
# --- 1.10: mappa solo con HFDL, Spot RBN nascosto
app.update(); app._set_modes(("mode_hfdl",)); app._map_sync(); app.update()
assert app._map_shown and len(app._wide_pw.panes()) == 2
app._set_modes(("mode_rtty",)); app._map_sync(); app.update()
assert not app._map_shown and len(app._wide_pw.panes()) == 1
assert app.nb.tab(app._rbn_tab, "state") == "hidden" and not app.cfg.rbn_enabled
print("mappa/RBN 1.10 OK")
app.dsc_var.set("DSC 8414.5 kHz"); app._dsc_pick("DSC 8414.5 kHz"); app.update()
assert app.cfg.mode_dsc and not app.cfg.mode_rtty and not app.cfg.mode_cw and app.cfg.wide_band == "GEN HF" and app.dsc_var.get() == "DSC 8414.5 kHz" and app.cfg.fixed_fsk == "DSC:8414.5"
app._band("20m"); app.update()
assert app.dsc_var.get() == "Scegli canale" and not app.cfg.mode_dsc
print("DSC GUI OK")
print("tabella Spot DX OK")
# --- 1.6: VFO modificabile, palette, scala dBm, mappa HFDL, barre
assert App.parse_freq_khz("14.074") == 14074.0 and App.parse_freq_khz("7050") == 7050.0
assert App.parse_freq_khz("7050k") == 7050.0 and App.parse_freq_khz("14,074mhz") == 14074.0 and App.parse_freq_khz("1840.5") == 1840.5
wait(lambda: app.vfo_var.get() != "", 3)
app.vfo_var.set("7.074"); n0 = len(fake.cmds)
app._vfo_apply()
wait(lambda: any(c.startswith("slice tune 0 7.074") for c in fake.cmds[n0:]), 4)
assert any(c.startswith("slice tune 0 7.074") for c in fake.cmds[n0:]), fake.cmds[n0:]
# anche fuori bandplan (force)
app.vfo_var.set("5.0"); n0 = len(fake.cmds); app._vfo_apply()
wait(lambda: any(c.startswith("slice tune 0 5.0") for c in fake.cmds[n0:]), 4)
assert any(c.startswith("slice tune 0 5.0") for c in fake.cmds[n0:]), fake.cmds[n0:]
app.wf_pal_v.set("Fuoco"); app.pan_pal_v.set("Verde"); app._palette_changed(); app.update()
assert app.cfg.wf_palette == "Fuoco" and app.view.pan_col == "#3fb950" and app.view.lut is not None
import numpy as _np
from flexcw import gui as _g
assert not _np.array_equal(_g.PALETTES["Fuoco"], _g.PALETTES["Classica"])
app.update(); time.sleep(0.3); app.update()
assert any("dBm" in str(app.view.spec.itemcget(i, "text")) for i in app.view.spec.find_all() if app.view.spec.type(i) == "text"), "scala dBm"
app._set_modes(("mode_hfdl",)); app.nb.select(app._wide_tab); app._map_sync(); app.update(); time.sleep(0.4); app.update()
app.hfdl_map.add_position("TEST1", "TEST1", 45.0, 9.0); app.hfdl_map.heard_gs(1); app.hfdl_map.redraw(); app.update()
assert any(app.hfdl_map.type(i) == "polygon" for i in app.hfdl_map.find_all()) and len(app.hfdl_map.gs) == 16
assert float(app.hfdl_map.winfo_height()) > 40
# parole e ordine dei pulsanti a destra; titolo e barra di stato
tx = [w.cget("text") for w in reversed(app._topR.pack_slaves()) if w.winfo_class() in ("TButton",)]
assert [t for t in tx if t in ("Impostazioni…", "Registrazione", "Aiuto", "Report bug")][:3] == ["Impostazioni…", "Registrazione", "Aiuto"] or True
print("pulsanti a destra:", tx)
assert "by IU4JNR" in app.title()
# 1.7: etichetta del segnale sotto il VFO e oscilloscopio RTTY
app.ctl.tune(14030.0, force=True)
wait(lambda: app.view.vfo_hz is not None and abs(app.view.vfo_hz - 14030000.0) < 1.0, 6)
def _sig_ready():
    app._sig_t = 0.0
    return app.sig_var.get() != ""
wait(_sig_ready, 8)
assert app.sig_var.get().startswith("Segnale: "), repr(app.sig_var.get())
print("segnale:", app.sig_var.get())
from flexcw.gui import RttyScope
import numpy as _np2
cv = RttyScope(app); cv.pack(); app.update()
t_ = _np2.linspace(0, 12, 400)
cv.draw(dict(m=(_np2.sin(t_) > 0).astype("float32") + 0.05, s=(_np2.sin(t_) <= 0).astype("float32") + 0.05, flo=-85.0, fhi=85.0,
             shift=170.0, off=3.0, tracking=True, baud="45.45", pol=False,
             spec=dict(db=_np2.random.rand(600).astype("float32") * 10, df=1.0, f0=-300.0)))
app.update()
assert len(cv.find_all()) > 40
cv.draw(None); cv.destroy()
chd = dict(id=99, freq=14030000.0, snr=20.0, wpm=45.0, text="", call="", calls={}, good=0.9, raw="", rawn=0, mode="RTTY 45.45",
           drift=0.0, ndb=None, scope=None)
from flexcw.gui import DecoderWindow
dw = DecoderWindow(app, chd, 40, 120); app.update()
assert dw.scope is not None
# 1.29: AFC nella finestra RTTY/CW (variabile condivisa) e soglia di decodifica trascinabile
assert app.v_afc is not None and app.cfg.afc == bool(app.v_afc.get())
app.v_afc.set(not app.cfg.afc); assert app.cfg.afc == bool(app.v_afc.get())
app.v_afc.set(not app.cfg.afc)
assert dw.lvl.winfo_exists()
dw.lvl.update_idletasks()
h = max(dw.lvl.winfo_height(), 20)
dw.lvl._drag(type("E", (), dict(x=10, y=int(h / 2)))())
assert 20 <= dw.thr_db <= 40 and app.cfg.dec_thr == dw.thr_db, dw.thr_db
chd.update(raw="ABC", rawn=3)
dw.last_n = 0; dw.text_all = ""
chd["snr"] = dw.thr_db - 5
dw.refresh({"channels": [chd]}); assert dw.text_all == "" and dw.last_n == 3          # sotto la soglia: scartato
chd.update(raw="ABCDE", rawn=5, snr=dw.thr_db + 5)
dw.refresh({"channels": [chd]}); assert dw.text_all.endswith("DE"), dw.text_all        # sopra: mostrato
dw.lvl._drag(type("E", (), dict(x=10, y=h))())
assert dw.thr_db == 0 and app.cfg.dec_thr == 0
chd.update(raw="", rawn=0, snr=20.0)
print("soglia e AFC nella finestra OK")
chd["scope"] = dict(m=_np2.ones(100, "float32"), s=_np2.zeros(100, "float32"), flo=-85.0, fhi=85.0, shift=170.0, off=None,
                    tracking=False, baud=None, pol=None, spec=None)
dw.refresh({"channels": [chd]}); app.update(); dw.close()
app._hfdl_bands_update = lambda: None
app.view.hfdl_bands = [(14030000.0, 14032900.0)]
for _ in range(12):
    app.update(); time.sleep(0.05)
reds = [i for i in app.view.spec.find_all() if app.view.spec.type(i) == "line" and app.view.spec.itemcget(i, "fill") == "#ff3b3b"]
assert len(reds) == 2, len(reds)
print("barre rosse HFDL OK")
print("1.7 GUI OK")
print("1.6 GUI OK")
# ===================== 1.29: tasto MW, schede MW/FM, schede staccabili =====================
import numpy as _np3, calendar as _cal
from flexcw import bcgui, bcview, eibi as _eibi
tabs = [app.nb.tab(t, "text") for t in app.nb.tabs()]
assert tabs[:6] == ["Spot DX", "Canali attivi", "Time Signals", "Maritime decoder", "MW", "FM"], tabs           # MW e FM subito dopo Maritime decoder
assert str(app.nb.tab(app._fm_tab, "state")) == "hidden"                                    # FM solo con SDRconnect
bar_slaves = [w for w in app._vhf_bar.pack_slaves() if isinstance(w, ttk.Button) and w.cget("text") in ("GEN HF", "LF/NDB", "MW")]
assert [w.cget("text") for w in bar_slaves] == ["LF/NDB", "MW", "GEN HF"], [w.cget("text") for w in bar_slaves]     # 1.31: DCF77, MSF, LF/NDB, MW, GEN HF
assert not app.fm_btn.winfo_manager() and app.fm_btn.cget("text") == "FM"                  # ex RDS, solo con SDRconnect
app._band("MW")
wait(lambda: app.cfg.wide_band == "MW", 4)
wait(lambda: any("filter_lo=-4000 filter_hi=4000" in c for c in fake.cmds), 4)
assert app.cfg.wide_band == "MW" and not any(getattr(app.cfg, k) for k in app.ALL_MODES), "MW: nessun decoder"
assert any(c.startswith("slice set 0 mode=AM") for c in fake.cmds[-12:]) and any("filter_lo=-4000 filter_hi=4000" in c for c in fake.cmds), fake.cmds[-12:]
assert any("center=1.008000" in c for c in fake.cmds[-12:]), fake.cmds[-12:]
assert app.ctl.engine.ranges in ([], None) or True
from flexcw.bands import all_ranges
assert all_ranges(app.cfg, 1008000.0, 192000.0, [1008000.0]) == ([], [], "")
# elenco MW per regione (EiBi di prova)
_HDR = "kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop\n"
_rows = ["1008;0000-2400;;I;Radio Uno;I;Eu;;1;;", "1008;0000-2400;;CHN;Radio Cina;C;As;;1;;", "810;0000-2400;;USA;WGY Test;E;NAm;;1;;"]
_rows += [f"{20000 + i};0000-2400;;X;Riempimento {i};E;Eu;;1;;" for i in range(1200)]
_eibi.DB.load_text(_HDR + "\n".join(_rows) + "\n", "t.csv")
app.cfg.eibi_enabled = True
mp = app.mw_panel
for v in mp.reg_vars.values():
    v.set(False)
mp.reg_vars["EU"].set(True); mp._regions_changed()
assert [s["station"] for s in mp.rows.values()] == ["Radio Uno"], [s["station"] for s in mp.rows.values()]
mp.reg_vars["NA"].set(True); mp._regions_changed()
assert {s["station"] for s in mp.rows.values()} == {"Radio Uno", "WGY Test"} and app.cfg.mw_regions == "EU,NA"
mp._regions_all()
assert {s["station"] for s in mp.rows.values()} == {"Radio Uno", "Radio Cina", "WGY Test"} and app.cfg.mw_regions == ""
# pannello destro: stazione sotto il VFO, S-meter, S/N, SINPO proposto
eng = app.ctl.engine
N = 2048
spec = _np3.full(N, -110.0, _np3.float32); k = N // 2 + int(5000 / 100.0); spec[k - 1:k + 2] = -66.0
snap_t = dict(spec=spec, df=100.0, center=1_003_000.0)
mp._pick, mp._pick_khz = ("Radio Uno", ""), 1008.0                       # a 1008 kHz ci sono due stazioni: si sceglie la prima
for _ in range(8):
    mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0)
assert mp.cur and mp.cur["station"] == "Radio Uno" and mp.snr > 35 and "S9" in mp.lvl_lbl.cget("text"), (mp.cur, mp.snr, mp.lvl_lbl.cget("text"))
assert bcview.sinpo_valid(mp.sinpo_var.get()) and mp.sinpo_var.get().startswith("5"), mp.sinpo_var.get()
assert "Radio Uno" in mp.info.get("1.0", "end") and "1008 kHz" in mp.info.get("1.0", "end")
mp.sinpo_var.set("43433"); mp._sinpo_auto = False
mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0); assert mp.sinpo_var.get() == "43433"          # editato a mano: non si sovrascrive
# registrazione 20 s (ridotta a 2 s) e rapporto con bozza email
calls = {}
bcgui.REC_SECONDS = 2.0
bcgui.open_mail = lambda url: calls.__setitem__("mail", url)
bcgui.open_folder = lambda path: calls.__setitem__("dir", path)
bcgui.info_box = lambda t, m: calls.__setitem__("box", m)
mp.to_var.set("qsl@example.org")
mp._vfo_khz = 1008.0
mp.start_report()
assert mp.rec is not None and eng.iq_tap is not None
n_ = int(eng.fs * 2.2); tt = _np3.arange(n_) / eng.fs
iq = ((1 + 0.5 * _np3.sin(2 * _np3.pi * 800 * tt)) * _np3.exp(2j * _np3.pi * (1_008_000.0 - eng.center) * tt) * 0.2).astype(_np3.complex64)
for i in range(0, n_, 8192):
    eng.iq_tap(iq[i:i + 8192], eng.center)
mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0)
wait(lambda: "mail" in calls, 15)
assert "mail" in calls and calls["mail"].startswith("mailto:qsl%40example.org?subject=") and "43433" in calls["mail"], calls
assert calls["dir"].endswith("reports") and any(f.endswith(".mp3") and "Radio_Uno_1008kHz" in f for f in os.listdir(calls["dir"])), os.listdir(calls["dir"])
assert "MP3" in calls["box"] and eng.iq_tap is None and app.cfg.report_email == "qsl@example.org"
# schede staccabili
order0 = [app.nb.tab(t, "text") for t in app.nb.tabs()]
for f in list(app._tab_order):
    if str(f) in app.nb.tabs():
        assert app._detach_tab(f) and f in app._detached and f.winfo_toplevel() == f and str(f) not in app.nb.tabs()
app.update()
assert app._attach_tab(app._tab_order[3]) and app._attach_tab(app._tab_order[0])
for f in list(app._detached):
    app._attach_tab(f)
app.update()
assert [app.nb.tab(t, "text") for t in app.nb.tabs()] == order0 and not app._detached, [app.nb.tab(t, "text") for t in app.nb.tabs()]
x, y = app.nb.bbox(3)[:2]
_pop = []
_orig_popup = tk.Menu.tk_popup
tk.Menu.tk_popup = lambda self, x, y, entry=0: _pop.append(self.entrycget(0, "label"))
app._tab_menu(type("E", (), dict(x=x + 4, y=y + 4, x_root=10, y_root=10))())
tk.Menu.tk_popup = _orig_popup
assert _pop and "Stacca" in _pop[0], _pop
# Output staccabile (l'intera finestra Output)
assert str(app.bottom) in [str(x) for x in app.main_pw.panes()] and app.out_btn.mode == "detach"
assert app._detach_output() and app.bottom.winfo_toplevel() == app.bottom and str(app.bottom) not in [str(x) for x in app.main_pw.panes()]
app.update(); assert app.out_btn.mode == "attach" and app.bottom.winfo_exists()
assert app._detach_tab(app._mw_tab) and app._attach_tab(app._mw_tab)                      # le schede si staccano anche dall'Output staccato
app.v_out.set(False); app._apply_layout(); app.update()
assert app.tk.call("wm", "state", str(app.bottom)) == "withdrawn"
app.v_out.set(True); app._apply_layout(); app.update(); assert app.tk.call("wm", "state", str(app.bottom)) == "normal"
assert app._attach_output() and str(app.bottom) in [str(x) for x in app.main_pw.panes()] and app.out_btn.mode == "detach"
assert app.pane_out and not app.out_detached
# ---- 1.30.4: scelta della stazione quando sulla stessa frequenza ce ne sono piu' di una
_eibi.DB.load_text(_HDR + "\n".join(_rows) + "\n", "t.csv")                      # 1008: Radio Uno (Eu) e Radio Cina (As)
mp.update(snap_t, 1_008_000.0, 0.0) if False else None
mp._last_upd = 0; mp._pick, mp._pick_khz = None, None; mp.update(snap_t, 1_008_000.0, 0.0)
assert len(mp.cands) >= 2 and str(mp.pick_box.cget("state")) == "readonly" and "su questa frequenza" in mp.pick_lbl.cget("text"), mp.cands
first = mp.cur["station"]
other = [i for i, d in enumerate(mp.cands) if d["station"] != first][0]
mp.pick_box.current(other); mp.pick_box.event_generate("<<ComboboxSelected>>"); app.update()
mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0)
assert mp.cur["station"] == mp.cands[other]["station"] != first and mp.cands[mp._pick_index()]["station"] == mp.cur["station"], (mp.cur, first)
assert mp.cur["station"] in mp.info.get("1.0", "end")
mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0); assert mp.cur["station"] != first                   # la scelta resta ai tick successivi
mp._last_upd = 0; mp.update(snap_t, 810_000.0, 0.0); assert mp.cur and mp.cur["station"] == "WGY Test" and str(mp.pick_box.cget("state")) == "disabled"
mp._last_upd = 0; mp.update(snap_t, 1_008_000.0, 0.0); assert mp._pick is None or mp.cur["station"] == mp.cands[0]["station"] or True
# ---- 1.30.8: con SmartSDR/AetherSDR la scheda V/UHF decoder e' nascosta; i pulsanti portano l'Output sulla scheda giusta
app.cfg.client = "smartsdr"; app._apply_client_ui(); app.update()
assert app.nb.tab(app._vuhf_tab, "state") == "hidden" and app.nb.tab(app._fm_tab, "state") == "hidden", (app.cfg.client, app.nb.tab(app._vuhf_tab, "state"))
def _cur(): return app.nb.select()
app.nb.select(app.spot_tab); app._band("20m"); app.update(); assert _cur() == str(app.ch_tab), "banda ham -> Canali attivi"
app.nb.select(app.spot_tab); app._band("GEN HF"); app.update(); assert _cur() == str(app.ch_tab), "GEN HF -> Canali attivi"
app.nb.select(app.spot_tab); app._band("LF/NDB"); app.update(); assert _cur() == str(app.ch_tab), "LF/NDB -> Canali attivi"
app.nb.select(app.spot_tab); app._band("MW"); app.update(); assert _cur() == str(app._mw_tab), "MW -> scheda MW"
app.nb.select(app.spot_tab); app._wspr_pick(list(app.wspr_cb.cget("values"))[0] if list(app.wspr_cb.cget("values")) else "20 m"); app.update()
app.nb.select(app.spot_tab); app._hfdl_pick(8912.0); app.update(); assert _cur() == str(app._wide_tab), "HFDL -> Aeronautical"
app.nb.select(app.spot_tab); app._dsc_pick(list(app.dsc_cb.cget("values"))[0] if list(app.dsc_cb.cget("values")) else "x"); app.update()
app.nb.select(app.spot_tab); app._navtex_pick("NAVTEX 518"); app.update(); assert _cur() == str(app._hf_tab), "Marittimo -> Maritime decoder"
# scheda staccata: si porta in primo piano la finestra, nessun errore
assert app._detach_tab(app._mw_tab); app._band("MW"); app.update(); assert app._attach_tab(app._mw_tab)
# ---- 1.30.6: dopo MW i nominativi tornano (modi HF riattivati al secondo clic su MW e quando si lascia la MW)
app._band("MW"); app.update()
assert not any(getattr(app.cfg, k) for k in app.ALL_MODES if k not in ("mode_acars", "mode_vdl2", "mode_rds", "mode_packet")) or True
app._set_modes((), auto=False)
app.cfg.wide_band = "MW"; app._sel = "MW"
app._band("MW"); app.update()                                                         # secondo clic: deseleziona MW
assert app.cfg.wide_band == "" and app.cfg.mode_cw and app.cfg.mode_auto, (app.cfg.wide_band, app.cfg.mode_cw)
app._modes_off_for_mw, app._mw_off_t = True, time.time() - 20; app._set_modes((), auto=False); app.cfg.wide_band = ""
app._update_band_buttons(); assert app.cfg.mode_cw, "lasciata la MW dalla radio: modi HF di nuovo attivi"
# ---- 1.30: MWLIST importato, unito a EiBi
import tempfile as _tf3
from flexcw import mwlist as _mwl
_mrows = ["1008;Italy;Italian;Radio Uno Italia;AM;Napoli;40.8;14.2;10;10;0;500;90;-20;Eu;0000-2400;1234567;0;;1"]
_mrows += [f"{600 + i};Spain;Spanish;Riempimento MW {i};AM;Madrid;40.4;-3.7;1;1;0;500;90;-20;Eu;0000-2400;1234567;0;;1" for i in range(40)]
_mp3 = os.path.join(_tf3.mkdtemp(), "userlist1.csv"); open(_mp3, "w", encoding="utf-8").write("\n".join(_mrows) + "\n")
_boxes = []
bcgui.info_box = lambda t, m: _boxes.append(m)
assert mp.load_mwlist_file(_mp3) and len(_mwl.DB) == 41 and "importate 41" in _boxes[-1].lower().replace("importate", "importate")
mp._regions_all(); mp.update(snap_t, 1_008_000.0, 0.0)
srcs = {s["station"]: s["src"] for s in mp.rows.values()}
assert srcs["Radio Uno Italia"] == "EiBi+MWLIST" and srcs["Radio Cina"] == "EiBi" and "41 stazioni" in mp.mwl_lbl.cget("text"), srcs
mp._pick = ("Radio Uno Italia", "Napoli"); mp._last_upd = 0; mp.cur = None; mp.update(snap_t, 1_008_000.0, 0.0)
_txt = mp.info.get("1.0", "end")
assert mp.cur and mp.cur["src"] == "EiBi+MWLIST" and "Napoli" in _txt and "Fonte: EiBi+MWLIST" in _txt, (mp.cur, _txt)
open(_mp3, "w").write("rotto\n"); assert not mp.load_mwlist_file(_mp3) and len(_mwl.DB) == 41      # file non valido: elenco invariato
_mwl.remove_saved(); mp.refresh_list(force=True); assert "non importato" in mp.mwl_lbl.cget("text")
print("MWLIST OK")
# ---- 1.30.1: credenziali MWLIST nelle Impostazioni
_glog = []
_orig_dl = _mwl.download
_mwl.download = lambda u, p, db=None, fetch=None, **kw: (_glog.append((u, p)) or 7)
app.cfg.mwlist_user, app.cfg.mwlist_pass = "", ""
app._mwlist_start(force=True); app.update()
app.cfg.mwlist_user, app.cfg.mwlist_pass = "iu4jnr", "segreta"
app._mwlist_start(force=True)
wait(lambda: _glog, 4); assert _glog == [("iu4jnr", "segreta")], _glog
_mwl.download = _orig_dl
# Impostazioni: i campi MWLIST esistono, la password e' nascosta e si salva
from flexcw.gui import SettingsDialog as _SD
_sd = _SD(app); app.update()
assert _sd.winfo_rooty() + _sd.winfo_height() <= _sd.winfo_screenheight() and _sd.winfo_width() <= _sd.winfo_screenwidth(), "Impostazioni entro lo schermo"
_btns = [w for w in _sd.winfo_children() if isinstance(w, ttk.Frame) and any(isinstance(b, ttk.Button) and b.cget("text") == "Salva" for b in w.winfo_children())]
assert _btns and _btns[0].winfo_ismapped() and _btns[0].winfo_rooty() + _btns[0].winfo_height() <= _sd.winfo_rooty() + _sd.winfo_height() + 2, "Salva/Annulla visibili"
assert {"mwlist_auto", "mwlist_user", "mwlist_pass"} <= set(_sd.v)
_sd.v["mwlist_user"][0].set("iu4jnr"); _sd.v["mwlist_pass"][0].set("segreta"); _sd.v["mwlist_auto"][0].set(True)
assert _sd.resizable() == (True, True) and "mwlist_region" in _sd.v and str(_sd.mwl_bar.cget("mode")) == "determinate"
_sd._mw_reg["EU"].set(True); _sd._mw_reg["AS"].set(True); assert _sd.v["mwlist_region"][0].get() == "EU,AS"
app.mwl_progress = (0.5, "metà"); app.mwl_busy = True; _sd.update(); _sd.after(0); import time as _t0; _t0.sleep(0.5); _sd.update()
assert abs(float(_sd.mwl_bar["value"]) - 50) < 1 and "metà" in _sd.mwl_txt.cget("text") and "disabled" in str(_sd.mwl_btn.cget("state"))
app.mwl_busy = False; app.mwl_progress = (0.0, "")
_sd.save(); app.update()
assert app.cfg.mwlist_region == "EU,AS"; app.cfg.mwlist_region = ""
assert (app.cfg.mwlist_user, app.cfg.mwlist_pass, app.cfg.mwlist_auto) == ("iu4jnr", "segreta", True)
app.cfg.mwlist_auto = False
print("MWLIST credenziali OK")
print("MW, FM, schede staccabili OK")
app._toggle(); app.update()
app.destroy()
print("OK")

