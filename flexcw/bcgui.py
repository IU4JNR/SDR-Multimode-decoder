"""Schede MW e FM: a sinistra l'elenco delle stazioni, a destra le informazioni sulla stazione ascoltata
(logo, dati, S-meter, S/N, SINPO). MW: registrazione di 20 s in MP3 e rapporto di ascolto via email.
FM: nessun invio di rapporto, in basso la decodifica RDS."""
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from . import bcview as bc
from .gui import BG, PANEL, PANEL2, FG, MUTED, ACCENT, GOOD, WARN, LINE, FONT, FONT_B, FONT_S, FONT_MONO

REC_SECONDS = 20.0


def open_mail(url):
    """Apre il programma di posta predefinito con la bozza (sostituibile nei test)."""
    return webbrowser.open(url)


def open_folder(path):
    """Apre la cartella con il file MP3, da trascinare nella bozza (sostituibile nei test)."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)                                    # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def info_box(title, text):
    from tkinter import messagebox
    messagebox.showinfo(title, text)


class SMeter(tk.Canvas):
    """Barra S-meter S1..S9, +20, +40 dB, con S/N a destra."""

    def __init__(self, master):
        super().__init__(master, height=34, bg=PANEL2, highlightthickness=0)
        self.dbm = None
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, dbm):
        self.dbm = dbm
        self.draw()

    def draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 120)
        x0, x1, y0, y1 = 8, w - 8, 4, 18
        self.create_rectangle(x0, y0, x1, y1, fill="#0b1118", outline=LINE)
        span = x1 - x0
        for i in range(1, 10):                                        # S1..S9: 9 tacche + 40 dB sopra S9
            x = x0 + span * i / 13.0
            self.create_line(x, y1, x, y1 + 3, fill=MUTED)
            if i % 2 == 1 or i == 9:
                self.create_text(x, y1 + 11, text=f"S{i}" if i < 9 else "S9", fill=MUTED, font=FONT_S)
        for k, db in enumerate((20, 40)):
            x = x0 + span * (9 + (k + 1) * 2) / 13.0
            self.create_line(x, y1, x, y1 + 3, fill=MUTED)
            self.create_text(x, y1 + 11, text=f"+{db}", fill=MUTED, font=FONT_S)
        if self.dbm is not None:
            s, over = bc.s_units(self.dbm)
            units = s + over / 10.0 if over else s              # +10 dB = 1 divisione e mezzo sull'ultimo tratto
            if over:
                pos = 9 + min(over, 40) / 20.0 * 2.0
            else:
                pos = float(s)
            xe = x0 + span * min(pos, 13.0) / 13.0
            col = GOOD if not over else WARN
            self.create_rectangle(x0 + 1, y0 + 1, max(x0 + 2, xe), y1 - 1, fill=col, outline="")


class BroadcastPanel(ttk.Frame):
    """kind = 'MW' (elenco EiBi per regione, rapporto di ascolto) oppure 'FM' (stazioni con RDS, decodifica RDS)."""

    def __init__(self, app, parent, kind):
        super().__init__(parent)
        self.app, self.kind = app, kind
        self.mw = kind == "MW"
        self.cache = bc.LogoCache()
        self.cache.on_ready = lambda n, p: setattr(self, "_logo_dirty", True)
        self._logo_dirty = False
        self._logo_img, self._logo_name = None, None
        self.rows = {}                      # iid -> dict(stazione)
        self.fm = {}                        # kHz -> dict(ps, pi, pty, rt)
        self._last_list = 0.0
        self._last_upd = 0.0
        self._smooth_dbm = None
        self._smooth_snr = None
        self._sinpo_auto = True
        self.rec = None
        self.cur = None                     # stazione corrente (dict) o None
        self.cands, self._pick, self._pick_khz = [], None, None     # MW: stazioni sulla frequenza e scelta manuale
        self.dbm = None
        self.snr = None
        self._build()

    # ------------------------------------------------------------------ costruzione
    def _build(self):
        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        self.pw = pw
        left = ttk.Frame(pw)
        right = ttk.Frame(pw)
        pw.add(left, weight=1)
        pw.add(right, weight=1)
        # ---- sinistra
        top = ttk.Frame(left, padding=(4, 3))
        top.pack(fill="x")
        if self.mw:
            ttk.Label(top, text="Regione").pack(side="left", padx=(0, 4))
            self.reg_vars = {}
            for r in bc.REGIONS:
                v = tk.BooleanVar(value=r in self.app.cfg.mw_regions.split(","))
                ttk.Checkbutton(top, text=r, variable=v, command=self._regions_changed).pack(side="left", padx=2)
                self.reg_vars[r] = v
            ttk.Button(top, text="Tutte", width=6, command=self._regions_all).pack(side="left", padx=(6, 0))
            ttk.Button(top, text="Importa MWLIST…", command=self.import_mwlist).pack(side="right")
            cols = (("khz", "kHz", 62, "e"), ("st", "Stazione", 190, "w"), ("lng", "Lng", 40, "center"),
                    ("reg", "Dest.", 54, "center"), ("utc", "UTC", 84, "center"), ("src", "Fonte", 70, "center"))
        else:
            ttk.Label(top, text="Stazioni FM con RDS decodificato").pack(side="left")
            ttk.Button(top, text="Pulisci", width=8, command=self.clear).pack(side="right")
            cols = (("khz", "MHz", 70, "e"), ("st", "Nome (PS)", 120, "w"), ("lng", "PI", 50, "center"),
                    ("reg", "Tipo", 150, "w"), ("utc", "UTC", 60, "center"))
        if self.mw:
            self.mwl_lbl = ttk.Label(left, text="", style="Muted.TLabel", padding=(6, 0))
            self.mwl_lbl.pack(fill="x")
        tv = ttk.Treeview(left, columns=[c[0] for c in cols], show="headings", height=4)
        for c, t, w, a in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor=a, stretch=(c == "st"))
        sb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("off", foreground=MUTED)
        tv.tag_configure("now", background="#0b6b3a", foreground="#ffffff")
        tv.bind("<Double-Button-1>", self._dbl)
        self.tv = tv
        # ---- destra
        if self.mw:
            bar = ttk.Frame(right, padding=(4, 3))
            bar.pack(fill="x")
            self.rec_btn = ttk.Button(bar, text="Registra 20 s e invia rapporto", command=self.start_report)
            self.rec_btn.pack(side="left")
            ttk.Label(bar, text="A:").pack(side="left", padx=(8, 2))
            self.to_var = tk.StringVar(value=self.app.cfg.report_email)
            ttk.Entry(bar, textvariable=self.to_var, width=24).pack(side="left")
            self.prog = ttk.Label(bar, text="", style="Muted.TLabel")
            self.prog.pack(side="left", padx=8)
        if self.mw:
            pf = ttk.Frame(right, padding=(6, 2))
            pf.pack(fill="x")
            ttk.Label(pf, text="Stazione").pack(side="left", padx=(0, 6))
            self.pick_box = ttk.Combobox(pf, state="disabled", values=[], width=60)
            self.pick_box.pack(side="left", fill="x", expand=True)
            self.pick_box.bind("<<ComboboxSelected>>", self._pick_changed)
            self.pick_lbl = ttk.Label(pf, text="", style="Muted.TLabel")
            self.pick_lbl.pack(side="left", padx=6)
        mid = ttk.Frame(right, padding=(6, 2))
        mid.pack(fill="x")
        self.logo = tk.Canvas(mid, width=150, height=84, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        self.logo.pack(side="left", padx=(0, 8))
        self.info = tk.Text(mid, height=5, wrap="word", state="disabled", bg=PANEL, fg=FG, relief="flat", highlightthickness=0,
                            font=FONT, borderwidth=0)
        self.info.pack(side="left", fill="both", expand=True)
        self.info.tag_configure("h", font=FONT_B, foreground=ACCENT)
        self.info.tag_configure("m", foreground=MUTED)
        self.smeter = SMeter(right)
        self.smeter.pack(fill="x", padx=6)
        row = ttk.Frame(right, padding=(6, 2))
        row.pack(fill="x")
        self.sn_lbl = ttk.Label(row, text="S/N  --", font=FONT_B)
        self.sn_lbl.pack(side="left")
        self.lvl_lbl = ttk.Label(row, text="", style="Muted.TLabel")
        self.lvl_lbl.pack(side="left", padx=10)
        ttk.Label(row, text="SINPO").pack(side="left", padx=(16, 4))
        self.sinpo_var = tk.StringVar(value="")
        e = ttk.Entry(row, textvariable=self.sinpo_var, width=7, justify="center", font=FONT_MONO)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda ev: setattr(self, "_sinpo_auto", False))
        self.auto_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Auto (dalle misure)", variable=self.auto_var, command=self._auto_changed).pack(side="left", padx=8)
        if not self.mw:
            ttk.Label(right, text="RDS", style="Muted.TLabel", padding=(8, 4, 0, 0)).pack(fill="x")
            fr = ttk.Frame(right)
            fr.pack(fill="both", expand=True, padx=6, pady=(0, 4))
            self.rds_txt = tk.Text(fr, height=4, wrap="word", state="disabled", bg="#000000", fg="#ffffff",
                                   relief="flat", font=FONT_MONO, borderwidth=0, highlightthickness=0)
            sbr = ttk.Scrollbar(fr, orient="vertical", command=self.rds_txt.yview)
            self.rds_txt.configure(yscrollcommand=sbr.set)
            sbr.pack(side="right", fill="y")
            self.rds_txt.pack(fill="both", expand=True)
            self.rds_txt.tag_configure("ps", foreground="#ffd479", font=("Consolas", 12, "bold"))
            self.rds_txt.tag_configure("rt", foreground="#cfe8ff")
        self._draw_logo(None)
        self._show_info(None)

    # ------------------------------------------------------------------ elenco
    def regions(self):
        return {r for r, v in self.reg_vars.items() if v.get()} if self.mw else set()

    def _regions_changed(self):
        self.app.cfg.mw_regions = ",".join(sorted(self.regions()))
        self.app.cfg.save()
        self.refresh_list(force=True)

    def _regions_all(self):
        for v in self.reg_vars.values():
            v.set(False)
        self._regions_changed()

    def refresh_list(self, force=False, now=None):
        if not self.mw:
            return
        t = time.time() if now is None else now
        if not force and t - self._last_list < 20.0:
            return
        self._last_list = t
        from . import eibi, mwlist
        use = bool(self.app.cfg.eibi_enabled and len(eibi.DB))
        st = bc.stations_all(eibi.DB if use else None, mwlist.DB, bc.MW_LO, bc.MW_HI, t, self.regions(),
                             self.app.cfg.eibi_mode != "tutte", use_eibi=use)
        info = f"MWLIST: {len(mwlist.DB)} stazioni  ·  {mwlist.saved_info()}" if len(mwlist.DB) else \
            "MWLIST non importato: elenco solo da EiBi (pulsante «Importa MWLIST…»)"
        self.mwl_lbl.configure(text=info)
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        for s in st:
            utc = s["utc"] if "utc" in s else ("" if s["t1"] == 0 and s["t2"] == 1440 else
                                               f"{s['t1'] // 60:02d}{s['t1'] % 60:02d}-{s['t2'] // 60:02d}{s['t2'] % 60:02d}")
            iid = self.tv.insert("", "end", values=(f"{s['khz']:g}", s["station"], s["lng"], s["region"] or s["target"], utc, s.get("src", "")),
                                 tags=() if s["active"] else ("off",))
            self.rows[iid] = s
        self._mark_current()

    def _mark_current(self):
        vfo = getattr(self, "_vfo_khz", None)
        for iid in self.tv.get_children():
            tags = [x for x in self.tv.item(iid, "tags") if x != "now"]
            k = self._row_khz(iid)
            if vfo is not None and k is not None and abs(k - vfo) < 0.6:
                tags.append("now")
            self.tv.item(iid, tags=tags)

    def _row_khz(self, iid):
        if self.mw:
            s = self.rows.get(iid)
            return s["khz"] if s else None
        f = self.tv.set(iid, "khz")
        try:
            return float(f) * 1000.0
        except ValueError:
            return None

    def _dbl(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        k = self._row_khz(sel[0])
        if k is None:
            return
        (self.app._mw_tune if self.mw else self.app._fm_tune)(k)

    def import_mwlist(self):
        """Sceglie il file userlist1.csv scaricato da fmscan.org e lo importa (copia conservata)."""
        from tkinter import filedialog
        from . import mwlist
        p = filedialog.askopenfilename(title="File MWLIST (userlist1.csv da fmscan.org)",
                                       filetypes=[("CSV / testo", "*.csv *.txt"), ("Tutti i file", "*.*")])
        if p:
            self.load_mwlist_file(p)

    def load_mwlist_file(self, p):
        from . import mwlist
        try:
            n = mwlist.import_file(p)
        except Exception as e:
            info_box("MWLIST", f"Importazione non riuscita:\n{e}")
            return False
        self.refresh_list(force=True)
        info_box("MWLIST", f"Importate {n} stazioni LW/MW. Una copia e' conservata e si usa ai prossimi avvii.\n"
                           "Il file e' per uso personale: non e' incluso nel programma ne' ridistribuito.")
        return True

    def clear(self):
        self.fm.clear()
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        if not self.mw:
            self.rds_txt.configure(state="normal")
            self.rds_txt.delete("1.0", "end")
            self.rds_txt.configure(state="disabled")

    # ------------------------------------------------------------------ RDS (FM)
    RDS_RE_PI = re.compile(r"PI ([0-9A-Fa-f]{4})")
    RDS_RE_PS = re.compile(r'PS "(.*?)"')
    RDS_RE_PTY = re.compile(r"PTY (.+?)(?=  RT: |$)")
    RDS_RE_RT = re.compile(r"RT: (.*)$")

    def rds_item(self, it):
        if self.mw or it.get("kind") != "RDS":
            return
        txt = it.get("text", "")
        g = lambda rx: (rx.search(txt).group(1) if rx.search(txt) else "")
        khz = float(it["freq_khz"])
        d = self.fm.setdefault(khz, dict(ps="", pi="", pty="", rt="", t=0.0))
        d.update(pi=g(self.RDS_RE_PI) or d["pi"], ps=g(self.RDS_RE_PS).strip() or d["ps"],
                 pty=g(self.RDS_RE_PTY) or d["pty"], rt=g(self.RDS_RE_RT).strip() or d["rt"], t=it.get("time", time.time()))
        iid = None
        for i in self.tv.get_children():
            if abs((self._row_khz(i) or 0) - khz) < 1.0:
                iid = i
        vals = (f"{khz / 1000.0:.2f}", d["ps"] or "…", d["pi"], d["pty"], time.strftime("%H:%M", time.gmtime(d["t"])))
        if iid:
            self.tv.item(iid, values=vals)
        else:
            self.tv.insert("", "end", values=vals)
        self._rds_log(khz, d)
        self._mark_current()
        self._logo_dirty = True

    def _rds_log(self, khz, d):
        t = self.rds_txt
        t.configure(state="normal")
        t.delete("1.0", "end")
        for k in sorted(self.fm, key=lambda k: -self.fm[k]["t"])[:30]:
            x = self.fm[k]
            t.insert("end", f"{k / 1000.0:7.2f} MHz  ", "rt")
            t.insert("end", f"{x['ps'] or '--------':8}", "ps")
            t.insert("end", f"  PI {x['pi']}  {x['pty']}\n", "rt")
            if x["rt"]:
                t.insert("end", f"          {x['rt']}\n", "rt")
        t.configure(state="disabled")

    # ------------------------------------------------------------------ stazione corrente, misure, logo
    def _auto_changed(self):
        self._sinpo_auto = bool(self.auto_var.get())

    @staticmethod
    def cand_label(d):
        utc = d.get("utc") if "utc" in d else ("" if d["t1"] == 0 and d["t2"] == 1440 else
                                               f"{d['t1'] // 60:02d}{d['t1'] % 60:02d}-{d['t2'] // 60:02d}{d['t2'] % 60:02d}")
        parts = [d["station"], d.get("loc") or "", d.get("lng") or "", (str(utc) or "24h"),
                 "in onda" if d["active"] else "non in onda"]
        return "  ·  ".join(p for p in parts if p)

    def candidates(self, khz, now=None):
        """Tutte le stazioni (EiBi + MWLIST) sulla frequenza sotto il VFO (entro 0,6 kHz), quelle in onda per prime."""
        from . import eibi, mwlist
        t = time.time() if now is None else now
        use = bool(self.app.cfg.eibi_enabled and len(eibi.DB))
        c = bc.stations_all(eibi.DB if use else None, mwlist.DB, khz - 0.6, khz + 0.6, t, None, False, use_eibi=use)
        want = self.regions()
        c.sort(key=lambda d: (bool(want) and d["region"] not in want, not d["active"], abs(d["khz"] - khz), d["station"]))
        return c

    def _pick_index(self):
        """Indice della stazione scelta a mano (riconosciuta per nome e localita', non per posizione: l'ordine cambia
        con l'ora); 0 se nessuna scelta."""
        if self._pick is not None:
            for i, d in enumerate(self.cands):
                if (d["station"], d.get("loc") or "") == self._pick:
                    return i
        return 0

    def _pick_changed(self, _e=None):
        i = self.pick_box.current()
        if 0 <= i < len(self.cands):
            d = self.cands[i]
            self._pick = (d["station"], d.get("loc") or "")
            self._last_upd = 0.0

    def station_at(self, khz):
        """Stazione sotto il VFO: MW da EiBi, FM da RDS (nome PS)."""
        if self.mw:
            self.cands = self.candidates(khz) if khz else []
            if not self.cands:
                return None
            return self.cands[self._pick_index()]
        best = None
        for k, d in self.fm.items():
            if abs(k - khz) < 60.0 and (best is None or abs(k - khz) < abs(best[0] - khz)):
                best = (k, d)
        if best is None:
            return None
        k, d = best
        return dict(khz=k / 1000.0, station=d["ps"] or d["pi"], pi=d["pi"], pty=d["pty"], rt=d["rt"])

    def update(self, snap, vfo_hz, dbm_offset=0.0, now=None):
        """Chiamata a ogni tick: aggiorna stazione corrente, S-meter, S/N, SINPO proposto e logo."""
        t = time.time() if now is None else now
        if t - self._last_upd < 0.4:
            return
        self._last_upd = t
        self._vfo_khz = vfo_hz / 1000.0 if vfo_hz else None
        if self.mw:
            self.refresh_list(now=t)
        if self.mw and (self._pick_khz is None or self._vfo_khz is None or abs((self._vfo_khz or 0) - self._pick_khz) > 0.6):
            self._pick, self._pick_khz = None, self._vfo_khz                 # frequenza cambiata: si riparte dalla prima (in onda)
        st = self.station_at(self._vfo_khz) if self._vfo_khz else None
        if self.mw:
            labels = [self.cand_label(d) for d in self.cands]
            if list(self.pick_box.cget("values")) != labels:
                self.pick_box.configure(values=labels)
            self.pick_box.configure(state="readonly" if len(labels) > 1 else "disabled")
            if labels:
                self.pick_box.current(self._pick_index())
            else:
                self.pick_box.set("")
            self.pick_lbl.configure(text=f"{len(labels)} su questa frequenza" if len(labels) > 1 else "")
        if st != self.cur:
            self.cur = st
            self._show_info(st)
            self._mark_current()
        if st is not None and self._logo_name != st.get("station"):
            self._draw_logo(st)
        elif self._logo_dirty:
            self._draw_logo(self.cur)
        if snap and vfo_hz:
            bw = bc.MW_FILTER_HZ if self.mw else 200000.0
            m = bc.measure(snap["spec"], snap["df"], snap["center"], vfo_hz, bw)
            if m:
                pk, nz, snr = m
                dbm = pk + dbm_offset
                a = 0.4
                self._smooth_dbm = dbm if self._smooth_dbm is None else (1 - a) * self._smooth_dbm + a * dbm
                self._smooth_snr = snr if self._smooth_snr is None else (1 - a) * self._smooth_snr + a * snr
                self.dbm, self.snr = self._smooth_dbm, self._smooth_snr
        self.smeter.set(self.dbm)
        if self.dbm is not None:
            self.sn_lbl.configure(text=f"S/N  {self.snr:.0f} dB")
            self.lvl_lbl.configure(text=f"{bc.s_text(self.dbm)}  ({self.dbm:.0f} dBm)")
            if self._sinpo_auto and self.auto_var.get():
                self.sinpo_var.set(bc.sinpo_suggest(self.snr, self.dbm))
        self._rec_progress()

    def _show_info(self, st):
        t = self.info
        t.configure(state="normal")
        t.delete("1.0", "end")
        if st is None:
            t.insert("end", "Nessuna stazione riconosciuta sotto il cursore\n", "m")
            t.insert("end", "Sintonizza una frequenza dall'elenco (doppio clic) o dal panadapter." if self.mw else
                     "Sintonizza una stazione FM: il nome compare appena il RDS e' decodificato.", "m")
        elif self.mw:
            t.insert("end", f"{st['station']}\n", "h")
            t.insert("end", f"{st['khz']:g} kHz  ·  {st['lng']}  ·  {bc.REGION_NAMES.get(st['region'], st['target'])}\n")
            utc = (st["utc"] + " UTC" if st.get("utc") else "tutto il giorno") if "utc" in st else \
                ("tutto il giorno" if st["t1"] == 0 and st["t2"] == 1440 else
                 f"{st['t1'] // 60:02d}{st['t1'] % 60:02d}-{st['t2'] // 60:02d}{st['t2'] % 60:02d} UTC")
            t.insert("end", f"Paese (ITU): {st.get('itu') or st.get('country', '')}  ·  {utc}  ·  {'in onda' if st['active'] else 'non in onda ora'}\n")
            if st.get("dist") is not None:
                t.insert("end", f"Distanza {st['dist']:g} km  ·  azimut {st.get('az') or 0:g}°\n")
            if st.get("loc") or st.get("power"):
                pw = f"  ·  {st['power']:g} kW" if st.get("power") else ""
                t.insert("end", f"Trasmettitore: {st.get('loc', '')} ({st.get('country', '')}){pw}\n")
            if st.get("remarks"):
                t.insert("end", f"Note: {st['remarks']}\n", "m")
            if st.get("src"):
                t.insert("end", f"Fonte: {st['src']}\n", "m")
        else:
            t.insert("end", f"{st['station'] or '—'}   {st['khz']:.2f} MHz\n", "h")
            t.insert("end", f"PI {st['pi']}  ·  {st['pty']}\n")
            if st.get("rt"):
                t.insert("end", f"{st['rt']}\n", "m")
        t.configure(state="disabled")

    def _draw_logo(self, st):
        name = (st or {}).get("station") or ""
        self._logo_name = name or None
        self._logo_dirty = False
        c = self.logo
        c.delete("all")
        self._logo_img = None
        if not name:
            c.create_text(75, 42, text="logo", fill=MUTED, font=FONT_S)
            return
        p = self.cache.get(name) if (self.mw or len(name) > 3) else None
        if p:
            try:
                img = tk.PhotoImage(file=p)
                w, h = img.width(), img.height()
                k = max(1, -(-w // 146), -(-h // 80))                  # riduzione intera: sta nel riquadro 150x84
                if k > 1:
                    img = img.subsample(k, k)
                self._logo_img = img
                c.create_image(75, 42, image=img)
                return
            except tk.TclError:
                pass
        bgc, fgc = bc.placeholder_colors(name)                          # segnaposto colorato (logo non disponibile)
        c.create_rectangle(4, 4, 146, 80, fill=bgc, outline="")
        c.create_text(75, 36, text=bc.initials(name), fill=fgc, font=("Segoe UI", 22, "bold"))
        c.create_text(75, 66, text=name[:22], fill=fgc, font=FONT_S)

    # ------------------------------------------------------------------ registrazione e rapporto (solo MW)
    def start_report(self):
        app = self.app
        if self.rec is not None:
            return
        eng = app.ctl.engine if app.ctl.connected else None
        vfo = self._vfo_khz * 1000.0 if getattr(self, "_vfo_khz", None) else None
        if eng is None or not vfo:
            app._log("Rapporto di ascolto: collegati alla radio e sintonizza una stazione")
            return
        if getattr(app.ctl, "stream_mode", "full") == "compact":
            app._log("Rapporto di ascolto: con il flusso IQ Compact non c'e' audio da registrare; scegli IQ Full o Lite")
            return
        if self.sinpo_var.get().strip() and not bc.sinpo_valid(self.sinpo_var.get()):
            app._log("SINPO non valido: servono cinque cifre da 1 a 5 (es. 43433)")
            return
        if not self.to_var.get().strip():
            app._log("Scrivi l'indirizzo email di destinazione nel campo «A:»")
            return
        self.rec = bc.AmRecorder(eng.fs, vfo, REC_SECONDS)
        self._rec_station = dict(self.cur) if self.cur else None
        self._rec_khz = vfo / 1000.0
        self._rec_t0 = time.time()
        self._rec_meas = []
        eng.iq_tap = self.rec.feed
        self.rec_btn.configure(state="disabled")
        app._log(f"Registrazione di {REC_SECONDS:g} s su {self._rec_khz:g} kHz")

    def _rec_progress(self):
        r = self.rec
        if r is None:
            return
        if self.dbm is not None:
            self._rec_meas.append((self.dbm, self.snr))
        if not r.done:
            self.prog.configure(text=f"registrazione {r.progress * REC_SECONDS:.0f}/{REC_SECONDS:g} s")
            return
        eng = self.app.ctl.engine
        if eng is not None:
            eng.iq_tap = None
        self.rec = None
        self.prog.configure(text="codifica MP3…")
        threading.Thread(target=self._finish_report, args=(r,), daemon=True).start()

    def _finish_report(self, r):
        app = self.app
        try:
            pcm, rate = r.audio()
            st = self._rec_station
            name = st["station"] if st else f"{self._rec_khz:g} kHz"
            path = bc.report_paths(name, self._rec_khz)
            bc.save_mp3(path, pcm, rate)
            ms = self._rec_meas
            dbm = sum(m[0] for m in ms) / len(ms) if ms else self.dbm
            snr = sum(m[1] for m in ms) / len(ms) if ms else self.snr
            sinpo = self.sinpo_var.get().strip() or bc.sinpo_suggest(snr, dbm)
            subj, body = bc.report_texts(name, self._rec_khz, sinpo, app.cfg.my_call, app.cfg.my_grid, snr_db=snr, dbm=dbm,
                                         mp3_name=os.path.basename(path), lang="en" if app.cfg.ui_lang == "en" else "it")
            to = self.to_var.get().strip()
            app.cfg.report_email = to
            app.cfg.save()
            url = bc.mailto_url(to, subj, body)
            app.q.put(("bcreport", dict(path=path, url=url, sinpo=sinpo, name=name)))
        except Exception as e:
            app.q.put(("log", f"Rapporto di ascolto non riuscito: {e}"))
            app.q.put(("bcdone", None))

    def report_ready(self, d):
        """Nel thread della GUI: apre la bozza email e la cartella con l'MP3 da allegare."""
        self.prog.configure(text="")
        self.rec_btn.configure(state="normal")
        self.app._log(f"Rapporto pronto: {d['path']}  (SINPO {d['sinpo']})")
        open_mail(d["url"])
        open_folder(os.path.dirname(d["path"]))
        info_box("Rapporto di ascolto",
                 self.app._L(f"Si e' aperta la bozza email con il SINPO {d['sinpo']}.\n\nTrascina nella bozza il file MP3 "
                             f"dalla cartella che si e' aperta (le email aperte da un programma non accettano allegati "
                             f"automatici):\n{os.path.basename(d['path'])}",
                             f"The e-mail draft is open with SINPO {d['sinpo']}.\n\nDrag the MP3 file from the folder that "
                             f"just opened into the draft (a mail program cannot receive attachments automatically):\n"
                             f"{os.path.basename(d['path'])}"))
