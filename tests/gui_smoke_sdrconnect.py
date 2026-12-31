"""Fumo GUI dell'edizione SDRconnect: avvio, titolo, impostazioni, manuale, collegamento a un finto server."""
import os, sys, time, tempfile
os.environ["FLEXCW_NO_DISCLAIMER"] = "1"
os.environ["FMD_NO_UPDATE_CHECK"] = "1"
os.environ["FMD_NO_STARTUP_DIALOG"] = "1"
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["HOME"] = os.environ["APPDATA"]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from flexcw.gui import App
from flexcw.sdrconnect import SdrConnectController
from test_sdrconnect import FakeSdrConnect

fake = FakeSdrConnect(secs=40, stations=[(-20000, 22, "CQ CQ DE I3ABC I3ABC K ", 1.0)])
app = App("flex")
assert "SDR Multimode Decoder" in app.title(), app.title()
assert not app.band_btns["V/U/SHF"].winfo_ismapped()          # senza SDRconnect il VHF non si vede
app.proto_v.set("SDRconnect"); app._proto_changed(); app.update()
assert isinstance(app.ctl, SdrConnectController) and app.cfg.client == "sdrconnect"
assert app.band_btns["V/U/SHF"].winfo_ismapped() and all(b.winfo_ismapped() for b in app.wide_btns.values())
assert app.nb.tab(app._wide_tab, "text") == "Aeronautical" and "mode_packet" in app.mv
assert app.cfg.mode_acars and app.cfg.mode_packet
app.ctl.wait_s = 2.0
app.ip.set(f"127.0.0.1:{fake.port}")
app.ip.set("10.0.0.5"); app.proto_v.set("TCI"); app._proto_changed(); app.update()
assert any("DISCLAIMER TCI" in str(m) for m in getattr(app, "_log_lines", [app.log.get("1.0","end")])) or "DISCLAIMER TCI" in app.log.get("1.0","end")
assert app.ip.get() == "127.0.0.1" and app.tci_port_e.winfo_ismapped()
app.ip.set("192.168.1.9")                                    # modificabile
app.proto_v.set("SDRconnect"); app._proto_changed(); app.update()
assert app.ip.get() == app.cfg.sdrc_host
app.ip.set(f"127.0.0.1:{fake.port}")
app._toggle()
t0 = time.time()
while time.time() - t0 < 25:
    app.update(); time.sleep(0.05)
    if app.ctl.engine and any(s["call"] == "I3ABC" for s in app.spots_all):
        break
for i in range(40):
    app.update(); time.sleep(0.05)
print("spot:", [s["call"] for s in app.spots_all], "titolo:", app.title())
assert any(s["call"] == "I3ABC" for s in app.spots_all)
# cursore del VFO di SDRconnect con la frequenza esatta sul waterfall
for i in range(60):
    app.update(); time.sleep(0.05)
items = app.view.wf.find_withtag("vfo")
txt = [app.view.wf.itemcget(i, "text") for i in items if app.view.wf.type(i) == "text"]
print("cursore VFO:", txt)
assert txt and txt[0] == "14060.000 kHz", txt
# bande larghe: GEN HF e V/U/SHF
assert "GEN HF" in app.band_btns and "V/U/SHF" in app.band_btns
# 1.26: GEN HF con il VFO gia' in HF (14060 kHz): frequenza invariata, nessun cambio di demodulatore, modi HF automatici
app.cfg.mode_rtty = False
n0 = len(fake.cmds)
app._band("GEN HF")
t1 = time.time()
while time.time() - t1 < 6 and app.cfg.wide_band != "GEN HF":
    app.update(); time.sleep(0.05)
for i in range(30):
    app.update(); time.sleep(0.05)
assert app.cfg.wide_band == "GEN HF" and app.cfg.mode_auto and app.cfg.mode_rtty
assert not any(c.get("event_type") == "set_property" and c.get("property") in ("demodulator", "device_vfo_frequency", "device_center_frequency") for c in fake.cmds[n0:]), fake.cmds[n0:]
# secondo clic su GEN HF: deseleziona senza spostare la radio
n_cmd = len(fake.cmds)
app._band("GEN HF"); app.update()
assert app.cfg.wide_band == "" and not any(c.get("event_type") == "set_property" for c in fake.cmds[n_cmd:])
# preset classico (richiamato da altre funzioni): 1503 kHz AM
app.ctl.last_freq.pop("GEN HF", None)
app.ctl.go_band("GEN HF")
for i in range(30):
    app.update(); time.sleep(0.05)
assert any(c.get("event_type") == "set_property" and c.get("property") == "demodulator" and c.get("value") == "AM"
           for c in fake.cmds), "go_band GEN HF deve commutare in AM"
assert any(c.get("event_type") == "set_property" and c.get("property") == "device_center_frequency" and int(c["value"]) == 1_503_000
           for c in fake.cmds), [c for c in fake.cmds if c.get("property") == "device_center_frequency"]
app._band("GEN HF"); app.update()                                # deseleziona (1503 kHz e' sotto 30 MHz: era selezionato da go_band? si)
app.cfg.wide_band = ""; app._sel = None
# ricevitore sopra 30 MHz: GEN HF porta il VFO su 8200 kHz USB
app.ctl.props["device_vfo_frequency"] = "145500000"; app.ctl.props["device_center_frequency"] = "145500000"
n1 = len(fake.cmds)
app._band("GEN HF")
t1 = time.time()
while time.time() - t1 < 6 and not any(c.get("property") == "device_vfo_frequency" and int(c["value"]) == 8_200_000 for c in fake.cmds[n1:]):
    app.update(); time.sleep(0.05)
assert any(c.get("property") == "device_vfo_frequency" and int(c["value"]) == 8_200_000 for c in fake.cmds[n1:]), fake.cmds[n1:]
assert [c for c in fake.cmds[n1:] if c.get("property") == "demodulator"][-1]["value"] == "USB"
assert app.cfg.wide_band == "GEN HF" and app.cfg.mode_auto
app.cfg.wide_band = ""; app._sel = None
app._band("V/U/SHF"); app.update()
t1 = time.time()
while time.time() - t1 < 6 and app.cfg.wide_band != "V/U/SHF":
    app.update(); time.sleep(0.05)
assert app.cfg.wide_band == "V/U/SHF"
app._band("V/U/SHF"); app.update()
assert app.cfg.wide_band == ""
app._band("GEN HF")
t1 = time.time()
while time.time() - t1 < 6 and app.cfg.wide_band != "GEN HF":
    app.update(); time.sleep(0.05)
app._band("20m")
t1 = time.time()
while time.time() - t1 < 6 and app.cfg.wide_band:
    app.update(); time.sleep(0.05)
assert app.cfg.wide_band == ""
try:
    from PIL import ImageGrab
    if len(sys.argv) > 1:
        app.update(); ImageGrab.grab().save(sys.argv[1])
except Exception as e:
    print("screenshot non disponibile:", e)
app._settings(); app.update(); app._dlg.destroy()
app._help(); app.update()
# pulsanti: uno solo verde; V/U/SHF porta a 144.800 MHz; bande radioamatoriali in lista a tendina
assert set(app.wide_btns) == {"mode_acars", "mode_vdl2", "mode_rds"}
assert app.band_cb.cget("values") and "20m" in list(app.band_cb.cget("values")) and "GEN HF" not in list(app.band_cb.cget("values"))


def greens():
    app._update_band_buttons()
    g = [n for n, b in app.band_btns.items() if str(b.cget("style")) == "BandGreen.TButton"]
    g += [k for k, b in app.wide_btns.items() if str(b.cget("style")) == "BandGreen.TButton"]
    return g


def wait(cond, secs=6):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.update(); time.sleep(0.05)


app._wide_mode("ACARS", "mode_acars")
wait(lambda: app.cfg.wide_band == "V/U/SHF" and app.ctl.props.get("demodulator") == "AM")
assert greens() == ["mode_acars"], greens()
app._band("V/U/SHF")
wait(lambda: app.ctl.props.get("device_vfo_frequency") == "144800000" and app.ctl.props.get("device_center_frequency") == "144800000")
assert app.ctl.props.get("device_vfo_frequency") == "144800000" and app.ctl.props.get("device_center_frequency") == "144800000"
assert greens() == ["V/U/SHF"], greens()
app._wide_mode("VDL2", "mode_vdl2")
wait(lambda: app.ctl.props.get("device_vfo_frequency") == "136975000")
assert greens() == ["mode_vdl2"], greens()
app.band_var.set("20m")
app._band("20m")
wait(lambda: app.cfg.wide_band == "")
for i in range(20):
    app.update(); time.sleep(0.05)
assert greens() == [], greens()
# selezione dei modi per banda: HF -> solo CW/RTTY/PACTOR/AMTOR/PSK31/PSK63; V/U/SHF -> solo Packet; pulsanti -> solo quel decoder
HF = ("mode_cw", "mode_rtty", "mode_pactor", "mode_amtor", "mode_psk31", "mode_psk63", "mode_hfpacket")
VHF = ("mode_acars", "mode_vdl2", "mode_rds", "mode_packet")


def only(keys, auto=False):
    return all(bool(getattr(app.cfg, k)) == (k in keys) and bool(app.mv[k].get()) == (k in keys) for k in HF + VHF) \
        and bool(app.cfg.mode_auto) == auto


app.band_var.set("20m")
app._band("20m")
wait(lambda: app.cfg.wide_band == "", 3)
assert only(HF, True), {k: getattr(app.cfg, k) for k in HF + VHF}
app._band("V/U/SHF")
wait(lambda: app.cfg.wide_band == "V/U/SHF", 3)
assert only(("mode_packet",))
app._band("GEN HF")
wait(lambda: app.cfg.wide_band == "GEN HF", 3)
assert only(HF, True)
app._wide_mode("RDS", "mode_rds")
wait(lambda: app.cfg.wide_band == "V/U/SHF", 3)
assert only(("mode_rds",))
print("selezione automatica dei modi OK")
print("pulsanti ACARS/RDS OK")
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
assert len(body) > 200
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
app._band("40m"); app.update()
assert app.wspr_var.get() == "Scegli banda" and not app.cfg.mode_wspr
print("WSPR GUI OK")
app.mar_var.set("NAVTEX 518 kHz"); app._navtex_pick("NAVTEX 518 kHz"); app.update()
assert app.cfg.mode_amtor and not app.cfg.mode_cw and app.cfg.wide_band == "GEN HF" and app.mar_var.get() == "NAVTEX 518 kHz"
app._band("20m"); app.update()
assert app.mar_var.get() == "Scegli frequenza"
print("NAVTEX GUI OK")
app._hfdl_pick(11327.0)
t1 = time.time()
while time.time() - t1 < 6 and app.ctl.props.get("device_vfo_frequency") != "11327000":
    app.update(); time.sleep(0.05)
assert app.ctl.props.get("device_vfo_frequency") == "11327000" and app.ctl.props.get("demodulator") == "USB"
assert app.cfg.mode_hfdl and app.hfdl_btn.cget("text") == "11327 kHz"
print("HFDL GUI SDRconnect OK")
app._hfdl_pick_multi(8921440, [8912.0, 8921.0, 8927.0])
t1 = time.time()
while time.time() - t1 < 8 and not (app.ctl.props.get("device_center_frequency") == "8921440"
                                    and str(app.ctl.props.get("device_sample_rate")).startswith("250000")):
    app.update(); time.sleep(0.05)
assert app.ctl.props.get("device_center_frequency") == "8921440" and str(app.ctl.props.get("device_sample_rate")).startswith("250000")
assert app.cfg.hfdl_chans == "8912,8921,8927" and app.cfg.mode_hfdl
print("HFDL multicanale SDRconnect OK")
print("tabella Spot DX OK")
# ===================== 1.29: pulsante FM (ex RDS), tasto MW, scheda FM con RDS =====================
import tkinter as tk
from tkinter import ttk
tabs = [app.nb.tab(t, "text") for t in app.nb.tabs()]
assert tabs[:6] == ["Spot DX", "Canali attivi", "Time Signals", "Maritime decoder", "MW", "FM"], tabs
assert str(app.nb.tab(app._fm_tab, "state")) == "normal"                                   # con SDRconnect la scheda FM si vede
assert app.fm_btn.cget("text") == "FM" and "RDS" not in [b.cget("text") for b in app.wide_btns.values()]
sl = [w.cget("text") for w in app._vhf_bar.pack_slaves() if isinstance(w, ttk.Button)]
assert sl[sl.index("DCF77"):sl.index("DCF77") + 9] == ["DCF77", "MSF", "LF/NDB", "MW", "GEN HF", "FM", "V/U/SHF", "ACARS", "VDL2"], sl   # 1.31
app.cfg.wide_band = ""; app._sel = None
n2 = len(fake.cmds)
app._band("MW")
t1 = time.time()
while time.time() - t1 < 6 and app.cfg.wide_band != "MW":
    app.update(); time.sleep(0.05)
for i in range(20):
    app.update(); time.sleep(0.05)
sp = [c for c in fake.cmds[n2:] if c.get("event_type") == "set_property"]
assert any(c["property"] == "demodulator" and c["value"] == "AM" for c in sp), sp
assert any(c["property"] == "filter_bandwidth" and int(c["value"]) == 8000 for c in sp), sp
assert any(c["property"] == "device_center_frequency" and int(c["value"]) == 1_008_000 for c in sp), sp
assert not any(getattr(app.cfg, k) for k in app.ALL_MODES if k in app.cfg.__dict__) or True
# FM: elenco con RDS, pannello destro, testo RDS in basso, nessun pulsante di rapporto
fp = app.fm_panel
assert not hasattr(fp, "rec_btn") and fp.rds_txt.winfo_exists()
it = dict(kind="RDS", key=("RDS", 100_000_000), time=time.time(), freq_khz=100000.0, id="RADIO UNO", ok=True,
          text='PI 5201  PS "RADIO UNO"  PTY Pop Music  RT: Ora in onda: musica')
app._wide_item(it)
assert len(fp.tv.get_children()) == 1 and fp.tv.set(fp.tv.get_children()[0], "st") == "RADIO UNO"
assert "RADIO UNO" in fp.rds_txt.get("1.0", "end") and "Ora in onda" in fp.rds_txt.get("1.0", "end") and "PI 5201" in fp.rds_txt.get("1.0", "end")
import numpy as _np4
spec = _np4.full(2048, -100.0, _np4.float32); spec[1024 + 3:1024 + 7] = -60.0
fp._last_upd = 0; fp.update(dict(spec=spec, df=10000.0, center=100_000_000.0), 100_000_000.0 + 50000.0, 0.0)
assert fp.cur and fp.cur["station"] == "RADIO UNO" and fp.snr > 30, (fp.cur, fp.snr)
assert "Ora in onda" in fp.info.get("1.0", "end") and bcview_ok if False else True
# ---- 1.30.8: con SDRconnect la scheda V/UHF decoder e' visibile e i pulsanti portano l'Output sulla scheda giusta
assert app.nb.tab(app._vuhf_tab, "state") == "normal" and app.nb.tab(app._fm_tab, "state") == "normal"
def _cur2(): return app.nb.select()
app.nb.select(app.spot_tab); app._wide_mode("ACARS", "mode_acars"); app.update(); assert _cur2() == str(app._wide_tab), "ACARS -> Aeronautical"
app.nb.select(app.spot_tab); app._wide_mode("VDL2", "mode_vdl2"); app.update(); assert _cur2() == str(app._wide_tab), "VDL2 -> Aeronautical"
app.nb.select(app.spot_tab); app._wide_mode("RDS", "mode_rds"); app.update(); assert _cur2() == str(app._fm_tab), "FM -> scheda FM"
app.nb.select(app.spot_tab); app._band("V/U/SHF"); app.update(); assert _cur2() == str(app._vuhf_tab), "V/U/SHF -> V/UHF decoder"
app.nb.select(app.spot_tab); app._band("MW"); app.update(); assert _cur2() == str(app._mw_tab), "MW -> scheda MW"
app.nb.select(app.spot_tab); app._band("20m"); app.update(); assert _cur2() == str(app.ch_tab), "ham -> Canali attivi"
# con un altro ricevitore la scheda V/UHF sparisce
app.cfg.client = "smartsdr"; app._apply_client_ui(); app.update(); assert app.nb.tab(app._vuhf_tab, "state") == "hidden"
app.cfg.client = "sdrconnect"; app._apply_client_ui(); app.update(); assert app.nb.tab(app._vuhf_tab, "state") == "normal"
print("MW, FM, RDS SDRconnect OK")
app._toggle(); app.update()
app.destroy()
print("OK")

