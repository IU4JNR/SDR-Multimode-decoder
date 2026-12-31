"""Interfaccia Tk: tema scuro, spettro + waterfall, spot DX con filtri, sintonia con doppio clic."""
import queue
from collections import deque
import re
import threading
import os
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser
import tkinter.font as tkfont

import numpy as np

from . import __version__, APP_NAME
from .i18n import tr
from .rbn import RbnClient, CONTINENTS, CONT_NAMES, parse_conts, passes as rbn_passes
from .app import Controller
from .bands import (band_of, BAND_ORDER, MODES, MODE_LABELS, default_plan, default_dig_plan, clean_plan, describe_ranges,
                    active_plan)
from .config import Config
from .dxcc import Dxcc
from .flags import flag as flag_of
import json
from .flexapi import discover
from .spots import CALL_RE
from .lexicon import resegment_text, set_master
from .master import MasterDB
from .logbook import WorkedDB, export_csv, export_adif, NEW_DXCC, NEW_BAND, WORKED, STATUS_LABEL

REFRESH_MS = 200

# --- colori (tema scuro) ---
BG = "#10151c"
PANEL = "#171d26"
PANEL2 = "#1f2733"
FG = "#e6edf3"
MUTED = "#8b98a5"
ACCENT = "#4cc2ff"
GOOD = "#3fb950"
WARN = "#e3b341"
ORANGE = "#ff9f0a"
# bande radioamatoriali HF (kHz): servono a distinguere i segnali "fuori banda" per i nominativi sul panadapter
HAM_BANDS_KHZ = ((1810, 2000), (3500, 3800), (7000, 7200), (10100, 10150), (14000, 14350), (18068, 18168),
                 (21000, 21450), (24890, 24990), (28000, 29700))
BW_CHOICES = (50, 150, 250, 350, 500)    # larghezze del filtro di decodifica CW (Hz)
VFO_COL = "#ffffff"       # testo della frequenza del VFO
VFO_LINE = "#6a727e"      # linea sottile del VFO: bianco molto trasparente
BAD = "#f85149"
LINE = "#2d3745"

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_S = ("Segoe UI", 8)
FONT_MONO = ("Consolas", 10)


def _make_lut():
    stops = [(0.0, (6, 8, 24)), (0.22, (18, 36, 130)), (0.45, (0, 160, 200)),
             (0.65, (70, 200, 90)), (0.82, (240, 220, 40)), (1.0, (255, 70, 40))]
    xs = np.linspace(0, 1, 256)
    lut = np.zeros((256, 3), np.uint8)
    for c in range(3):
        lut[:, c] = np.interp(xs, [s[0] for s in stops], [s[1][c] for s in stops])
    return lut


LUT = _make_lut()


def _lut_from(stops):
    xs = np.linspace(0, 1, 256)
    lut = np.zeros((256, 3), np.uint8)
    for c in range(3):
        lut[:, c] = np.interp(xs, [s[0] for s in stops], [s[1][c] for s in stops])
    return lut


# palette del waterfall (scelta nel menu Palette della barra e nelle Impostazioni)
PALETTES = {
    "Classica": LUT,
    "Scala di grigi": _lut_from([(0.0, (0, 0, 0)), (1.0, (255, 255, 255))]),
    "Fuoco": _lut_from([(0.0, (0, 0, 0)), (0.3, (120, 10, 0)), (0.6, (230, 80, 0)), (0.85, (255, 210, 40)), (1.0, (255, 255, 230))]),
    "Ghiaccio": _lut_from([(0.0, (0, 4, 16)), (0.4, (0, 60, 160)), (0.75, (60, 190, 255)), (1.0, (240, 252, 255))]),
    "Fosforo verde": _lut_from([(0.0, (0, 8, 0)), (0.5, (0, 120, 20)), (0.85, (60, 255, 80)), (1.0, (220, 255, 220))]),
    "Arcobaleno": _lut_from([(0.0, (48, 18, 59)), (0.2, (70, 120, 250)), (0.4, (30, 220, 200)), (0.6, (130, 250, 80)),
                             (0.8, (250, 190, 40)), (1.0, (200, 30, 10))]),
}
# colore della traccia del panadapter
PAN_COLORS = {"Ciano": "#4cc2ff", "Verde": "#3fb950", "Giallo": "#e3b341", "Arancio": "#ff9f0a", "Rosa": "#ff7ab6",
              "Bianco": "#e6edf3"}


def apply_theme(root):
    root.configure(bg=BG)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL2, font=FONT,
                 bordercolor=LINE, lightcolor=PANEL2, darkcolor=PANEL2, troughcolor=PANEL)
    st.configure("TFrame", background=BG)
    st.configure("Panel.TFrame", background=PANEL)
    st.configure("TLabel", background=BG, foreground=FG)
    st.configure("Muted.TLabel", foreground=MUTED)
    st.configure("Panel.TLabel", background=PANEL)
    st.configure("TButton", background=PANEL2, foreground=FG, padding=(10, 4), borderwidth=1)
    st.map("TButton", background=[("active", "#2b3748"), ("pressed", "#34455b")],
           foreground=[("disabled", MUTED)])
    st.configure("Accent.TButton", background="#1f6feb", foreground="white", font=FONT_B)
    st.map("Accent.TButton", background=[("active", "#388bfd"), ("pressed", "#1158c7")])
    st.configure("Band.TButton", padding=(7, 3), font=FONT)
    st.configure("BandOn.TButton", padding=(7, 3), font=FONT_B, background="#1f6feb", foreground="white")
    st.map("BandOn.TButton", background=[("active", "#388bfd")])
    st.configure("BandGreen.TButton", padding=(7, 3), font=FONT_B, background="#2ea043", foreground="white")
    st.map("BandGreen.TButton", background=[("active", "#3fb950")])
    st.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=PANEL2,
                 indicatorforeground=FG, bordercolor=LINE)
    st.map("TCheckbutton", background=[("active", BG)], foreground=[("active", FG)],
           indicatorbackground=[("selected", "#1f6feb"), ("!selected", PANEL2)])
    st.configure("TRadiobutton", background=BG, foreground=FG, indicatorbackground=PANEL2,
                 indicatorforeground=FG, bordercolor=LINE)
    st.map("TRadiobutton", background=[("active", BG)],
           indicatorbackground=[("selected", "#1f6feb"), ("!selected", PANEL2)])
    st.configure("TEntry", fieldbackground=PANEL2, foreground=FG, insertcolor=FG)
    st.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=FG,
                 arrowcolor=FG, selectbackground=PANEL2, selectforeground=FG)
    st.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", FG)])
    st.configure("TSpinbox", fieldbackground=PANEL2, foreground=FG, arrowcolor=FG, background=PANEL2)
    st.configure("TNotebook", background=BG, borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG)
    st.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(14, 6), font=FONT,
                 bordercolor=BG, lightcolor=PANEL, darkcolor=PANEL)
    st.map("TNotebook.Tab", bordercolor=[("selected", BG)], lightcolor=[("selected", PANEL2)],
           darkcolor=[("selected", PANEL2)])
    st.map("TNotebook.Tab", background=[("selected", PANEL2)], foreground=[("selected", FG)])
    st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=26,
                 borderwidth=0, font=FONT)
    st.map("Treeview", background=[("selected", "#1f4a7a")], foreground=[("selected", "white")])
    st.configure("Treeview.Heading", background=PANEL2, foreground=FG, font=FONT_B, relief="flat",
                 padding=(6, 4))
    st.map("Treeview.Heading", background=[("active", "#2b3748")])
    st.configure("TLabelframe", background=BG, bordercolor=LINE)
    st.configure("TLabelframe.Label", background=BG, foreground=MUTED)
    st.configure("TPanedwindow", background=BG)
    for sb in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        st.configure(sb, background="#2b3748", troughcolor=PANEL, bordercolor=PANEL, arrowcolor=FG,
                     lightcolor="#2b3748", darkcolor="#2b3748", gripcount=0)
        st.map(sb, background=[("active", "#3a4a60")])
    # menu a tendina (anche i sottomenu): sfondo scuro, testo chiaro, voce attiva blu scuro (non bianco)
    for k, v in (("background", PANEL2), ("foreground", FG), ("activeBackground", "#1f4a7a"), ("activeForeground", "#ffffff"),
                 ("disabledForeground", MUTED), ("selectColor", ACCENT), ("borderWidth", 1), ("relief", "flat")):
        root.option_add("*Menu." + k, v)
    st.map("TMenubutton", background=[("pressed", "#1f4a7a"), ("active", "#2a3a4d")], foreground=[("pressed", "#ffffff"), ("active", "#ffffff")],
           bordercolor=[("pressed", ACCENT)])
    root.option_add("*TCombobox*Listbox.background", PANEL2)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", "#1f4a7a")


# ============================================================ spettro + waterfall
class SpectrumView(ttk.Frame):
    """Spettro e waterfall zoomati sulla finestra di decodifica (mai oltre il bandplan)."""

    MIN_H = 50

    @property
    def SPEC_H(self):
        return max(self.spec.winfo_height(), self.MIN_H)

    @property
    def WF_H(self):
        return max(self.wf.winfo_height(), self.MIN_H)

    def __init__(self, master, on_tune, on_motion):
        super().__init__(master)
        self.on_tune, self.on_motion = on_tune, on_motion
        self.rbn_marks = []
        self.eibi_fn = None           # callback(lo_khz, hi_khz) -> [(kHz, testo, in_onda)]: emittenti broadcast EiBi
        self.hfdl_bands = []          # HFDL multicanale: (f_basso, f_alto) Hz di ogni canale pubblicato
        self.lut = LUT
        self.pan_col = ACCENT
        self.call_label = None        # callback(canale) -> (nominativo, verde) o None
        self.vfo_band = None          # (f_basso, f_alto) Hz: larghezza di banda del modo selezionato
        self.vfo_hz = None            # frequenza esatta dello slice attivo
        # panadapter e waterfall stanno in un pannello con separatore trascinabile
        self.pw = tk.PanedWindow(self, orient="vertical", sashwidth=6, sashrelief="flat",
                                 bg="#2a3340", borderwidth=0)
        self.pw.pack(fill="both", expand=True)
        self.spec = tk.Canvas(self.pw, height=150, bg="#0c1016", highlightthickness=0)
        self.wf = tk.Canvas(self.pw, height=170, bg="#000000", highlightthickness=0)
        self.show_spec = self.show_wf = True
        self.pw.add(self.spec, minsize=self.MIN_H, stretch="always")
        self.pw.add(self.wf, minsize=self.MIN_H, stretch="always")
        for cv in (self.spec, self.wf):
            cv.bind("<Double-Button-1>", self._dbl)
            cv.bind("<ButtonRelease-1>", self._click)
            cv.bind("<Motion>", self._motion)
            cv.bind("<Button-3>", self._ctx)
            cv.bind("<MouseWheel>", self._wheel)
            cv.bind("<Button-4>", self._wheel)
            cv.bind("<Button-5>", self._wheel)
            cv.bind("<ButtonPress-1>", self._press)
            cv.bind("<B1-Motion>", self._drag)
        self.zoom = None             # (lo, hi) Hz della finestra ingrandita; None = tutta
        self.full = (0.0, 1.0)
        self.hist = deque(maxlen=400)
        self.hist_key = None
        self.need_replay = False
        self._drag0 = None
        self.lo_db, self.hi_db = -110.0, -70.0
        self.key = None
        self.win = (0.0, 1.0)
        self.W = 1
        self.img = None
        self.photo = None
        self.mask = None
        self.idx = None
        self.msg = "Non connesso"

    # ------------------------------------------------------------------ util
    def set_palettes(self, wf_name, pan_name):
        """Cambia palette del waterfall e colore della traccia del panadapter; il waterfall si ridisegna dalla cronologia."""
        self.lut = PALETTES.get(wf_name, LUT)
        self.pan_col = PAN_COLORS.get(pan_name, ACCENT)
        self.need_replay = True

    def set_visible(self, spec, wf):
        """Mostra/nasconde panadapter e waterfall."""
        for cv, want, cur in ((self.spec, spec, self.show_spec), (self.wf, wf, self.show_wf)):
            if want and not cur:
                self.pw.add(cv, minsize=self.MIN_H, stretch="always")
            elif cur and not want:
                self.pw.forget(cv)
        # l'ordine resta panadapter sopra, waterfall sotto
        if spec and wf:
            self.pw.forget(self.wf)
            self.pw.add(self.wf, minsize=self.MIN_H, stretch="always")
        self.show_spec, self.show_wf = spec, wf
        self.key = None

    def _freq_at(self, x):
        lo, hi = self.win
        return lo + max(0.0, min(1.0, x / max(self.W, 1))) * (hi - lo)

    on_call_click = None

    def _click(self, ev):
        """Clic (senza trascinare) su un nominativo del panadapter: avvisa la finestra per evidenziarlo in Spot DX."""
        d0 = getattr(self, "_drag0", None)
        if d0 and abs(ev.x - d0[0]) > 4:
            return
        for x0, y0, x1, y1, call in getattr(self, "_hits", ()):
            if x0 - 3 <= ev.x <= x1 + 3 and y0 - 3 <= ev.y <= y1 + 3 and self.on_call_click:
                self.on_call_click(call)
                return

    def _dbl(self, ev):
        if self.key:
            self.on_tune(self._freq_at(ev.x) / 1000.0)

    def _motion(self, ev):
        if self.key:
            self.on_motion(self._freq_at(ev.x) / 1000.0)

    MIN_SPAN = 1000.0

    def zoom_by(self, k, anchor=None):
        """k < 1 ingrandisce, k > 1 riduce; anchor = frequenza (Hz) che resta ferma."""
        lo, hi = self.win
        flo, fhi = self.full
        if anchor is None:
            anchor = 0.5 * (lo + hi)
        span = (hi - lo) * k
        if span >= (fhi - flo) * 0.999:
            self.zoom = None
            return
        span = max(span, self.MIN_SPAN)
        r = (anchor - lo) / max(hi - lo, 1.0)
        nlo = anchor - r * span
        self.zoom = (nlo, nlo + span)

    def reset_zoom(self):
        self.zoom = None

    def _wheel(self, ev):
        if not self.key:
            return
        up = getattr(ev, "num", 0) == 4 or getattr(ev, "delta", 0) > 0
        self.zoom_by(0.75 if up else 1.0 / 0.75, self._freq_at(ev.x))

    def _press(self, ev):
        self._drag0 = (ev.x, self.win) if self.key else None

    def _drag(self, ev):
        """Trascinando col tasto sinistro si sposta la finestra ingrandita."""
        if not self.zoom or not self._drag0:
            return
        x0, (lo0, hi0) = self._drag0
        d = (x0 - ev.x) / max(self.W, 1) * (hi0 - lo0)
        self.zoom = (lo0 + d, hi0 + d)

    on_context = None

    def _ctx(self, ev):
        """Tasto destro: apre la finestra di decodifica del segnale sotto il cursore."""
        if self.key and self.on_context:
            self.on_context(self._freq_at(ev.x))

    def show_message(self, text):
        self.msg = text
        self.key = None
        for cv in (self.spec, self.wf):
            cv.delete("all")
        w = max(self.spec.winfo_width(), 300)
        self.spec.create_text(w / 2, self.SPEC_H / 2, text=text, fill=MUTED, font=("Segoe UI", 12))

    @staticmethod
    def _window(snap):
        c, fs = snap["center"], snap["fs"]
        rg = snap["ranges"]
        if snap.get("wide"):                                  # V/U/SHF: tutta la banda IQ come SDRconnect
            return c - fs / 2.0, c + fs / 2.0
        if rg:
            lo, hi = min(a for a, b in rg), max(b for a, b in rg)
            pad = max((hi - lo) * 0.02, 300.0)
            lo, hi = lo - pad, hi + pad
        else:
            lo, hi = c - fs * 0.46, c + fs * 0.46
        return max(lo, c - fs * 0.48), min(hi, c + fs * 0.48)

    def _cols(self, row):
        """Riduce la riga di spettro a una colonna per pixel mantenendo i picchi (max)."""
        return np.maximum.reduceat(row, self.idx)[:self.W]

    def _reset(self, snap, lo, hi, W):
        self.win, self.W = (lo, hi), W
        N, df, c = snap["N"], snap["df"], snap["center"]
        edges = lo + np.arange(W + 1) * (hi - lo) / W
        self.idx = np.clip(np.floor((edges - c) / df + N / 2).astype(np.int64), 0, N - 1)
        self.img = np.zeros((self.WF_H, W, 3), np.uint8)
        # colonne fuori dalle finestre di decodifica: attenuate
        rg = snap["ranges"]
        cols = lo + (np.arange(W) + 0.5) * (hi - lo) / W
        if rg is None:
            ok = np.ones(W, bool)
        else:
            ok = np.zeros(W, bool)
            for a, b in rg:
                ok |= (cols >= a) & (cols <= b)
        self.mask = np.where(ok, 1.0, 0.3).astype(np.float32)[None, :, None]
        self.ok_cols = ok

    # ----------------------------------------------------------------- draw
    def update(self, snap, rows):
        W = max(self.pw.winfo_width(), 300)
        lo, hi = self._window(snap)
        if abs(lo - self.full[0]) > 1000 or abs(hi - self.full[1]) > 1000:
            self.zoom = None                          # cambio banda/finestra: torna alla vista intera
        self.full = (lo, hi)
        if self.zoom:
            span = min(self.zoom[1] - self.zoom[0], hi - lo)
            zlo = max(lo, min(self.zoom[0], hi - span))
            self.zoom = (zlo, zlo + span)
            lo, hi = self.zoom
        if self.hist_key != (snap["center"], snap["N"]):
            self.hist.clear()
            self.hist_key = (snap["center"], snap["N"])
        key = (round(lo), round(hi), W, self.SPEC_H, self.WF_H, snap["N"], round(snap["center"]),
               tuple(snap["ranges"] or ()))
        if key != self.key:
            self._reset(snap, lo, hi, W)
            self.key = key
            self.need_replay = True
        spec_cols = self._cols(snap["spec"])
        ok = self.ok_cols
        ref = spec_cols[ok] if ok.any() else spec_cols
        lo_t = float(np.percentile(ref, 8)) - 4.0
        hi_t = max(float(ref.max()) + 3.0, lo_t + 30.0)
        self.lo_db += 0.15 * (lo_t - self.lo_db)
        self.hi_db += 0.15 * (hi_t - self.hi_db)
        span = max(self.hi_db - self.lo_db, 10.0)

        if self.need_replay:                      # dopo uno zoom ridisegna la cronologia del waterfall
            self.need_replay = False
            old, rows_new = list(self.hist)[-self.WF_H:], rows
            for r in old:
                ix = np.clip((self._cols(r) - self.lo_db) / span, 0.0, 1.0)
                self.img[1:] = self.img[:-1]
                self.img[0] = self.lut[(ix * 255).astype(np.uint8)]
            if old:
                rows = list(rows) + [None]       # forza il ridisegno anche senza nuove righe
        self.hist.extend(r for r in rows if r is not None)
        for r in rows[-self.WF_H:]:
            if r is None:
                continue
            col = self._cols(r)
            ix = np.clip((col - self.lo_db) / span, 0.0, 1.0)
            line = self.lut[(ix * 255).astype(np.uint8)]
            self.img[1:] = self.img[:-1]
            self.img[0] = line
        if rows and self.show_wf:
            shown = (self.img * self.mask).astype(np.uint8)
            ppm = b"P6 %d %d 255\n" % (W, self.WF_H) + shown.tobytes()
            self.photo = tk.PhotoImage(data=ppm, format="PPM")
            self.wf.delete("img")
            self.wf.create_image(0, 0, image=self.photo, anchor="nw", tags="img")
            self.wf.tag_lower("img")

        if self.show_spec:
            self._draw_spec(snap, spec_cols, lo, hi, W, span)
        self._draw_vfo_wf(lo, hi, W)

    def _draw_vfo_wf(self, lo, hi, W):
        """Cursore del VFO di SDRconnect sul waterfall, con la frequenza esatta."""
        wf = self.wf
        wf.delete("vfo")
        wf.delete("hb")
        for f1, f2 in self.hfdl_bands:
            for f in (f1, f2):
                if lo <= f <= hi and hi > lo:
                    xx = (f - lo) / (hi - lo) * W
                    wf.create_line(xx, 0, xx, self.WF_H, fill="#ff3b3b", width=1, tags="hb")
        vf = self.vfo_hz
        if vf is None or not (lo <= vf <= hi) or hi <= lo:
            return
        x = (vf - lo) / (hi - lo) * W
        right = x > W * 0.7
        self._vfo_band(wf, lo, hi, W, 0, self.WF_H, "vfo")
        wf.create_text(x + (-5 if right else 5), 3, text=f"{vf / 1000.0:.3f} kHz", fill=VFO_COL, font=FONT_B,
                       anchor="ne" if right else "nw", tags="vfo")

    def _vfo_band(self, cv, lo, hi, W, y0, y1, tag):
        """Cursore del VFO: linea sottile da 1 px, bianca molto tenue (effetto trasparente su sfondo scuro)."""
        vf = self.vfo_hz
        x = (vf - lo) / (hi - lo) * W
        kw = {"tags": tag} if tag else {}
        cv.create_line(x, y0, x, y1, fill=VFO_LINE, width=1, **kw)

    def _x(self, f):
        lo, hi = self.win
        return (f - lo) / (hi - lo) * self.W

    def _draw_spec(self, snap, cols, lo, hi, W, span):
        cv, H = self.spec, self.SPEC_H
        cv.delete("all")
        top, bot = 38, H - 16
        # fasce fuori dalle finestre di decodifica
        ok = self.ok_cols
        x = 0
        while x < W:
            if not ok[x]:
                x2 = x
                while x2 < W and not ok[x2]:
                    x2 += 1
                cv.create_rectangle(x, top - 4, x2, bot, fill="#05070a", outline="")
                x = x2
            else:
                x += 1
        # griglia e scala delle frequenze
        sp_khz = (hi - lo) / 1000.0
        step = next((s for s in (0.5, 1, 2, 5, 10, 20, 50, 100) if sp_khz / s <= 11), 100)
        f = np.ceil(lo / 1000.0 / step) * step
        while f * 1000.0 < hi:
            x = self._x(f * 1000.0)
            cv.create_line(x, top - 4, x, bot, fill="#1b2330")
            cv.create_text(x, H - 7, text=f"{f:g}", fill=MUTED, font=FONT_S)
            f += step
        # scala in dBm a sinistra: righe di riferimento e livelli (dBFS del panadapter + correzione livello)
        off_db = float(getattr(self, "dbm_offset", 0.0))
        lo_dbm, hi_dbm = self.lo_db + off_db, self.hi_db + off_db
        db_step = next((s for s in (2, 5, 10, 20, 25, 50) if span / s <= 7), 50)
        v = np.ceil(lo_dbm / db_step) * db_step
        while v <= hi_dbm:
            yy = bot - (v - lo_dbm) / span * (bot - top)
            if top - 4 <= yy <= bot - 9:
                cv.create_line(30, yy, W, yy, fill="#161d28")
                cv.create_text(28, yy, text=f"{v:.0f}", fill=MUTED, font=FONT_S, anchor="e")
            v += db_step
        cv.create_text(3, top - 14, text="dBm", fill=MUTED, font=FONT_S, anchor="w")
        # spettro
        y = bot - (cols - self.lo_db) / span * (bot - top)
        y = np.clip(y, top - 4, bot)
        pts = np.empty(len(y) * 2, np.float64)
        pts[0::2] = np.arange(len(y)) + 0.5
        pts[1::2] = y
        cv.create_line(*pts.tolist(), fill=self.pan_col, width=1)
        # marcatori dei canali decodificati: triangolino bianco vuoto sopra il picco e livello in dBm
        # (niente strisce sul panadapter)
        chans = sorted(snap["channels"], key=lambda c: c["freq"])
        last_x = last_cx = -999
        self._hits = []
        off = float(getattr(self, "dbm_offset", 0.0))
        for i, c in enumerate(chans):
            if not (lo <= c["freq"] <= hi):
                continue
            x = self._x(c["freq"])
            xi = int(min(max(x, 0), len(y) - 1))
            a0, a1 = max(0, xi - 3), min(len(y), xi + 4)
            k = a0 + int(np.argmin(y[a0:a1]))                 # picco = y minimo (in alto) vicino alla frequenza
            ypk = float(y[k])
            ty = max(ypk - 7.0, top + 9.0)                    # punta del triangolo appena sopra il picco
            ok = bool(c.get("call")) or (len(c.get("text", "").strip()) >= 8 and c.get("good", 0) >= 0.7)
            col = GOOD if ok else "#ffffff"                   # verde = call o testo decodificato bene
            lab = self.call_label(c) if self.call_label else None       # (nominativo, verde?) secondo le regole di conferma
            if lab and lab[1]:
                col = GOOD
            cv.create_polygon(x - 5, ty - 9, x + 5, ty - 9, x, ty, outline=col, fill="", width=1)
            if lab and c.get("ndb") and c["freq"] > c["ndb"]:
                lab = None                                    # radiofaro con nota: il nome si mostra una volta sola, sulla portante
            lx = x
            if lab and c.get("ndb"):
                lx = self._x(c["ndb"])                        # ... alla frequenza centrale (portante senza nota)
                cv.create_line(lx, ty - 22, lx, ty - 8, fill=GOOD, dash=(2, 2))
            if lab and lx - last_cx >= 70:
                last_cx = lx
                it = cv.create_text(lx, max(ty - 24, top + 8), text=lab[0], fill=GOOD if lab[1] else "#ffffff",
                                    font=FONT_B, anchor="s")
                bb = cv.bbox(it)
                if bb:
                    self._hits.append((bb[0], bb[1], bb[2], bb[3], lab[0]))
            if x - last_x >= 40:                              # evita testi sovrapposti tra canali vicini
                last_x = x
                lvl = float(cols[k]) + off
                cv.create_text(x, ty - 11, text=f"{lvl:.0f}", fill=col, font=FONT_S, anchor="s")
            self.wf.delete(f"m{c['id']}")
        for f1, f2 in self.hfdl_bands:                           # canali HFDL pubblicati: due barre sottili rosse
            for f in (f1, f2):
                if lo <= f <= hi:
                    x = self._x(f)
                    cv.create_line(x, top - 4, x, bot, fill="#ff3b3b", width=1)
        vf = self.vfo_hz
        if vf is not None and lo <= vf <= hi:
            x = self._x(vf)
            txt = f"{vf / 1000.0:.3f} kHz"
            self._vfo_band(cv, lo, hi, W, top - 4, bot, None)
            right = x > W * 0.7
            cv.create_text(x + (-4 if right else 4), bot - 36, text="▶ " + txt if not right else txt + " ◀", fill=VFO_COL,
                           font=FONT_B, anchor="ne" if right else "nw")
        last_x = -999
        for f_hz, call in sorted(getattr(self, "rbn_marks", ())):
            if not (lo <= f_hz <= hi):
                continue
            x = self._x(f_hz)
            cv.create_line(x, bot - 10, x, bot, fill=GOOD)
            if x - last_x >= 56:
                last_x = x
                cv.create_text(x + 2, bot - 22, text=call, fill=GOOD, font=FONT_S, anchor="nw")
        if self.eibi_fn is not None:                              # emittenti broadcast (EiBi): nome sopra il panadapter
            try:
                marks = self.eibi_fn(lo / 1000.0, hi / 1000.0)
            except Exception:
                marks = []
            lastx = [-999.0, -999.0]
            for k, txt, act in marks[:60]:
                x = self._x(k * 1000.0)
                row = 0 if x - lastx[0] >= 90 else 1 if x - lastx[1] >= 90 else None
                col = "#7fb0ff" if act else "#4d6482"
                cv.create_line(x, top - 8, x, top - 3, fill=col)
                if row is not None:
                    lastx[row] = x
                    cv.create_text(x + 2, 4 + 13 * row, text=txt[:22], fill=col, font=FONT_S, anchor="nw")
        if self.zoom:
            fl, fh = self.full
            cv.create_text(W - 6, 6, text=f"Zoom ×{(fh - fl) / (hi - lo):.1f}", fill=WARN,
                           font=FONT_S, anchor="ne")


# ============================================================ mappa HFDL
class HfdlMap(tk.Canvas):
    """Mappa del mondo sintetica (proiezione equirettangolare): stazioni di terra HFDL (punti blu) e aeromobili di cui si
    e' decodificata la posizione (nei dati prestazionali / di frequenza degli HFNPDU). Offline: contorni semplificati."""

    KEEP_S = 3600.0                      # un aereo resta sulla mappa 1 ora dopo l'ultima posizione
    TRAIL = 12

    def __init__(self, master, home=None):
        super().__init__(master, width=420, height=220, bg="#0a1624", highlightthickness=0)
        from .hfdl_systable import SYSTABLE
        self.gs = {i: (v[0], v[1], v[2]) for i, v in SYSTABLE.items()}        # id -> (nome, lat, lon)
        self.heard = {}                                                          # id stazione -> ultimo ascolto
        self.air = {}                                                            # chiave -> dict(label, trail[(lat, lon, t)])
        self.home = home
        self._geo = (0.0, 0.0, 1.0)
        self.zoom, self.vc = 1.0, (0.0, 0.0)          # zoom e centro della vista (lon, lat)
        self._drag = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", lambda e: self.delete("tip"))
        self.bind("<MouseWheel>", self._wheel)                                   # Windows / macOS
        self.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.25))         # Linux
        self.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 0.8))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        self.reset_btn = tk.Button(self, text="Reset", command=self.reset_view, font=FONT_S, bg="#16314d", fg="#cfe3f5",
                                   activebackground="#1f4a7a", activeforeground="#ffffff", relief="flat", bd=0, padx=8, pady=1,
                                   cursor="hand2")
        self.reset_btn.place(relx=1.0, x=-4, y=3, anchor="ne")
        self.redraw()

    ZMAX = 24.0

    def reset_view(self):
        self.zoom, self.vc = 1.0, (0.0, 0.0)
        self.redraw()

    def _base_k(self):
        W, H = max(self.winfo_width(), 120), max(self.winfo_height(), 60)
        return min(W / 360.0, H / 180.0), W, H

    def _wheel(self, ev):
        self._zoom_at(ev.x, ev.y, 1.25 if ev.delta > 0 else 0.8)

    def _zoom_at(self, ex, ey, factor):
        """Zoom con la rotella: il punto della mappa sotto il cursore resta fermo (il centro e' la posizione del mouse)."""
        k0, W, H = self._base_k()
        x0, y0, k = self._geo
        lon, lat = (ex - x0) / k - 180.0, 90.0 - (ey - y0) / k
        z = min(self.ZMAX, max(1.0, self.zoom * factor))
        if z == self.zoom:
            return
        k = k0 * z
        self.zoom = z
        self.vc = self._clamp_vc(lon - (ex - W / 2.0) / k, lat + (ey - H / 2.0) / k)
        self.redraw()

    def _clamp_vc(self, lon, lat):
        if self.zoom <= 1.0:
            return (0.0, 0.0)
        return (min(180.0, max(-180.0, lon)), min(90.0, max(-90.0, lat)))

    def _press(self, ev):
        self._drag = (ev.x, ev.y, self.vc)

    def _move(self, ev):
        if self._drag is None or self.zoom <= 1.0:
            return
        x, y, (lon, lat) = self._drag
        k = self._base_k()[0] * self.zoom
        self.vc = self._clamp_vc(lon - (ev.x - x) / k, lat + (ev.y - y) / k)
        self.redraw()

    # ---- dati
    def heard_gs(self, gs, t=None):
        if gs in self.gs:
            self.heard[gs] = t or time.time()

    def add_position(self, key, label, lat, lon, t=None):
        a = self.air.setdefault(key, dict(label=label, trail=[]))
        a["label"] = label or a["label"]
        a["trail"].append((lat, lon, t or time.time()))
        del a["trail"][:-self.TRAIL]

    def clear(self):
        self.air.clear()
        self.heard.clear()
        self.redraw()

    # ---- disegno
    def _xy(self, lat, lon):
        x0, y0, k = self._geo
        return x0 + (lon + 180.0) * k, y0 + (90.0 - lat) * k

    def redraw(self):
        W, H = max(self.winfo_width(), 120), max(self.winfo_height(), 60)
        k = min(W / 360.0, H / 180.0) * self.zoom
        lon_c, lat_c = self.vc
        self._geo = (W / 2.0 - (lon_c + 180.0) * k, H / 2.0 - (90.0 - lat_c) * k, k)
        self.delete("all")
        x0, y0, _ = self._geo
        self.create_rectangle(x0, y0, x0 + 360 * k, y0 + 180 * k, fill="#0d2238", outline="#26405c")
        for lon in range(-150, 180, 30):                                          # reticolo ogni 30 gradi
            self.create_line(*self._xy(90, lon), *self._xy(-90, lon), fill="#14304a")
        for lat in range(-60, 90, 30):
            self.create_line(*self._xy(lat, -180), *self._xy(lat, 180), fill="#2a4a6b" if lat == 0 else "#14304a")
        from .worldmap import LAND
        for poly in LAND:
            pts = []
            for lon, lat in poly:
                pts.extend(self._xy(lat, lon))
            if len(pts) >= 6:
                self.create_polygon(*pts, fill="#2b4a38", outline="#4f7a5e")
        now = time.time()
        for i, (name, lat, lon) in self.gs.items():                             # stazioni di terra: punti blu
            x, y = self._xy(lat, lon)
            if now - self.heard.get(i, -1e9) < 600.0:
                self.create_oval(x - 6, y - 6, x + 6, y + 6, outline="#9ad0ff", width=1)
            self.create_oval(x - 2.5, y - 2.5, x + 2.5, y + 2.5, fill="#2f7bff", outline="#2f7bff")
        if self.home:                                                            # la propria stazione
            x, y = self._xy(*self.home)
            self.create_line(x - 4, y, x + 4, y, fill="#ffffff")
            self.create_line(x, y - 4, x, y + 4, fill="#ffffff")
        for key in list(self.air):
            a = self.air[key]
            if now - a["trail"][-1][2] > self.KEEP_S:
                del self.air[key]
                continue
            age = (now - a["trail"][-1][2]) / self.KEEP_S
            col = "#ffd24a" if age < 0.5 else "#b08c2a"
            pts = [c for p in a["trail"] for c in self._xy(p[0], p[1])]
            if len(pts) >= 4:
                self.create_line(*pts, fill="#8a6d1d")
            x, y = self._xy(a["trail"][-1][0], a["trail"][-1][1])
            self.create_polygon(x, y - 5, x - 4, y + 4, x + 4, y + 4, fill=col, outline="")
            self.create_text(x + 6, y - 2, text=a["label"], fill=col, font=FONT_S, anchor="w")
        self.create_text(4, 3, text="HFDL", fill="#5d7a96", font=FONT_S, anchor="nw")

    def _hover(self, ev):
        self.delete("tip")
        best, bd = None, 12.0
        for i, (name, lat, lon) in self.gs.items():
            x, y = self._xy(lat, lon)
            d = ((x - ev.x) ** 2 + (y - ev.y) ** 2) ** 0.5
            if d < bd:
                best, bd = f"{name} (GS {i})", d
        for a in self.air.values():
            x, y = self._xy(a["trail"][-1][0], a["trail"][-1][1])
            d = ((x - ev.x) ** 2 + (y - ev.y) ** 2) ** 0.5
            if d < bd:
                best, bd = f"{a['label']}  {a['trail'][-1][0]:.2f}, {a['trail'][-1][1]:.2f}  " \
                           f"{time.strftime('%H:%M', time.gmtime(a['trail'][-1][2]))} UTC", d
        if best:
            t = self.create_text(ev.x + 8, ev.y - 8, text=best, fill="#ffffff", font=FONT_S, anchor="sw", tags="tip")
            bb = self.bbox(t)
            r = self.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1, fill="#101c2b", outline="#3a5878", tags="tip")
            self.tag_lower(r, t)


class WsprMap(tk.Canvas):
    """Mappa del mondo sintetica (equirettangolare, contorni semplificati offline) con le stazioni WSPR decodificate:
    un punto per nominativo (colore = segnale, cerchio = ricevuta nell'ultimo ciclo) e la propria stazione al centro delle linee."""

    KEEP_S = 3600.0

    def __init__(self, master, home=None):
        super().__init__(master, width=420, height=220, bg="#0a1624", highlightthickness=0)
        self.home = home
        self.st = {}                     # nominativo -> dict(lat, lon, grid, snr, mhz, t)
        self._geo = (0.0, 0.0, 1.0)
        self.zoom, self.vc = 1.0, (0.0, 0.0)          # zoom e centro della vista (lon, lat)
        self._drag = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", lambda e: self.delete("tip"))
        self.bind("<MouseWheel>", self._wheel)                                   # Windows / macOS
        self.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.25))         # Linux
        self.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 0.8))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        self.reset_btn = tk.Button(self, text="Reset", command=self.reset_view, font=FONT_S, bg="#16314d", fg="#cfe3f5",
                                   activebackground="#1f4a7a", activeforeground="#ffffff", relief="flat", bd=0, padx=8, pady=1,
                                   cursor="hand2")
        self.reset_btn.place(relx=1.0, x=-4, y=3, anchor="ne")
        self.redraw()

    ZMAX = 24.0

    def reset_view(self):
        self.zoom, self.vc = 1.0, (0.0, 0.0)
        self.redraw()

    def _base_k(self):
        W, H = max(self.winfo_width(), 120), max(self.winfo_height(), 60)
        return min(W / 360.0, H / 180.0), W, H

    def _wheel(self, ev):
        self._zoom_at(ev.x, ev.y, 1.25 if ev.delta > 0 else 0.8)

    def _zoom_at(self, ex, ey, factor):
        """Zoom con la rotella: il punto della mappa sotto il cursore resta fermo (il centro e' la posizione del mouse)."""
        k0, W, H = self._base_k()
        x0, y0, k = self._geo
        lon, lat = (ex - x0) / k - 180.0, 90.0 - (ey - y0) / k
        z = min(self.ZMAX, max(1.0, self.zoom * factor))
        if z == self.zoom:
            return
        k = k0 * z
        self.zoom = z
        self.vc = self._clamp_vc(lon - (ex - W / 2.0) / k, lat + (ey - H / 2.0) / k)
        self.redraw()

    def _clamp_vc(self, lon, lat):
        if self.zoom <= 1.0:
            return (0.0, 0.0)
        return (min(180.0, max(-180.0, lon)), min(90.0, max(-90.0, lat)))

    def _press(self, ev):
        self._drag = (ev.x, ev.y, self.vc)

    def _move(self, ev):
        if self._drag is None or self.zoom <= 1.0:
            return
        x, y, (lon, lat) = self._drag
        k = self._base_k()[0] * self.zoom
        self.vc = self._clamp_vc(lon - (ev.x - x) / k, lat + (ev.y - y) / k)
        self.redraw()

    def add(self, call, grid, snr, mhz, t=None):
        from .geo import grid_to_latlon
        pos = grid_to_latlon(grid)
        if pos is None:
            return False
        self.st[call] = dict(lat=pos[0], lon=pos[1], grid=grid, snr=snr, mhz=mhz, t=t or time.time())
        return True

    def clear(self):
        self.st.clear()
        self.redraw()

    def _xy(self, lat, lon):
        x0, y0, k = self._geo
        return x0 + (lon + 180.0) * k, y0 + (90.0 - lat) * k

    @staticmethod
    def _col(snr):
        return "#ff6b6b" if snr < -22 else "#ffd24a" if snr < -12 else "#4fe38a"

    def redraw(self):
        W, H = max(self.winfo_width(), 120), max(self.winfo_height(), 60)
        k = min(W / 360.0, H / 180.0) * self.zoom
        lon_c, lat_c = self.vc
        self._geo = (W / 2.0 - (lon_c + 180.0) * k, H / 2.0 - (90.0 - lat_c) * k, k)
        self.delete("all")
        x0, y0, _ = self._geo
        self.create_rectangle(x0, y0, x0 + 360 * k, y0 + 180 * k, fill="#0d2238", outline="#26405c")
        for lon in range(-150, 180, 30):
            self.create_line(*self._xy(90, lon), *self._xy(-90, lon), fill="#14304a")
        for lat in range(-60, 90, 30):
            self.create_line(*self._xy(lat, -180), *self._xy(lat, 180), fill="#2a4a6b" if lat == 0 else "#14304a")
        from .worldmap import LAND
        for poly in LAND:
            pts = []
            for lon, lat in poly:
                pts.extend(self._xy(lat, lon))
            if len(pts) >= 6:
                self.create_polygon(*pts, fill="#2b4a38", outline="#4f7a5e")
        now = time.time()
        for call in [c for c, v in self.st.items() if now - v["t"] > self.KEEP_S]:
            del self.st[call]
        last = max((v["t"] for v in self.st.values()), default=0.0)
        hx = hy = None
        if self.home:
            hx, hy = self._xy(*self.home)
        for call, v in self.st.items():
            x, y = self._xy(v["lat"], v["lon"])
            col = self._col(v["snr"])
            if hx is not None:
                self.create_line(hx, hy, x, y, fill="#1d4a63")
            if last - v["t"] <= 130.0:                                 # ultimo ciclo di 2 minuti: evidenziato
                self.create_oval(x - 7, y - 7, x + 7, y + 7, outline="#ffffff")
            self.create_oval(x - 3, y - 3, x + 3, y + 3, fill=col, outline=col)
            self.create_text(x + 6, y - 2, text=call, fill=col, font=FONT_S, anchor="w")
        if hx is not None:
            self.create_line(hx - 5, hy, hx + 5, hy, fill="#ffffff", width=2)
            self.create_line(hx, hy - 5, hx, hy + 5, fill="#ffffff", width=2)
        zt = f"  zoom x{self.zoom:.1f}" if self.zoom > 1.0 else ""
        self.create_text(4, 3, text=f"WSPR  {len(self.st)} stazioni{zt}", fill="#5d7a96", font=FONT_S, anchor="nw")

    def _hover(self, ev):
        self.delete("tip")
        best, bd = None, 12.0
        for call, v in self.st.items():
            x, y = self._xy(v["lat"], v["lon"])
            d = ((x - ev.x) ** 2 + (y - ev.y) ** 2) ** 0.5
            if d < bd:
                km = ""
                if self.home:
                    from .geo import distance_km
                    km = f"  {distance_km(self.home, (v['lat'], v['lon'])):.0f} km"
                best, bd = f"{call} {v['grid']}  {v['snr']:+d} dB  {v['mhz']:.4f} MHz{km}", d
        if best:
            t = self.create_text(ev.x + 8, ev.y - 8, text=best, fill="#ffffff", font=FONT_S, anchor="sw", tags="tip")
            bb = self.bbox(t)
            r = self.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1, fill="#101c2b", outline="#3a5878", tags="tip")
            self.tag_lower(r, t)


# ============================================== finestra di decodifica flottante
DEC_BG, DEC_FG = "#000000", "#ffffff"
CALLER, CORRESP = "#ff3b30", "#34c759"      # chiamante = rosso, corrispondente = verde
SKIP_CALLS = {"CQ", "DE", "TEST", "QRZ", "K", "KN", "AR", "SK", "BK", "R", "RST", "TU", "73"}


def highlight_calls(text):
    """Individua i nominativi: dopo 'DE' = chiamante (rosso), prima di 'DE' = corrispondente (verde)."""
    toks = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", text)]
    red, green = [], []
    is_call = lambda w: bool(CALL_RE.match(w.strip(".,?="))) and w.strip(".,?=") not in SKIP_CALLS
    for i, (a, b, w) in enumerate(toks):
        if w != "DE":
            continue
        if i + 1 < len(toks) and is_call(toks[i + 1][2]):
            red.append(toks[i + 1][:2])
        if i > 0 and is_call(toks[i - 1][2]):
            green.append(toks[i - 1][:2])
    return red, green


CLIENTS = {"smartsdr": "SmartSDR", "aethersdr": "AetherSDR", "tci": "TCI", "sdrconnect": "SDRconnect"}
VHF_KEYS = ("mode_acars", "mode_vdl2", "mode_rds", "mode_packet")


class RegistrationDialog(tk.Toplevel):
    """Registrazione volontaria: prepara un'email all'autore con nominativo e nome (facoltativi)."""

    def __init__(self, app):
        super().__init__(app)
        from . import registration as reg
        self.reg, self.app = reg, app
        self.t = t = reg.texts(app.cfg.ui_lang)
        self.title(t["title"])
        self.configure(bg=BG)
        self.transient(app)
        self.resizable(False, False)
        fr = ttk.Frame(self, padding=16)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=t["info"], wraplength=520, justify="left").pack(anchor="w")
        g = ttk.Frame(fr)
        g.pack(fill="x", pady=(12, 4))
        self.call, self.name = tk.StringVar(value=app.cfg.my_call if app.cfg.my_call != "N0CALL" else ""), tk.StringVar()
        ttk.Label(g, text=t["call"]).grid(row=0, column=0, sticky="w")
        ttk.Entry(g, textvariable=self.call, width=14).grid(row=0, column=1, padx=6)
        ttk.Label(g, text=t["name"]).grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Entry(g, textvariable=self.name, width=20).grid(row=0, column=3, padx=6)
        b = ttk.Frame(fr)
        b.pack(fill="x", pady=8)
        ttk.Button(b, text=t["send"], style="Accent.TButton", command=self._mail).pack(side="left")
        ttk.Button(b, text=t["copy"], command=self._copy).pack(side="left", padx=6)
        ttk.Button(fr, text=t["close"], command=self.destroy).pack(anchor="e")
        self.update_idletasks()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - self.winfo_reqwidth()) // 2)
        self.geometry(f"+{max(0, x)}+{app.winfo_rooty() + 40}")

    def _mail(self):
        import webbrowser
        webbrowser.open(self.reg.mailto_url(self.app.cfg.ui_lang, self.call.get(), self.name.get()))

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.reg.message_text(self.app.cfg.ui_lang, self.call.get(), self.name.get()))


class ClientChoiceDialog(tk.Toplevel):
    """Popup all'avvio: come ci si collega alla radio (SmartSDR, AetherSDR oppure TCI). Segue la lingua dell'interfaccia."""

    OPTIONS = (
        ("smartsdr", "SmartSDR",
         "SmartSDR (Windows): collegamento diretto alla radio con l'API SmartSDR e il flusso DAX IQ. "
         "Serve l'indirizzo IP della radio."),
        ("aethersdr", "AetherSDR",
         "AetherSDR (Linux, macOS, Windows): collegamento diretto alla radio con l'API SmartSDR mentre AetherSDR "
         "resta il programma che controlla la radio (Multi-Flex). Serve l'indirizzo IP della radio e un panadapter "
         "aperto in AetherSDR."),
        ("tci", "TCI",
         "TCI: collegamento al server TCI di AetherSDR o di un altro programma (ExpertSDR, ...). Comandi e IQ passano "
         "dalla stessa connessione WebSocket. Serve l'indirizzo del computer e la porta (di solito 50001); "
         "il server TCI va attivato nel programma. ATTENZIONE: il server TCI e' sempre 127.0.0.1 (questo PC), mai l'IP della radio; "
         "l'indirizzo e la porta si possono comunque modificare."),
        ("sdrconnect", "SDRconnect",
         "SDRconnect (SDRplay RSP): collegamento con la WebSocket API di SDRconnect (di solito 127.0.0.1:5454, con il FULL IQ abilitato). "
         "Con questo ricevitore si attivano anche ACARS, VDL2, RDS, Packet VHF e le bande V/U/SHF fino a oltre 1 GHz."),
    )

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Scegli il collegamento alla radio")
        self.configure(bg=BG)
        self.transient(app)
        self.resizable(False, False)
        fr = ttk.Frame(self, padding=16)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text="Come ti colleghi alla radio? Puoi cambiarlo in ogni momento dal menu accanto a Radio.",
                  wraplength=520, justify="left").pack(anchor="w", pady=(0, 10))
        self.v = tk.StringVar(value=app.cfg.client)
        for key, name, text in self.OPTIONS:
            ttk.Radiobutton(fr, text=name, value=key, variable=self.v).pack(anchor="w", pady=(6, 0))
            ttk.Label(fr, text=text, wraplength=500, justify="left", style="Muted.TLabel").pack(anchor="w", padx=(24, 0))
        self.ask = tk.BooleanVar(value=False)
        ttk.Checkbutton(fr, text="Non chiedermelo più all'avvio", variable=self.ask).pack(anchor="w", pady=(14, 4))
        ttk.Button(fr, text="OK", style="Accent.TButton", command=self.ok).pack(anchor="e", pady=(6, 0))
        self.protocol("WM_DELETE_WINDOW", self.ok)
        self.update_idletasks()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - self.winfo_reqwidth()) // 2)
        y = app.winfo_rooty() + 60
        self.geometry(f"+{x}+{y}")
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def ok(self):
        app = self.app
        app.proto_v.set(CLIENTS[self.v.get()])
        app.cfg.client = self.v.get()
        app.cfg.ask_client = not self.ask.get()
        app.cfg.sanitize()
        app.cfg.save()
        app._proto_changed()
        self.destroy()


class RttyScope(tk.Canvas):
    """Oscilloscopio di sintonia RTTY: a sinistra la croce XY (mark in orizzontale, space in verticale: due bracci
    separati a croce quando e' accordato), al centro lo spettro dei due toni con i marcatori, a destra l'indicatore di accordo."""

    def __init__(self, master):
        super().__init__(master, height=150, bg="#050a0f", highlightthickness=0)

    def draw(self, sc):
        self.delete("all")
        W, H = max(self.winfo_width(), 300), max(self.winfo_height(), 100)
        if not sc:
            self.create_text(W / 2, H / 2, text="oscilloscopio RTTY: in attesa dei toni", fill="#5d7a96", font=("Consolas", 9))
            return
        s = min(H - 10, W // 3)
        x0, y0 = 6, 5
        self.create_rectangle(x0, y0, x0 + s, y0 + s, outline="#1d3347")
        self.create_line(x0, y0 + s, x0 + s, y0, fill="#16293a")
        m, sp = sc["m"], sc["s"]
        n = min(len(m), len(sp))
        if n > 2:
            m, sp = m[-n:], sp[-n:]
            a = max(float(m.max()), float(sp.max()), 1e-9)
            px = x0 + 4 + (m / a) * (s - 8)
            py = y0 + s - 4 - (sp / a) * (s - 8)
            for i in range(1, n):
                col = "#2f6f9f" if i < n - 40 else "#7fe0ff"
                self.create_line(px[i - 1], py[i - 1], px[i], py[i], fill=col)
        self.create_text(x0 + s - 3, y0 + s - 3, text="mark", fill="#6fa8c8", font=("Consolas", 8), anchor="se")
        self.create_text(x0 + 3, y0 + 3, text="space", fill="#6fa8c8", font=("Consolas", 8), anchor="nw")
        sx0 = x0 + s + 10
        sx1 = W - 96
        spec = sc.get("spec")
        self.create_rectangle(sx0, y0, sx1, y0 + s, outline="#1d3347")
        if spec is not None and sx1 - sx0 > 40:
            db = spec["db"]
            lo = float(np.percentile(db, 20))
            hi = max(float(db.max()), lo + 12.0)
            w = sx1 - sx0 - 2
            idx = np.linspace(0, len(db) - 1, int(w)).astype(int)
            pts = []
            for k, i in enumerate(idx):
                pts += [sx0 + 1 + k, min(y0 + s - 2, max(y0 + 2, y0 + s - 2 - (float(db[i]) - lo) / (hi - lo) * (s - 6)))]
            if len(pts) >= 4:
                self.create_line(*pts, fill="#4cc2ff")
            f0, df, nb = spec["f0"], spec["df"], len(db)
            for f, col in ((sc["flo"], "#ffd24a"), (sc["fhi"], "#ff7ab6")):
                xx = sx0 + 1 + (f - f0) / (df * (nb - 1)) * w
                if sx0 < xx < sx1:
                    self.create_line(xx, y0, xx, y0 + s, fill=col, dash=(3, 2))
        self.create_text(sx0 + 3, y0 + 2, text="toni %.0f Hz" % sc["shift"], fill="#6fa8c8", font=("Consolas", 8), anchor="nw")
        off = sc.get("off")
        bx0, bx1 = sx1 + 12, W - 8
        cy = y0 + s * 0.35
        mid = (bx0 + bx1) / 2
        self.create_rectangle(bx0, cy - 7, bx1, cy + 7, outline="#1d3347")
        self.create_line(mid, cy - 9, mid, cy + 9, fill="#3fb950")
        if off is None:
            self.create_text(mid, cy + 20, text="senza toni", fill="#e3b341", font=("Consolas", 9))
        else:
            xx = mid + max(-1.0, min(1.0, off / 50.0)) * (bx1 - bx0) / 2
            ok = abs(off) < 8.0
            self.create_polygon(xx, cy - 7, xx - 5, cy + 7, xx + 5, cy + 7, fill="#3fb950" if ok else "#e3b341", outline="")
            self.create_text(mid, cy + 20, text=f"{off:+.0f} Hz", fill="#dddddd", font=("Consolas", 9))
        self.create_text(mid, cy + 40, text=("baud " + str(sc["baud"])) if sc.get("baud") else "baud: ricerca",
                         fill="#aaaaaa", font=("Consolas", 9))
        if sc.get("pol") is not None:
            self.create_text(mid, cy + 56, text="REV" if sc["pol"] else "NOR", fill="#aaaaaa", font=("Consolas", 9))


DONATE_URL = "https://paypal.me/vitoMassimilano?locale.x=it_IT&country.x=IT"


class CoffeeButton(tk.Canvas):
    """«Buy me a coffee»: tazzina fumante disegnata a mano con la scritta sotto; un clic (o Invio/Spazio) apre il link."""
    def __init__(self, master, command, bg=BG, **kw):
        super().__init__(master, width=108, height=46, bg=bg, highlightthickness=0, borderwidth=0, cursor="hand2", takefocus=1, **kw)
        self._cmd, self._hot, self._down = command, False, False
        self.bind("<Enter>", lambda e: self._set(hot=True))
        self.bind("<Leave>", lambda e: self._set(hot=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", lambda e: self._cmd())
        self.bind("<space>", lambda e: self._cmd())
        self.bind("<FocusIn>", lambda e: self._draw())
        self.bind("<FocusOut>", lambda e: self._draw())
        self._draw()

    def _set(self, hot=None, down=None):
        if hot is not None:
            self._hot = hot
        if down is not None:
            self._down = down
        self._draw()

    def _release(self, e):
        was = self._down
        self._set(down=False)
        if was and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._cmd()

    def _draw(self):
        self.delete("all")
        col = FG if (self._hot or self._down) else ACCENT
        dy = 1 if self._down else 0
        cx = 52
        for dx in (-6, 0, 6):                                              # vapore
            self.create_line(cx + dx, 10 + dy, cx + dx - 2, 7 + dy, cx + dx + 2, 4 + dy, cx + dx, 1 + dy, smooth=True, fill=col, width=1.4)
        self.create_polygon(cx - 10, 12 + dy, cx + 10, 12 + dy, cx + 9, 19 + dy, cx + 5, 25 + dy, cx - 5, 25 + dy, cx - 9, 19 + dy,
                            smooth=False, fill=col, outline=col)            # tazza
        self.create_arc(cx + 5, 13 + dy, cx + 17, 23 + dy, start=-90, extent=180, style="arc", outline=col, width=2)   # manico
        self.create_line(cx - 13, 28 + dy, cx + 13, 28 + dy, fill=col, width=2)                                          # piattino
        self.create_text(54, 39 + dy, text="Buy me a coffee", fill=col, font=("Segoe UI", 8))
        if self.focus_get() is self:
            self.create_rectangle(1, 1, 107, 45, outline=col, dash=(2, 2))


class ArrowButton(tk.Canvas):
    """Freccetta grigia stilizzata e piccola: in basso a sinistra = stacca la finestra, in alto a destra = riaggancia."""
    GREY, HOT = "#7d838d", "#c9ced6"

    def __init__(self, master, command, bg=BG, size=14):
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, cursor="hand2")
        self.command, self.mode, self._hot, self.size = command, "detach", False, size
        self.bind("<Button-1>", lambda e: self.command())
        self.bind("<Enter>", lambda e: self._set_hot(True))
        self.bind("<Leave>", lambda e: self._set_hot(False))
        self.draw()

    def _set_hot(self, v):
        self._hot = v
        self.draw()

    def set_mode(self, m):
        self.mode = m
        self.draw()

    def cget(self, key):
        return self.mode if key == "text" else super().cget(key)

    def draw(self):
        self.delete("all")
        c = self.HOT if self._hot else self.GREY
        k = self.size / 14.0
        p = lambda *xy: [v * k for v in xy]
        if self.mode == "detach":                         # verso il basso a sinistra
            a, b, h = p(11, 3, 3, 11), None, p(3, 7, 3, 11, 7, 11)
        else:                                             # verso l'alto a destra
            a, b, h = p(3, 11, 11, 3), None, p(7, 3, 11, 3, 11, 7)
        self.create_line(*a, fill=c, width=1.5, capstyle="round")
        self.create_line(*h, fill=c, width=1.5, capstyle="round", joinstyle="round")


class LevelStrip(tk.Canvas):
    """Andamento del livello del segnale (SNR in dB, ultimi ~2 minuti) con la linea della soglia di decodifica:
    si trascina con il mouse; il traffico sotto la linea non viene mostrato."""

    DB_MAX = 60.0
    N = 240

    def __init__(self, master, thr, on_change):
        super().__init__(master, height=52, bg="#0a0a0a", highlightthickness=0, cursor="sb_v_double_arrow")
        self.thr, self.cb, self.hist = float(thr), on_change, []
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)

    def _y(self, db):
        h = max(self.winfo_height(), 20)
        return h - 4 - (h - 10) * min(max(db, 0.0), self.DB_MAX) / self.DB_MAX

    def _db(self, y):
        h = max(self.winfo_height(), 20)
        return min(self.DB_MAX, max(0.0, (h - 4 - y) * self.DB_MAX / (h - 10)))

    def _drag(self, ev):
        self.thr = round(self._db(ev.y))
        self.cb(self.thr)
        self.redraw()

    def set_thr(self, db):
        self.thr = float(db)
        self.redraw()

    def push(self, snr):
        self.hist.append(float(snr))
        del self.hist[:-self.N]
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 50)
        for db in (20, 40):
            self.create_line(0, self._y(db), w, self._y(db), fill="#1c1c1c")
        if len(self.hist) > 1:
            dx = (w - 60) / float(self.N)
            pts = []
            for i, v in enumerate(self.hist):
                pts += [w - 60 - dx * (len(self.hist) - 1 - i), self._y(v)]
            self.create_line(*pts, fill="#3fa7ff")
        y = self._y(self.thr)
        self.create_line(0, y, w, y, fill="#ffb020", width=2, dash=(6, 3))
        self.create_text(w - 4, y - 2, text=f"soglia {self.thr:g} dB" if self.thr > 0 else "soglia off", fill="#ffb020",
                         font=("Consolas", 8), anchor="se")


class DecoderWindow(tk.Toplevel):
    """Finestra mobile e ridimensionabile con il testo CW di un canale: sfondo nero, testo bianco,
    nominativo del chiamante in rosso e del corrispondente in verde."""

    def __init__(self, app, ch, x, y):
        super().__init__(app)
        self.app = app
        self.chan_id, self.freq = ch["id"], ch["freq"]
        self.mode0 = ch.get("mode", "CW")             # CW oppure digitale: nel riaggancio non si passa da un tipo all'altro
        self.alive = True
        self.text_all = ""
        self.last_n = ch["rawn"]
        self.lost = False
        self.title(f"{ch.get('mode', 'CW')} {ch['freq'] / 1000:.2f} kHz")
        self.configure(bg=app.cfg.dec_bg)
        self.geometry(f"460x240+{app.winfo_rootx() + x}+{app.winfo_rooty() + y}")
        self.minsize(220, 100)
        self.resizable(True, True)
        self.protocol("WM_DELETE_WINDOW", self.close)
        top = tk.Frame(self, bg="#111111")
        top.pack(fill="x")
        self.info = tk.Label(top, text="", bg="#111111", fg="#aaaaaa", font=("Consolas", 9), anchor="w")
        self.info.pack(side="left", padx=6, pady=2)
        self.top_v = tk.BooleanVar(value=True)
        tk.Checkbutton(top, text="In primo piano", variable=self.top_v, command=self._topmost, bg="#111111",
                       fg="#aaaaaa", selectcolor="#111111", activebackground="#111111",
                       activeforeground="#ffffff", bd=0, highlightthickness=0).pack(side="right", padx=4)
        tk.Button(top, text="Aspetto", command=lambda: app.dec_style_dialog(self), bg="#222222", fg="#dddddd",
                  relief="flat", bd=0, padx=8).pack(side="right", padx=2)
        if self.mode0.startswith(("CW", "RTTY")):                       # AFC: solo CW e RTTY (variabile condivisa con tutte le finestre)
            tk.Checkbutton(top, text="AFC", variable=app.v_afc, bg="#111111", fg="#aaaaaa", selectcolor="#111111",
                           activebackground="#111111", activeforeground="#ffffff", bd=0,
                           highlightthickness=0).pack(side="right", padx=4)
        tk.Button(top, text="Pulisci", command=self.clear, bg="#222222", fg="#dddddd", relief="flat",
                  bd=0, padx=8).pack(side="right", padx=2)
        tk.Button(top, text="Sintonizza", command=self.tune, bg="#222222", fg="#dddddd", relief="flat",
                  bd=0, padx=8).pack(side="right", padx=2)
        self.info.pack_forget()
        self.info.pack(side="left", padx=6, pady=2)      # dopo i pulsanti: e' il testo a venire tagliato
        fr = tk.Frame(self, bg=app.cfg.dec_bg)
        self.fr = fr
        fr.pack(fill="both", expand=True)
        sb = tk.Scrollbar(fr)
        sb.pack(side="right", fill="y")
        self.txt = tk.Text(fr, wrap="word", relief="flat", padx=8, pady=6, yscrollcommand=sb.set, borderwidth=0,
                           state="disabled")
        self.txt.pack(fill="both", expand=True)
        sb.config(command=self.txt.yview)
        self.apply_style()
        self.scope = None
        if self.mode0.startswith(("RTTY", "AMTOR", "NAVTEX", "PACTOR", "SITOR")) or ch.get("scope") is not None:   # oscilloscopio di sintonia (croce XY + toni + accordo)
            self.scope = RttyScope(self)
            self.scope.pack(side="bottom", fill="x", before=fr)
            self.geometry(f"460x400+{app.winfo_rootx() + x}+{app.winfo_rooty() + y}")
        self.thr_db = float(getattr(app.cfg, "dec_thr", 0.0))
        self.lvl = LevelStrip(self, self.thr_db, self._set_thr)         # livello del segnale e soglia di decodifica trascinabile
        self.lvl.pack(side="bottom", fill="x", before=fr)
        leg = tk.Frame(self, bg="#111111")
        leg.pack(fill="x")
        tk.Label(leg, text="■ chiamante", bg="#111111", fg=CALLER, font=("Consolas", 8)).pack(side="left", padx=6)
        tk.Label(leg, text="■ corrispondente", bg="#111111", fg=CORRESP, font=("Consolas", 8)).pack(side="left")
        self._topmost()
        self.text_all = ch["raw"].strip() + " " if ch["raw"] else ""
        self._render()

    def _set_thr(self, db):
        """Soglia di decodifica (dB): il traffico con segnale sotto la linea non viene mostrato (toglie i caratteri spuri)."""
        self.thr_db = float(db)
        self.app.cfg.dec_thr = self.thr_db
        for w in self.app.decoders:                                     # la soglia vale per tutte le finestre
            if w is not self and w.alive:
                w.thr_db = self.thr_db
                w.lvl.set_thr(self.thr_db)

    def apply_style(self):
        """Carattere, dimensione e colori scelti dall'utente (valgono per tutte le finestre di decodifica)."""
        c = self.app.cfg
        fam, size = c.dec_font, max(6, int(c.dec_size))
        try:
            self.txt.configure(bg=c.dec_bg, fg=c.dec_fg, insertbackground=c.dec_fg, font=(fam, size))
            self.txt.tag_configure("caller", foreground=CALLER, font=(fam, size, "bold"))
            self.txt.tag_configure("corr", foreground=CORRESP, font=(fam, size, "bold"))
            self.fr.configure(bg=c.dec_bg)
            self.configure(bg=c.dec_bg)
        except tk.TclError:
            pass

    def _topmost(self):
        try:
            self.attributes("-topmost", bool(self.top_v.get()))
        except tk.TclError:
            pass

    def close(self):
        self.alive = False
        try:
            self.app.ctl.unpin_channel(self.chan_id)
        except Exception:
            pass
        self.destroy()

    def clear(self):
        self.text_all = ""
        self._render()

    def tune(self):
        self.app._tune(self.freq / 1000.0)

    def _render(self):
        self.text_all = self.text_all[-20000:]
        t = resegment_text(self.text_all) if getattr(self.app.cfg, "split_words", True) else self.text_all
        at_end = self.txt.yview()[1] > 0.98
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", t)
        red, green = highlight_calls(t)
        for tag, spans in (("caller", red), ("corr", green)):
            for a, b in spans:
                self.txt.tag_add(tag, f"1.0+{a}c", f"1.0+{b}c")
        self.txt.configure(state="disabled")
        if at_end:
            self.txt.see("end")

    def refresh(self, snap):
        if not self.alive:
            return
        ch = None
        if snap:
            for c in snap["channels"]:
                if c["id"] == self.chan_id:
                    ch = c
                    break
            if ch is None:                       # canale scaduto: si riaggancia a uno vicino (stessa stazione)
                cw = self.mode0 == "CW"
                near = [c for c in snap["channels"] if abs(c["freq"] - self.freq) < 200.0
                        and (c.get("mode", "CW") == "CW") == cw]
                if near:
                    ch = min(near, key=lambda c: abs(c["freq"] - self.freq))
                    self.chan_id, self.last_n = ch["id"], ch["rawn"]
                    self.text_all += "\n"
        if ch is None:
            if not self.lost:
                self.lost = True
                self.info.configure(text=f"{self.freq / 1000:.2f} kHz · segnale assente")
            return
        self.lost = False
        self.freq = ch["freq"]
        new = ch["rawn"] - self.last_n
        snr = float(ch.get("snr", 0.0))
        self.lvl.push(snr)
        if new > 0:
            if self.thr_db > 0.0 and snr < self.thr_db:                 # sotto la soglia: traffico scartato
                self.last_n = ch["rawn"]
            else:
                self.text_all += ch["raw"][-new:] if new <= len(ch["raw"]) else ch["raw"]
                self.last_n = ch["rawn"]
                self._render()
        if self.scope is not None:
            try:
                self.scope.draw(ch.get("scope"))
            except Exception:
                pass
        self.title(f"{ch.get('mode', 'CW')} {ch['freq'] / 1000:.2f} kHz" + (f" · {ch['call']}" if ch["call"] else ""))
        self.info.configure(text=f"{ch['freq'] / 1000:.2f} kHz · {ch.get('mode', 'CW')} · {ch['wpm']:.0f} {'WPM' if ch.get('mode', 'CW') == 'CW' else 'Bd'} · "
                                 f"{ch['snr']:.0f} dB · Q {ch['good'] * 100:.0f}%")


# =============================================================== impostazioni
class SettingsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.cfg = app, app.cfg
        self.title("Impostazioni")
        self.configure(bg=BG)
        self.transient(app)
        self.resizable(True, True)                  # dimensioni modificabili
        self.minsize(520, 360)
        bar = ttk.Frame(self)                       # Salva / Annulla in basso, impacchettati per primi: restano sempre visibili
        bar.pack(side="bottom", fill="x", padx=10, pady=(4, 10))
        ttk.Button(bar, text="Annulla", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Salva", style="Accent.TButton", command=self.save).pack(side="right")
        nb = ttk.Notebook(self)
        nb.pack(side="top", fill="both", expand=True, padx=10, pady=(10, 4))
        self.v = {}
        self._tab_general(nb)
        self._tab_bandplan(nb)
        self._tab_digital(nb)
        self._tab_filters(nb)
        self._tab_dxcc(nb)
        for t in nb.winfo_children():
            for c in t.winfo_children():
                if isinstance(c, ttk.Frame) and hasattr(c, "_wheel"):
                    self._wheel_all(c, c._wheel)
        self.update_idletasks()
        # dimensione: quella richiesta dal contenuto, ma mai oltre lo schermo (monitor piccoli); le schede scorrono
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(self.winfo_reqwidth() + 24, sw - 40)
        h = min(self.winfo_reqheight() + 24, sh - 110)
        x = max(0, min(app.winfo_rootx() + max(0, (app.winfo_width() - w) // 2), sw - w - 10))
        y = max(0, min(app.winfo_rooty() + 40, sh - h - 70))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(min(520, w), min(320, h))
        self.grab_set()

    def _tab(self, nb, text):
        """Scheda scorrevole in verticale (rotella e barra): se lo schermo e' piccolo i comandi restano raggiungibili."""
        outer = ttk.Frame(nb)
        cv = tk.Canvas(outer, bg=BG, highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(cv, padding=14)
        win = cv.create_window(0, 0, window=inner, anchor="nw")
        maxh = max(200, self.winfo_screenheight() - 260)

        def fit(_e=None):
            cv.configure(scrollregion=cv.bbox("all"), width=inner.winfo_reqwidth(), height=min(inner.winfo_reqheight(), maxh))
        inner.bind("<Configure>", fit)
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))

        def wheel(e):
            if cv.winfo_exists() and inner.winfo_height() > cv.winfo_height():
                cv.yview_scroll(-1 if (getattr(e, "delta", 0) > 0 or getattr(e, "num", 0) == 4) else 1, "units")
        for w_ in (cv, inner):
            w_.bind("<MouseWheel>", wheel)
            w_.bind("<Button-4>", wheel)
            w_.bind("<Button-5>", wheel)
        nb.add(outer, text=text)
        inner._wheel = wheel
        return inner

    @staticmethod
    def _wheel_all(w, fn):
        """Rotella del mouse attiva su tutti i comandi della scheda (non solo sullo sfondo)."""
        for c in w.winfo_children():
            if not isinstance(c, (ttk.Combobox, tk.Listbox, ttk.Treeview, tk.Text)):
                c.bind("<MouseWheel>", fn, add="+")
                c.bind("<Button-4>", fn, add="+")
                c.bind("<Button-5>", fn, add="+")
            SettingsDialog._wheel_all(c, fn)

    # ---------------------------------------------------------------- schede
    def _row(self, parent, r, label, key, values=None, width=14, hint=None):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 12))
        v = tk.StringVar(value=str(getattr(self.cfg, key)))
        if values:
            w = ttk.Combobox(parent, textvariable=v, width=width - 2, state="readonly", values=values)
        else:
            w = ttk.Entry(parent, textvariable=v, width=width)
        w.grid(row=r, column=1, sticky="w")
        if hint:
            ttk.Label(parent, text=hint, style="Muted.TLabel").grid(row=r, column=2, sticky="w", padx=8)
        self.v[key] = (v, type(getattr(self.cfg, key)))

    def _check(self, parent, r, label, key):
        v = tk.BooleanVar(value=bool(getattr(self.cfg, key)))
        ttk.Checkbutton(parent, text=label, variable=v).grid(row=r, column=0, columnspan=3,
                                                              sticky="w", pady=3)
        self.v[key] = (v, bool)

    def _tab_general(self, nb):
        f = self._tab(nb, "Generale")
        self._row(f, 0, "Nominativo (spotter)", "my_call")
        self._row(f, 15, "Il tuo locatore (Maidenhead)", "my_grid", hint="per la direzione (Dir °) in Spot DX, es. JN64CD")
        if self.cfg.client != "sdrconnect":
            self._row(f, 1, "Sample rate DAX IQ (Hz)", "rate", ["24000", "48000", "96000", "192000"])
            self._row(f, 2, "Canale DAX IQ", "iq_channel", ["1", "2", "3", "4"])
            self._row(f, 3, "Ordine byte dei float IQ", "iq_endian", ["auto", "be", "le"])
        else:
            self._row(f, 13, "Flusso SDRconnect", "iq_mode", ["auto", "full", "lite", "compact"],
                      hint="Full IQ / IQ Lite (canale <=192 kHz) / Compact (solo audio); auto = riconosce da solo")
            self._row(f, 14, "Tono CW audio Compact (Hz)", "cw_pitch", hint="solo modo Compact in CW")
        self._row(f, 4, "Soglia di rilevamento (dB)", "detect_db", hint="sul rumore")
        self._row(f, 5, "Porta cluster telnet", "telnet_port", hint="0 = disattivato")
        ttk.Label(f, text="Palette waterfall").grid(row=16, column=0, sticky="w", pady=2)
        self._pal_w = tk.StringVar(value=self.cfg.wf_palette)
        cbw = ttk.Combobox(f, textvariable=self._pal_w, values=list(PALETTES), state="readonly", width=18)
        cbw.grid(row=16, column=1, sticky="w")
        ttk.Label(f, text="Colore panadapter").grid(row=17, column=0, sticky="w", pady=2)
        self._pal_p = tk.StringVar(value=self.cfg.pan_palette)
        cbp = ttk.Combobox(f, textvariable=self._pal_p, values=list(PAN_COLORS), state="readonly", width=18)
        cbp.grid(row=17, column=1, sticky="w")
        def _pal_apply(e=None):
            self.app.wf_pal_v.set(self._pal_w.get())
            self.app.pan_pal_v.set(self._pal_p.get())
            self.app._palette_changed()
        cbw.bind("<<ComboboxSelected>>", _pal_apply)
        cbp.bind("<<ComboboxSelected>>", _pal_apply)
        self._row(f, 12, "Correzione livello (dB)", "dbm_offset", hint="dBFS del panadapter + correzione = dBm mostrati")
        self._check(f, 18, "EiBi: mostra le emittenti broadcast (nome sotto VFO e cursore, sul panadapter, nei canali attivi)", "eibi_enabled")
        self._row(f, 19, "EiBi: emissioni mostrate", "eibi_mode", ["attive", "tutte"],
                  hint="attive = solo quelle in onda ora (UTC); tutte = anche le altre, con l'orario")
        self._check(f, 20, "EiBi: scarta le portanti fantasma PSK/RTTY sulle frequenze di emittenti broadcast in onda", "eibi_filter")
        ttk.Button(f, text="Aggiorna il calendario EiBi ora", command=lambda: self.app._eibi_start(force=True)).grid(
            row=21, column=0, sticky="w", pady=(6, 0))
        from . import eibi as _eb
        ttk.Label(f, text=(f"EiBi caricato: {_eb.DB.source}, {len(_eb.DB)} emissioni" if len(_eb.DB) else
                           "EiBi non ancora scaricato (download automatico all'avvio, file conservato)"),
                  style="Muted.TLabel").grid(row=21, column=1, columnspan=2, sticky="w", padx=8, pady=(6, 0))
        self._check(f, 22, "MWLIST (onde medie): scarica e rinnova l'elenco da solo ogni 30 giorni con le credenziali qui sotto", "mwlist_auto")
        self._row(f, 23, "MWLIST: email dell'account (mwlist.org)", "mwlist_user", width=24)
        ttk.Label(f, text="MWLIST: password").grid(row=24, column=0, sticky="w", pady=4, padx=(0, 12))
        pv = tk.StringVar(value=self.cfg.mwlist_pass)
        ttk.Entry(f, textvariable=pv, width=24, show="*").grid(row=24, column=1, sticky="w")
        self.v["mwlist_pass"] = (pv, str)
        rf = ttk.Frame(f)
        rf.grid(row=25, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(rf, text="Regioni da tenere").pack(side="left", padx=(0, 8))
        from . import mwlist as _mw
        self._mw_reg = {}
        rv = tk.StringVar(value=self.cfg.mwlist_region)

        def _regs(*_):
            rv.set(",".join(r for r, b in self._mw_reg.items() if b.get()))
        for r in ("EU", "NA", "SA", "AF", "ME", "AS", "OC"):
            b = tk.BooleanVar(value=r in _mw.parse_regions(self.cfg.mwlist_region))
            b.trace_add("write", _regs)
            ttk.Checkbutton(rf, text=r, variable=b).pack(side="left", padx=2)
            self._mw_reg[r] = b
        ttk.Label(rf, text="(nessuna = tutte)", style="Muted.TLabel").pack(side="left", padx=8)
        self.v["mwlist_region"] = (rv, str)
        bf = ttk.Frame(f)
        bf.grid(row=26, column=0, columnspan=3, sticky="we", pady=(6, 0))
        self.mwl_btn = ttk.Button(bf, text="Scarica MWLIST ora", command=self._mwlist_now)
        self.mwl_btn.pack(side="left")
        self.mwl_bar = ttk.Progressbar(bf, mode="determinate", maximum=100, length=220)
        self.mwl_bar.pack(side="left", padx=8)
        self.mwl_txt = ttk.Label(bf, text="", style="Muted.TLabel")
        self.mwl_txt.pack(side="left")
        ttk.Label(f, text=f"File scaricato in:  {_mw.saved_path()}", style="Muted.TLabel", wraplength=560,
                  justify="left").grid(row=27, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Button(f, text="Apri la cartella", command=lambda: __import__("flexcw.bcgui", fromlist=["x"]).open_folder(_mw.cache_dir())
                   ).grid(row=28, column=0, sticky="w", pady=(2, 0))
        ttk.Label(f, text="La password e' salvata in chiaro in config.json. L'account deve essere gia' verificato da MWLIST/FMLIST. Le condizioni di fmscan.org "
                       "vietano gli script di scraping e consentono i dati solo per uso personale non commerciale: scarica solo per te e con poca frequenza.",
                  style="Muted.TLabel", wraplength=640, justify="left").grid(row=29, column=0, columnspan=3, sticky="w", pady=(2, 0))
        self._mwl_poll()
        self._row(f, 6, "Durata massima spot (min, 0 = illimitata)", "spot_max_age",
                  hint="elenco e radio; poi lo spot sparisce")
        self._check(f, 7, "Inverti I/Q (se i segnali sono specchiati)", "invert_iq")
        if self.cfg.client != "sdrconnect":
            self._check(f, 8, "Invia gli spot al panadapter della radio", "spot_to_radio")
        self._check(f, 9, "Avviso sonoro per un nuovo Paese", "beep_new")
        self._check(f, 10, ("Cambiando banda sposta anche il VFO (CW; GEN HF 1503 kHz AM; LF/NDB 300 kHz USB)"
                            if self.cfg.client == "sdrconnect" else
                            "Cambiando banda sposta anche lo slice attivo (CW; GEN HF 1503 kHz AM; LF/NDB 300 kHz USB)"), "band_moves_slice")
        ttk.Label(f, text="Rate, canale, endian e porta valgono alla prossima connessione.",
                  style="Muted.TLabel").grid(row=11, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _mwl_poll(self):
        """Aggiorna la barra di avanzamento dal download in corso (se c'e')."""
        if not self.winfo_exists():
            return
        f, t = getattr(self.app, "mwl_progress", (0.0, ""))
        busy = getattr(self.app, "mwl_busy", False)
        self.mwl_bar["value"] = f * 100
        self.mwl_txt.configure(text=t)
        self.mwl_btn.configure(state="disabled" if busy else "normal")
        self.after(200, self._mwl_poll)

    _mwlist_poll = _mwl_poll

    def _mwlist_now(self):
        """Salva utente e password inseriti (senza chiudere la finestra) e avvia il download."""
        for k in ("mwlist_user", "mwlist_pass", "mwlist_region"):
            if k in self.v:
                setattr(self.cfg, k, str(self.v[k][0].get()).strip())
        self.cfg.save()
        self.app._mwlist_start(force=True)

    def _tab_bandplan(self, nb):
        f = self._tab(nb, "Bandplan e decodifica")
        ttk.Label(f, text="Cosa decodificare", font=FONT_B).grid(row=0, column=0, columnspan=6, sticky="w")
        self.mode = tk.StringVar(value=self.cfg.decode_mode)
        desc = {
            "bandplan": "Tutto il bandplan della banda (limiti qui sotto)",
            "segment": "Solo il segmento scelto per ogni banda (colonne 'Decodifica')",
            "slice": "Solo intorno agli slice aperti nella radio",
        }
        for i, m in enumerate(MODES):
            ttk.Radiobutton(f, text=f"{MODE_LABELS[m]}: {desc[m]}", variable=self.mode,
                            value=m).grid(row=1 + i, column=0, columnspan=6, sticky="w", pady=1)
        self.span = tk.StringVar(value=f"{self.cfg.slice_span:g}")
        ttk.Label(f, text="Ampiezza intorno allo slice (± kHz)").grid(row=4, column=0, columnspan=3,
                                                                        sticky="w", pady=(6, 8))
        ttk.Entry(f, textvariable=self.span, width=7).grid(row=4, column=3, sticky="w", pady=(6, 8))

        hdr = ["Banda", "Bandplan da", "a (kHz)", "", "Decodifica da", "a (kHz)"]
        for c, t in enumerate(hdr):
            ttk.Label(f, text=t, style="Muted.TLabel").grid(row=5, column=c, sticky="w", padx=4)
        self.plan_v, self.seg_v = {}, {}
        for r, band in enumerate(BAND_ORDER):
            lo, hi = self.cfg.bandplan[band]
            seg = self.cfg.segments.get(band)
            ttk.Label(f, text=band, font=FONT_B).grid(row=6 + r, column=0, sticky="w", padx=4, pady=2)
            a, b = tk.StringVar(value=f"{lo:g}"), tk.StringVar(value=f"{hi:g}")
            ttk.Entry(f, textvariable=a, width=9).grid(row=6 + r, column=1, padx=4)
            ttk.Entry(f, textvariable=b, width=9).grid(row=6 + r, column=2, padx=4)
            self.plan_v[band] = (a, b)
            c_, d_ = (tk.StringVar(value=f"{seg[0]:g}" if seg else ""),
                      tk.StringVar(value=f"{seg[1]:g}" if seg else ""))
            ttk.Entry(f, textvariable=c_, width=9).grid(row=6 + r, column=4, padx=4)
            ttk.Entry(f, textvariable=d_, width=9).grid(row=6 + r, column=5, padx=4)
            self.seg_v[band] = (c_, d_)
        ttk.Label(f, text="Il bandplan e' il limite massimo: nessuna modalita' decodifica fuori da esso.\n"
                          "'Decodifica' vuoto = tutto il bandplan; valori fuori dal bandplan vengono tagliati.",
                  style="Muted.TLabel", justify="left").grid(row=6 + len(BAND_ORDER), column=0, columnspan=6,
                                                             sticky="w", pady=(10, 4))
        ttk.Button(f, text="Ripristina bandplan predefinito", command=self._reset_plan).grid(
            row=7 + len(BAND_ORDER), column=0, columnspan=4, sticky="w", pady=(4, 0))

    def _tab_digital(self, nb):
        f = self._tab(nb, "RTTY / PSK")
        ttk.Label(f, text="Modi digitali", font=FONT_B).grid(row=0, column=0, columnspan=4, sticky="w")
        self._check(f, 1, "CW", "mode_cw")
        self._check(f, 2, "RTTY", "mode_rtty")
        self._check(f, 3, "PSK31", "mode_psk31")
        self._check(f, 4, "PSK63", "mode_psk63")
        self._check(f, 5, "RTTY inverti (scambia mark e space)", "rtty_reverse")
        self._check(f, 6, "AMTOR / SITOR (FEC e ARQ)", "mode_amtor")
        self._check(f, 7, "PACTOR (livello I, 100 e 200 baud)", "mode_pactor")
        self._check(f, 8, "Riconoscimento automatico del modo (prova tutti i modi)", "mode_auto")
        self._check(f, 9, "Packet HF 300 baud (AFSK 1600/1800 Hz, USB sullo slice)", "mode_hfpacket")
        if self.cfg.client == "sdrconnect":                       # decoder VHF: solo con SDRconnect
            self._check(f, 10, "ACARS (VHF aeronautico, AM + MSK 2400 baud)", "mode_acars")
            self._check(f, 11, "VDL Mode 2 (VHF aeronautico, D8PSK 31.5 kbit/s, 136.975 MHz)", "mode_vdl2")
            self._check(f, 12, "RDS sulla Wide FM (87.5-108 MHz)", "mode_rds")
            self._check(f, 13, "Packet AX.25 / APRS 1200 baud (da 30 MHz in su, es. 144.800 MHz)", "mode_packet")
        self._check(f, 14, "HFDL (ACARS in HF, uno o più canali: usa il menu HFDL della barra)", "mode_hfdl")
        self._check(f, 15, "DCF77 (77,5 kHz, segnale orario: usa il pulsante DCF77 della barra)", "mode_dcf77")
        self._check(f, 16, "MSF (60 kHz, segnale orario: usa il pulsante MSF della barra)", "mode_msf")
        ttk.Label(f, text="Baud RTTY").grid(row=17, column=0, sticky="w", pady=(6, 0))
        self.baud_v = tk.StringVar(value=self.cfg.rtty_baud)
        ttk.Combobox(f, textvariable=self.baud_v, state="readonly", width=8,
                     values=["auto", "45.45", "50", "75", "100"]).grid(row=17, column=1, sticky="w", pady=(6, 0))
        ttk.Label(f, text="Bandplan digitale (kHz): RTTY/PSK non vengono mai decodificati fuori da questi limiti",
                  style="Muted.TLabel").grid(row=18, column=0, columnspan=4, sticky="w", pady=(10, 2))
        self.dig_v = {}
        for r, band in enumerate(BAND_ORDER):
            lo, hi = self.cfg.bandplan_dig[band]
            ttk.Label(f, text=band, font=FONT_B).grid(row=19 + r, column=0, sticky="w", padx=4, pady=1)
            a, b = tk.StringVar(value=f"{lo:g}"), tk.StringVar(value=f"{hi:g}")
            ttk.Entry(f, textvariable=a, width=9).grid(row=19 + r, column=1, padx=4)
            ttk.Entry(f, textvariable=b, width=9).grid(row=19 + r, column=2, padx=4)
            self.dig_v[band] = (a, b)
        ttk.Button(f, text="Ripristina predefiniti", command=self._reset_dig).grid(
            row=19 + len(BAND_ORDER), column=0, columnspan=3, sticky="w", pady=(8, 0))

    def _reset_dig(self):
        for band, (lo, hi) in default_dig_plan().items():
            self.dig_v[band][0].set(f"{lo:g}")
            self.dig_v[band][1].set(f"{hi:g}")

    def _reset_plan(self):
        for band, (lo, hi) in default_plan().items():
            self.plan_v[band][0].set(f"{lo:g}")
            self.plan_v[band][1].set(f"{hi:g}")

    def _tab_filters(self, nb):
        f = self._tab(nb, "Filtri spot")
        self._row(f, 0, "SNR minimo (dB)", "min_spot_snr")
        self._row(f, 1, "Qualita' minima decodifica (0-1)", "min_quality", hint="keying+lettere valide; piu' alto = meno rumore")
        self._row(f, 2, "Conferme del nominativo", "min_votes", hint="quante volte va decodificato")
        self._row(f, 3, "Finestra anti-duplicati (minuti)", "dupe_minutes")
        self._row(f, 4, "Spostamento minimo per ripetere (Hz)", "dupe_hz")
        self._check(f, 5, "Richiedi CQ / DE / TEST / QRZ prima del nominativo", "require_context")
        self._check(f, 6, "Scarta nominativi con prefisso sconosciuto (con cty.dat completo)", "strict_prefix")

    def _tab_dxcc(self, nb):
        f = self._tab(nb, "DXCC e log")
        self.dx_info = tk.StringVar()
        ttk.Label(f, textvariable=self.dx_info, justify="left").grid(row=0, column=0, columnspan=2,
                                                                      sticky="w", pady=(0, 10))
        ttk.Button(f, text="Scarica cty.dat", command=self.app.download_cty).grid(row=1, column=0, sticky="w", pady=3)
        ttk.Button(f, text="Carica cty.dat da file…", command=self.app.load_cty_file).grid(
            row=1, column=1, sticky="w", padx=8)
        ttk.Button(f, text="Importa log ADIF…", command=self.app.import_adif).grid(row=2, column=0, sticky="w", pady=3)
        ttk.Button(f, text="Azzera Paesi lavorati", command=self.app.clear_worked).grid(
            row=2, column=1, sticky="w", padx=8)
        ttk.Button(f, text="Scarica master (DTA/SCP)", command=self.app.download_master).grid(
            row=4, column=0, sticky="w", pady=(14, 3))
        ttk.Button(f, text="Carica master da file…", command=self.app.load_master_file).grid(
            row=4, column=1, sticky="w", padx=8, pady=(14, 3))
        self._check(f, 5, "Verifica i call con il master (preferisce i call noti)", "use_master")
        self._check(f, 6, "Spotta solo call presenti nel master", "master_only")
        self._check(f, 7, "Correggi con il master i call a distanza 1", "master_correct")
        self._check(f, 8, "Tra call simili sulla stessa frequenza vince quello nel master (poi il piu' ripetuto)", "verify_similar")
        self._check(f, 9, "Separa le parole CW incollate (CQDX -> CQ DX) con vocabolari EN/IT/radioamatori", "split_words")
        ttk.Label(f, text="Con il log importato gli spot sono colorati: nuovo Paese, nuova banda, lavorato.\n"
                          "Senza log non si puo' sapere cosa e' nuovo e la colonna Stato resta vuota.",
                  style="Muted.TLabel", justify="left").grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self.refresh_dxcc_info()

    def refresh_dxcc_info(self):
        d, w = self.app.dxcc, self.app.worked
        self.dx_info.set(f"Paesi: {d.source} ({d.count} entita')\n"
                         f"Master: {self.app.master_db.source} ({self.app.master_db.count} nominativi)\n"
                         f"Log importato: {w.qsos} QSO, {len(w.entities)} Paesi, {len(w.slots)} Paesi/banda")

    # ---------------------------------------------------------------- salva
    @staticmethod
    def _num(s, typ, name):
        try:
            return typ(str(s).strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"{name}: valore non valido")

    def save(self):
        cfg = self.cfg
        try:
            new = {}
            for key, (v, typ) in self.v.items():
                val = v.get()
                if typ is bool:
                    new[key] = bool(val)
                elif typ is int:
                    new[key] = int(self._num(val, float, key))
                elif typ is float:
                    new[key] = self._num(val, float, key)
                else:
                    new[key] = str(val).strip()
            plan, seg = {}, {}
            for band in BAND_ORDER:
                a, b = self.plan_v[band]
                plan[band] = [self._num(a.get(), float, f"Bandplan {band} da"),
                              self._num(b.get(), float, f"Bandplan {band} a")]
            plan = clean_plan(plan)
            dplan = {}
            for band in BAND_ORDER:
                a, b = self.dig_v[band]
                dplan[band] = [self._num(a.get(), float, f"Bandplan digitale {band} da"),
                               self._num(b.get(), float, f"Bandplan digitale {band} a")]
            dplan = clean_plan(dplan, default_dig_plan())
            for band in BAND_ORDER:
                c, d = self.seg_v[band]
                if c.get().strip() or d.get().strip():
                    lo, hi = (self._num(c.get(), float, f"Decodifica {band} da"),
                              self._num(d.get(), float, f"Decodifica {band} a"))
                    if lo >= hi:
                        raise ValueError(f"Decodifica {band}: 'da' deve essere minore di 'a'")
                    seg[band] = [lo, hi]
            span = self._num(self.span.get(), float, "Ampiezza slice")
            if not 0.1 <= span <= 50:
                raise ValueError("Ampiezza slice: tra 0,1 e 50 kHz")
        except ValueError as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            return
        for k, v in new.items():
            setattr(cfg, k, v)
        cfg.bandplan, cfg.segments = plan, seg
        cfg.bandplan_dig = dplan
        cfg.rtty_baud = self.baud_v.get()
        cfg.decode_mode, cfg.slice_span = self.mode.get(), span
        cfg.sanitize()
        cfg.save()
        self.app.config_changed()
        self.destroy()


# ===================================================================== finestra
SORT_KEYS = {
    "utc": lambda s: s["time"], "age": lambda s: s.get("heard", s["time"]),
    "call": lambda s: s["call"], "freq": lambda s: s["freq_khz"],
    "band": lambda s: BAND_ORDER.index(s["band"]) if s.get("band") in BAND_ORDER else 99,
    "entity": lambda s: s.get("entity") or "~", "snr": lambda s: s["snr"], "qual": lambda s: s.get("quality", 0), "wpm": lambda s: s["wpm"],
    "mode": lambda s: s.get("mode", "CW"),
    "dir": lambda s: s.get("_dir", 999),
    "dist": lambda s: s.get("_dist", 10 ** 6),
    "status": lambda s: {NEW_DXCC: 0, NEW_BAND: 1, WORKED: 2}.get(s.get("status", ""), 3),
}
SPOT_COLS = (("utc", "UTC", 62, "center"), ("age", "Età", 56, "center"),
             ("call", "Nominativo", 120, "w"), ("freq", "kHz", 86, "e"), ("mode", "Modo", 70, "center"),
             ("band", "Banda", 60, "center"), ("entity", "Paese", 210, "w"), ("dir", "Dir °", 54, "center"),
             ("dist", "Dist km", 70, "e"), ("status", "Stato", 110, "center"),
             ("snr", "dB", 50, "center"), ("qual", "Q%", 50, "center"),
             ("wpm", "WPM/Bd", 70, "center"))


class ColumnCustomizer:
    """Colonne di una Treeview modificabili dall'utente: larghezza (trascinando il bordo), posizione (trascinando
    l'intestazione su un'altra colonna) e allineamento dell'etichetta (tasto destro sull'intestazione).
    La disposizione viene salvata nella configurazione."""

    def __init__(self, tv, cols, load, save, sort_cmd=None):
        self.tv, self.cols, self.save = tv, list(cols), save
        self.default = {c[0]: (c[1], c[2], c[3]) for c in cols}
        self.order = [c[0] for c in cols]
        self.width = {c[0]: c[2] for c in cols}
        self.anchor = {c[0]: c[3] for c in cols}
        self.sort_cmd = sort_cmd
        try:
            d = json.loads(load() or "{}")
            o = [k for k in d.get("order", []) if k in self.default]
            if ("dir" in self.default and "dir" not in o) or ("dist" in self.default and "dist" not in o and "dir" in o):
                o = []                                           # disposizione salvata prima delle colonne Dir / Dist: nuovo ordine
            self.order = o + [k for k in self.order if k not in o]
            for k, v in d.get("width", {}).items():
                if k in self.width:
                    self.width[k] = max(24, int(v))
            for k, v in d.get("anchor", {}).items():
                if k in self.anchor and v in ("w", "center", "e"):
                    self.anchor[k] = v
        except (ValueError, TypeError, AttributeError):
            pass
        self._drag = None
        self.apply()
        tv.bind("<ButtonPress-1>", self._press, add="+")
        tv.bind("<ButtonRelease-1>", self._release, add="+")
        tv.bind("<Button-3>", self._menu, add="+")
        self.menu = tk.Menu(tv, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        self._menu_col = None

    def apply(self):
        tv = self.tv
        for k in self.order:
            t = self.default[k][0]
            tv.heading(k, text=t, anchor=self.anchor[k], **({"command": (lambda c=k: self.sort_cmd(c))} if self.sort_cmd else {}))
            tv.column(k, width=self.width[k], minwidth=24, anchor=self.anchor[k], stretch=(k == "entity"))
        tv.configure(displaycolumns=self.order)

    def _col_at(self, x):
        c = self.tv.identify_column(x)
        try:
            return self.order[int(c.lstrip("#")) - 1]
        except (ValueError, IndexError):
            return None

    def _press(self, e):
        reg = self.tv.identify_region(e.x, e.y)
        self._drag = (self._col_at(e.x), e.x) if reg == "heading" else None

    def _release(self, e):
        d, self._drag = self._drag, None
        tv = self.tv
        if d and d[0] and abs(e.x - d[1]) > 10 and tv.identify_region(e.x, e.y) == "heading":
            tgt = self._col_at(e.x)
            if tgt and tgt != d[0]:                               # sposta la colonna trascinata davanti/dietro alla destinazione
                self.order.remove(d[0])
                self.order.insert(self.order.index(tgt) + (1 if e.x > d[1] else 0), d[0])
                self.apply()
        for k in self.order:                                      # larghezze eventualmente cambiate col bordo
            try:
                self.width[k] = int(tv.column(k, "width"))
            except tk.TclError:
                pass
        self.persist()

    def _menu(self, e):
        if self.tv.identify_region(e.x, e.y) != "heading":
            return
        self._menu_col = self._col_at(e.x)
        if not self._menu_col:
            return "break"
        m = self.menu
        m.delete(0, "end")
        for lbl, a in (("Etichetta a sinistra", "w"), ("Etichetta al centro", "center"), ("Etichetta a destra", "e")):
            m.add_command(label=lbl, command=lambda a=a: self.set_anchor(self._menu_col, a))
        m.add_separator()
        m.add_command(label="Ripristina le colonne", command=self.reset)
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def set_anchor(self, col, a):
        self.anchor[col] = a
        self.apply()
        self.persist()

    def reset(self):
        self.order = [c[0] for c in self.cols]
        self.width = {c[0]: c[2] for c in self.cols}
        self.anchor = {c[0]: c[3] for c in self.cols}
        self.apply()
        self.persist()

    def persist(self):
        self.save(json.dumps({"order": self.order, "width": self.width, "anchor": self.anchor}))


def fmt_age(sec):
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m{sec % 60:02d}"
    return f"{sec // 3600}h{(sec % 3600) // 60:02d}"


class App(tk.Tk):
    def __init__(self, edition="flex"):
        super().__init__()
        self.edition = edition
        self.brand = (APP_NAME, __version__)
        self.title(f"{self.brand[0]} {self.brand[1]} by IU4JNR")
        self.geometry("1280x900")
        self.minsize(1240, 700)
        apply_theme(self)
        try:
            from .icon_data import ICON_PNG_B64
            self._icon = tk.PhotoImage(data=ICON_PNG_B64)
            self.iconphoto(True, self._icon)
        except Exception:
            pass
        self.cfg = Config.load()
        from . import i18n
        inst = i18n.read_install_lang()
        if inst and inst != self.cfg.ui_lang_inst:          # nuova scelta della lingua nell'installer: vale per menu e guida
            self.cfg.ui_lang_inst = inst
            self.cfg.ui_lang = self.cfg.help_lang = inst
        elif not self.cfg.ui_lang:
            self.cfg.ui_lang = self.cfg.help_lang or "it"
        i18n.install(self.cfg.ui_lang)
        import re
        if re.fullmatch(r"\d+x\d+[+-]\d+[+-]\d+", self.cfg.win_geometry or ""):
            self.geometry(self.cfg.win_geometry)
        self.dxcc = Dxcc()
        self.dxcc.auto_load(self.cfg.cty_path)
        self.worked = WorkedDB()
        self.q = queue.Queue()
        self.master_db = MasterDB()
        self.master_db.auto_load(self.cfg.master_path)
        set_master(self.master_db)
        self.ctl = None
        self._make_ctl()
        self.spots_all = []
        self._snap = None
        self.decoders = []
        self.iid_spot = {}
        self.sort = ("utc", True)
        self._busy = False
        self._tick_n = 0
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(REFRESH_MS, self._tick)
        self._set_status()
        self.pane_out = True
        self._apply_layout()
        self.after(200, self._restore_sashes)
        self.view.show_message("Non connesso: premi Connetti")
        self._log(f"Paesi: {self.dxcc.source} ({self.dxcc.count} entità)")
        if self.cfg.check_updates and not os.environ.get("FMD_NO_UPDATE_CHECK"):
            self.after(2500, self._check_update_async)
        self.view.eibi_fn = self._eibi_marks
        self._eibi_start()
        self._client_dlg = None
        if self.cfg.ask_client and not os.environ.get("FMD_NO_STARTUP_DIALOG"):
            self.after(400, self._open_client_dialog)
        self.after(900, self._changelog_when_free)
        self._apply_client_ui()

    def _open_client_dialog(self):
        self._client_dlg = ClientChoiceDialog(self)

    def _changelog_when_free(self):
        """Prima partenza dopo l'installazione o l'aggiornamento: finestra con le novita' della versione (una volta sola)."""
        if os.environ.get("FMD_NO_STARTUP_DIALOG") or os.environ.get("FMD_NO_CHANGELOG"):
            return
        from . import __version__
        from .changelog import has_news, ChangelogDialog
        ver = re.sub(r"[^0-9.]", "", __version__).strip(".")
        if self.cfg.seen_version == ver:
            return
        d = getattr(self, "_client_dlg", None)
        try:
            busy = d is not None and d.winfo_exists()
        except tk.TclError:
            busy = False
        if busy:                                              # prima la scelta del ricevitore, poi le novita'
            self.after(700, self._changelog_when_free)
            return
        self.cfg.seen_version = ver
        self.cfg.save()
        if has_news(ver):
            self._news_dlg = ChangelogDialog(self, ver, getattr(self.cfg, "ui_lang", "it") or "it", (BG, PANEL, FG, MUTED, ACCENT))

    def _make_ctl(self):
        """Controller del ricevitore scelto: SDRconnect (WebSocket API) oppure Flex / AetherSDR / TCI."""
        if self.cfg.client == "sdrconnect":
            from .sdrconnect import SdrConnectController as C
        else:
            from .app import Controller as C
        ctl = C(self.cfg, lambda m: self.q.put(("log", m)),
                lambda s: self.q.put(("spot", s)), self.dxcc, self.worked, self.master_db,
                lambda s: self.q.put(("unspot", s)))
        ctl.on_wide = lambda it: self.q.put(("wide", it))
        self.ctl = ctl
        return ctl

    def _ensure_ctl(self):
        """Prima di collegarsi: il controller deve essere quello del ricevitore scelto."""
        want_sdrc = self.cfg.client == "sdrconnect"
        if (self.ctl.__class__.__name__ == "SdrConnectController") != want_sdrc:
            try:
                self.ctl.disconnect()
            except Exception:
                pass
            self._make_ctl()

    # ------------------------------------------------------------------ UI
    def _build(self):
        top = ttk.Frame(self, padding=(10, 8, 10, 2))
        top.pack(fill="x")
        from . import registration as _reg
        topL = ttk.Frame(top)                               # sinistra: ricevitore e connessione
        topL.pack(side="left")
        topR = ttk.Frame(top)                               # destra: Impostazioni, Registrazione, Aiuto, Report bug, lingua
        topR.pack(side="right")
        self._topL, self._topR = topL, topR
        tk.Frame(top, width=1, height=48, bg=BG).pack(side="left")       # altezza minima: ci sta la tazzina con la scritta
        self.btn_reg = ttk.Button(topR, text=_reg.texts(self.cfg.ui_lang)["btn"], command=self._open_registration)
        self.lbl_radio = ttk.Label(topL, text="Radio")
        self.lbl_radio.pack(side="left")
        self._shown_client = self.cfg.client
        self.proto_v = tk.StringVar(value=CLIENTS[self.cfg.client])
        self.proto_cb = ttk.Combobox(topL, textvariable=self.proto_v, width=11, state="readonly",
                                     values=list(CLIENTS.values()))
        self.proto_cb.pack(side="left", padx=(6, 0))
        self.proto_cb.bind("<<ComboboxSelected>>", lambda e: self._proto_changed())
        self.ip = tk.StringVar(value=self._host_of(self.cfg.client))
        self.ip_cb = ttk.Combobox(topL, textvariable=self.ip, width=24)
        self.ip_cb.pack(side="left", padx=(6, 4))
        self.tci_port_v = tk.StringVar(value=str(self.cfg.tci_port))
        self.tci_port_e = ttk.Entry(topL, textvariable=self.tci_port_v, width=6)
        self.btn_search = ttk.Button(topL, text="Cerca", command=self._discover)
        self.btn_search.pack(side="left")
        self.btn = ttk.Button(topL, text="Connetti", style="Accent.TButton", command=self._toggle)
        self.btn.pack(side="left", padx=8)
        self.led = tk.Label(topL, text="●", fg=MUTED, bg=BG, font=("Segoe UI", 14))
        self.led.pack(side="left")
        # ordine a destra (da sinistra): Impostazioni, Registrazione, Aiuto, Report bug, lingua
        ttk.Button(topR, text=("IT" if self.cfg.ui_lang == "en" else "EN"), width=3, command=self._toggle_lang).pack(side="right", padx=(4, 0))
        ttk.Button(topR, text="Report bug", command=self._report_bug).pack(side="right", padx=(4, 0))
        ttk.Button(topR, text="Aiuto", command=self._help).pack(side="right", padx=(4, 0))
        self.btn_reg.pack(side="right", padx=(4, 0))
        ttk.Button(topR, text="Impostazioni…", command=self._settings).pack(side="right")
        # Buy me a coffee: al centro, tazzina con la scritta sotto
        self.btn_coffee = CoffeeButton(top, self._donate)
        top.bind("<Configure>", lambda e: self._place_coffee())
        self.btn_update = ttk.Button(topR, text="Aggiorna", style="Accent.TButton", command=self._do_update)   # visibile solo con una release piu' recente
        self._update_info = None

        bar = ttk.Frame(self, padding=(10, 6, 10, 2))
        bar.pack(fill="x")
        bar2 = ttk.Frame(self, padding=(10, 0, 10, 2))          # seconda riga: WSPR e Marittimo (la prima e' piena)
        bar2.pack(fill="x")
        from .bands import EXTRA_PLAN
        self.band_btns = {}
        self._sel = None                 # unico pulsante verde: GEN HF
        ttk.Label(bar, text="Ham Band").pack(side="left", padx=(0, 4))
        self.band_var = tk.StringVar(value="")
        self.band_cb = ttk.Combobox(bar, textvariable=self.band_var, state="readonly", width=6,
                                    values=[n for n in BAND_ORDER if n not in EXTRA_PLAN])
        self.band_cb.pack(side="left")
        self.band_cb.bind("<<ComboboxSelected>>", lambda e: self._band(self.band_var.get()))
        self._lbl_decode = ttk.Label(bar, text="Decodifica")
        self._lbl_decode.pack(side="left", padx=(8, 3))
        self.mode_var = tk.StringVar(value=MODE_LABELS[self.cfg.decode_mode])
        cb = ttk.Combobox(bar, textvariable=self.mode_var, state="readonly", width=10,
                          values=[MODE_LABELS[m] for m in MODES])
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self._mode_changed)
        self._build_modes_menu(bar)
        ttk.Label(bar, text="Filtro").pack(side="left", padx=(8, 2))
        self.v_bw = tk.StringVar(value=f"{int(self.cfg.cw_bw)} Hz")
        bwc = ttk.Combobox(bar, textvariable=self.v_bw, state="readonly", width=7,
                           values=[f"{b} Hz" for b in BW_CHOICES])
        bwc.pack(side="left")
        bwc.bind("<<ComboboxSelected>>", lambda e: setattr(self.cfg, "cw_bw", float(self.v_bw.get().split()[0])))
        self.time_btns = {}
        for name in ("DCF77", "MSF", "LF/NDB", "MW", "GEN HF"):    # orologi, onde lunghe, onde medie, GEN HF
            if name in ("DCF77", "MSF"):
                b = ttk.Button(bar, text=name, style="Band.TButton", width=6, command=lambda n=name: self._timesig_pick(n))
                self.time_btns[name] = b
            else:
                b = ttk.Button(bar, text=name, style="Band.TButton", width=max(4, len(name) + 1),
                               command=lambda n=name: self._band(n))
                self.band_btns[name] = b
            b.pack(side="left", padx=(10 if name == "DCF77" else 1, 1))
        self.wide_btns = {}
        self._vhf_bar = bar
        self.vhf_widgets = []                  # pulsanti e schede visibili solo con SDRconnect
        b = ttk.Button(bar, text="V/U/SHF", style="Band.TButton", width=8, command=lambda: self._band("V/U/SHF"))
        self.band_btns["V/U/SHF"] = b
        self.vhf_widgets.append(b)
        for name, key in (("ACARS", "mode_acars"), ("VDL2", "mode_vdl2")):
            b = ttk.Button(bar, text=name, style="Band.TButton", width=6, command=lambda n=name, k=key: self._wide_mode(n, k))
            self.wide_btns[key] = b
            self.vhf_widgets.append(b)
        b = ttk.Button(bar, text="FM", style="Band.TButton", width=4, command=lambda: self._wide_mode("RDS", "mode_rds"))   # ex RDS: banda FM
        self.wide_btns["mode_rds"] = b
        self.fm_btn = b
        self.vhf_widgets.append(b)
        from .wspr import band_labels
        self.wspr_var = tk.StringVar(value=tr("Scegli banda"))
        self.wspr_cb = ttk.Combobox(bar2, textvariable=self.wspr_var, state="readonly", width=12, values=band_labels(60.0))
        ttk.Label(bar2, text="WSPR").pack(side="left", padx=(0, 4))
        self.wspr_cb.pack(side="left", padx=(0, 1))
        self.wspr_cb.bind("<<ComboboxSelected>>", lambda e: self._wspr_pick(self.wspr_var.get()))
        self.mar_var = tk.StringVar(value=tr("Scegli frequenza"))
        self.mar_cb = ttk.Combobox(bar2, textvariable=self.mar_var, state="readonly", width=16,
                                   values=[f"NAVTEX {f:g} kHz" for f in (518.0, 490.0, 4209.5, 8416.5, 12579.0, 16806.5)])
        ttk.Label(bar2, text="Marittimo").pack(side="left", padx=(14, 4))
        self.mar_cb.pack(side="left", padx=(0, 1))
        self.mar_cb.bind("<<ComboboxSelected>>", lambda e: self._navtex_pick(self.mar_var.get()))
        from .dsc import DSC_KHZ
        self.dsc_var = tk.StringVar(value=tr("Scegli canale"))
        self.dsc_cb = ttk.Combobox(bar2, textvariable=self.dsc_var, state="readonly", width=16,
                                   values=[f"DSC {f:g} kHz" for f in DSC_KHZ])
        ttk.Label(bar2, text="DSC").pack(side="left", padx=(14, 4))
        self.dsc_cb.pack(side="left", padx=(0, 1))
        self.dsc_cb.bind("<<ComboboxSelected>>", lambda e: self._dsc_pick(self.dsc_var.get()))
        # a destra della seconda riga: palette e frequenza del VFO (modificabile)
        ttk.Label(bar2, text="MHz", style="Muted.TLabel").pack(side="right", padx=(2, 0))
        self.vfo_var = tk.StringVar(value="")
        self.vfo_e = tk.Entry(bar2, textvariable=self.vfo_var, width=11, justify="right", font=("Consolas", 12, "bold"),
                              bg=PANEL2, fg="#ffffff", insertbackground="#ffffff", relief="flat", highlightthickness=1,
                              highlightbackground=LINE, highlightcolor=ACCENT, disabledbackground=PANEL2, disabledforeground=MUTED)
        self.vfo_e.pack(side="right")
        self.vfo_e.bind("<Return>", self._vfo_apply)
        self.vfo_e.bind("<KP_Enter>", self._vfo_apply)
        self.vfo_e.bind("<Escape>", lambda e: (self._vfo_show(force=True), self.focus_set()))
        self.vfo_e.bind("<FocusOut>", lambda e: self._vfo_show(force=True))
        self._vfo_shown = None
        ttk.Label(bar2, text="VFO").pack(side="right", padx=(10, 4))
        self.pal_btn = ttk.Menubutton(bar2, text="Palette", width=8)
        self.pal_menu = tk.Menu(self.pal_btn, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        self.pal_btn["menu"] = self.pal_menu
        self.pal_btn.pack(side="right", padx=(0, 6))
        self.sig_var = tk.StringVar(value="")                # classificazione del segnale sotto il VFO
        self.sig_lbl = ttk.Label(bar2, textvariable=self.sig_var, style="Muted.TLabel", width=38, anchor="e")
        self.sig_lbl.pack(side="right", padx=(0, 10))
        self._sig_t = 0.0
        self.wf_pal_v = tk.StringVar(value=self.cfg.wf_palette)
        self.pan_pal_v = tk.StringVar(value=self.cfg.pan_palette)
        sub_w = tk.Menu(self.pal_menu, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        for n in PALETTES:
            sub_w.add_radiobutton(label=n, value=n, variable=self.wf_pal_v, command=self._palette_changed)
        sub_p = tk.Menu(self.pal_menu, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        for n in PAN_COLORS:
            sub_p.add_radiobutton(label=n, value=n, variable=self.pan_pal_v, command=self._palette_changed)
        self.pal_menu.add_cascade(label="Waterfall", menu=sub_w)
        self.pal_menu.add_cascade(label="Panadapter", menu=sub_p)
        ttk.Label(bar2, text="HFDL").pack(side="left", padx=(14, 4))
        self.hfdl_btn = ttk.Menubutton(bar2, text=tr("Scegli banda"), width=14)
        self.hfdl_menu = tk.Menu(self.hfdl_btn, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED, postcommand=self._hfdl_menu_fill)
        self._hfdl_menu_fill()
        self.hfdl_btn["menu"] = self.hfdl_menu
        self.hfdl_btn.pack(side="left", padx=(0, 1))
        self.range_lbl = ttk.Label(bar, text="", style="Muted.TLabel", width=9)   # troncato
        # self.range_lbl non e' visibile nella barra (poco spazio): il bandplan attivo e' nel menu Decodifica e nel log
        self.cursor_lbl = ttk.Label(bar, text="", font=FONT_MONO)
        self.cursor_lbl.pack(side="right")
        self.v_spec = tk.BooleanVar(value=self.cfg.show_spec)
        self.v_wf = tk.BooleanVar(value=self.cfg.show_wf)
        self.v_out = tk.BooleanVar(value=self.cfg.show_bottom)
        for txt, var in (("Output", self.v_out), ("Waterfall", self.v_wf), ("Panadapter", self.v_spec)):
            ttk.Checkbutton(bar, text=txt, variable=var, command=self._apply_layout).pack(side="right", padx=4)
        self.v_afc = tk.BooleanVar(value=self.cfg.afc)       # AFC: nelle finestre di decodifica CW/RTTY (variabile condivisa)
        self.v_afc.trace_add("write", lambda *a: setattr(self.cfg, "afc", bool(self.v_afc.get())))
        for txt, fn in (("1:1", lambda: self.view.reset_zoom()), ("−", lambda: self.view.zoom_by(1 / 0.6)),
                        ("+", lambda: self.view.zoom_by(0.6))):
            ttk.Button(bar, text=txt, width=3, command=fn).pack(side="right", padx=2)

        self.main_pw = tk.PanedWindow(self, orient="vertical", sashwidth=6, sashrelief="flat",
                                      bg="#2a3340", borderwidth=0)
        self.main_pw.pack(fill="both", expand=True, padx=10, pady=(4, 0))
        self.view = SpectrumView(self.main_pw, self._tune, self._motion)
        self.view.set_palettes(self.cfg.wf_palette, self.cfg.pan_palette)
        self.view.on_context = self.open_decoder_at
        self.view.on_call_click = self._pick_call_on_spots
        self.view.call_label = self._call_label
        self.bottom = tk.Frame(self.main_pw, bg=BG, highlightthickness=1, highlightbackground=LINE, highlightcolor=LINE)
        # tk.Frame con bordo sottile: l'intero Output e' una finestra ben delimitata e si puo' staccare (wm manage)
        self.out_detached = False
        self.main_pw.add(self.view, minsize=60, stretch="always")
        self.main_pw.add(self.bottom, minsize=120, stretch="always")
        self.pane_view = True

        flt = ttk.Frame(self.bottom, padding=(8, 6, 6, 5))
        flt.pack(fill="x")
        self.out_btn = ArrowButton(flt, self._toggle_output_detach)       # freccia grigia in alto a destra: stacca / riaggancia
        self.out_btn.pack(side="right", padx=(8, 0))
        ttk.Label(flt, text="OUTPUT", font=FONT_B, foreground=ACCENT).pack(side="left", padx=(0, 14))
        tk.Frame(self.bottom, bg=LINE, height=1).pack(fill="x")             # filetto sotto l'intestazione
        ttk.Label(flt, text="SNR ≥").pack(side="left")
        self.f_snr = tk.StringVar(value=f"{self.cfg.view_min_snr:g}")
        sp = ttk.Spinbox(flt, from_=0, to=60, width=4, textvariable=self.f_snr, command=self._filters_changed)
        sp.pack(side="left", padx=(4, 10))
        sp.bind("<KeyRelease>", lambda e: self._filters_changed())
        ttk.Label(flt, text="Qualità ≥").pack(side="left")
        self.f_q = tk.StringVar(value=f"{self.cfg.view_min_quality:g}")
        sq = ttk.Spinbox(flt, from_=0, to=100, increment=5, width=4, textvariable=self.f_q,
                         command=self._filters_changed)
        sq.pack(side="left", padx=(4, 2))
        sq.bind("<KeyRelease>", lambda e: self._filters_changed())
        ttk.Label(flt, text="%").pack(side="left", padx=(0, 10))
        self.f_band = tk.StringVar(value="Tutte")            # filtro per banda rimosso dall'interfaccia: sempre "Tutte"
        self.f_cq = tk.BooleanVar(value=self.cfg.view_only_cq)
        ttk.Checkbutton(flt, text="Solo CQ/TEST/QRZ", variable=self.f_cq, command=self._filters_changed).pack(side="left", padx=(0, 10))
        self.f_new = tk.BooleanVar(value=False)              # "Solo nuovi" rimosso dall'interfaccia: sempre disattivo
        ttk.Label(flt, text="Cerca").pack(side="left")
        self.f_text = tk.StringVar()
        ent = ttk.Entry(flt, textvariable=self.f_text, width=16)
        ent.pack(side="left", padx=4)
        ent.bind("<KeyRelease>", lambda e: self._filters_changed())
        ttk.Button(flt, text="Cancella", command=self._clear_spots).pack(side="right")
        ttk.Button(flt, text="Esporta ADIF", command=lambda: self._export("adi")).pack(side="right", padx=4)
        ttk.Button(flt, text="Importa log ADIF…", command=self.import_adif).pack(side="right", padx=4)
        ttk.Button(flt, text="Esporta CSV", command=lambda: self._export("csv")).pack(side="right", padx=4)

        nb = ttk.Notebook(self.bottom)
        nb.pack(fill="both", expand=True, pady=(0, 4))
        self.nb = nb
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="Spot DX")
        self.spot_tab = tab
        self.spot_tv = ttk.Treeview(tab, columns=[c[0] for c in SPOT_COLS], show="headings")
        def _save_cols(js):
            self.cfg.spot_cols = js
            self.cfg.save()
        self.spot_cols = ColumnCustomizer(self.spot_tv, SPOT_COLS, lambda: self.cfg.spot_cols, _save_cols,
                                          sort_cmd=self._sort_by)
        sb = ttk.Scrollbar(tab, orient="vertical", command=self.spot_tv.yview)
        self.spot_tv.configure(yscrollcommand=sb.set)
        self.spot_tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.spot_tv.tag_configure(NEW_DXCC, background="#7a3b00", foreground="#ffe6c2", font=FONT_B)
        self.spot_tv.tag_configure(NEW_BAND, background="#52480a", foreground="#fff2a8")
        self.spot_tv.tag_configure(WORKED, foreground="#7d8a97")
        self.spot_tv.tag_configure("pick", background="#0b6b3a", foreground="#ffffff", font=FONT_B)   # call scelto sul panadapter
        self.spot_tv.bind("<Double-Button-1>", self._spot_dbl)
        self.spot_tv.bind("<Button-3>", self._spot_menu)
        self.menu = tk.Menu(self, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        self.menu.add_command(label="Sintonizza", command=self._menu_tune)
        self.menu.add_command(label="Finestra di decodifica", command=self._menu_decoder)
        self.menu.add_command(label="Copia nominativo", command=self._menu_copy)
        self._menu_spot = None

        tab2 = tk.Frame(nb, bg=BG)
        nb.add(tab2, text="Canali attivi")
        self.ch_tab = tab2
        cols = ("freq", "call", "mode", "afc", "snr", "wpm", "q", "eibi", "text")
        self.ch_tv = ttk.Treeview(tab2, columns=cols, show="headings")
        for c, t, w, a in (("freq", "kHz", 90, "e"), ("call", "Call", 100, "center"), ("mode", "Modo", 80, "center"),
                           ("afc", "AFC Δf Hz", 80, "center"), ("snr", "dB", 50, "center"), ("wpm", "WPM/Bd", 60, "center"), ("q", "Qualità", 70, "center"),
                           ("eibi", "Stazione (EiBi)", 150, "w"), ("text", "Testo decodificato", 900, "w")):
            self.ch_tv.heading(c, text=t)
            self.ch_tv.column(c, width=w, anchor=a, stretch=(c == "text"))
        self.ch_tv.pack(fill="both", expand=True)
        self.ch_tv.bind("<Double-Button-1>", self._ch_dbl)
        self.ch_tv.bind("<Button-3>", self._ch_ctx)

        self._build_time_tab(nb)
        self._build_hf_tab(nb)
        self._build_bc_tabs(nb)
        self._build_rbn_tab(nb)
        self.cfg.rbn_enabled = False                  # 1.10: scheda Spot RBN rimossa (RBN sempre spento)
        self.rbn_on.set(False)
        nb.hide(self._rbn_tab)
        self._build_wide_tab(nb)
        self._build_vuhf_tab(nb)
        self._build_wspr_tab(nb)
        self._detached = {}
        self._tab_order = []                           # ordine di partenza delle schede (per riagganciarle al posto giusto)

        tab3 = tk.Frame(nb, bg=BG)
        nb.add(tab3, text="Log")
        self.log = tk.Text(tab3, state="disabled", wrap="word", bg=PANEL, fg=FG, insertbackground=FG,
                           relief="flat", font=FONT_MONO, borderwidth=0)
        self.log.pack(fill="both", expand=True)
        self._tab_order = [nb.nametowidget(t) for t in nb.tabs()]
        nb.bind("<Button-3>", self._tab_menu)                # tasto destro sul titolo di una scheda: Stacca

        # barra di stato: stato connessione + log/Paesi a sinistra, nome, versione e autore a destra
        sbar = ttk.Frame(self)
        sbar.pack(fill="x", side="bottom", before=self.main_pw)
        self.status = ttk.Label(sbar, text="", style="Muted.TLabel", padding=(10, 0, 6, 6))
        self.status.pack(side="left")
        ttk.Label(sbar, text=f"{self.brand[0]} {self.brand[1]} by IU4JNR", style="Muted.TLabel",
                  padding=(6, 0, 10, 6)).pack(side="right")
        self.footer = ttk.Label(sbar, text="", style="Muted.TLabel", padding=(6, 0, 6, 6))
        self.footer.pack(side="left")

    # ------------------------------------------------------------ schede MW e FM
    def _build_bc_tabs(self, nb):
        from .bcgui import BroadcastPanel
        t = tk.Frame(nb, bg=BG)
        nb.add(t, text="MW")
        self._mw_tab = t
        self.mw_panel = BroadcastPanel(self, t, "MW")
        self.mw_panel.pack(fill="both", expand=True)
        t2 = tk.Frame(nb, bg=BG)
        nb.add(t2, text="FM")
        self._fm_tab = t2
        self.fm_panel = BroadcastPanel(self, t2, "FM")
        self.fm_panel.pack(fill="both", expand=True)
        nb.tab(t2, state="normal" if self.cfg.client == "sdrconnect" else "hidden")      # FM (RDS) solo con SDRconnect

    def _mw_tune(self, khz):
        """Doppio clic su una stazione MW: se non si e' gia' in MW porta il ricevitore sulle onde medie (AM, 8 kHz), poi sintonizza."""
        if not self.ctl.connected:
            return
        if self.cfg.wide_band != "MW":
            self._sel = "MW"
            self._auto_modes("MW")
            self.cfg.wide_band = "MW"
            self._update_band_buttons()
            threading.Thread(target=lambda: (self.ctl.go_band("MW"), self.ctl.tune(khz)), daemon=True).start()
        else:
            threading.Thread(target=self.ctl.tune, args=(khz,), daemon=True).start()

    def _fm_tune(self, khz):
        """Doppio clic su una stazione FM (SDRconnect): se non si e' in FM porta il ricevitore sulla banda FM, poi sintonizza."""
        if not self.ctl.connected or self.cfg.client != "sdrconnect":
            return
        if self.cfg.wide_band != "V/U/SHF" or not self.cfg.mode_rds:
            self._wb_set_t = time.time()
            self._sel = "RDS"
            self._set_modes(("mode_rds",))
            self.cfg.wide_band = "V/U/SHF"
            self._update_band_buttons()
            threading.Thread(target=lambda: (self.ctl.preset_wide("RDS"), self.ctl.tune(khz)), daemon=True).start()
        else:
            threading.Thread(target=self.ctl.tune, args=(khz,), daemon=True).start()

    # ---- schede staccabili: ogni scheda diventa una finestra a se' (wm manage) e si riaggancia chiudendola
    def _tab_menu(self, ev):
        try:
            idx = self.nb.index(f"@{ev.x},{ev.y}")
            frame = self.nb.nametowidget(self.nb.tabs()[idx])
        except (tk.TclError, IndexError, KeyError):
            return
        m = tk.Menu(self, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff")
        m.add_command(label=self._L("Stacca la scheda in una finestra", "Detach tab into a window"),
                      command=lambda: self._detach_tab(frame))
        m.add_command(label=self._L("Stacca tutto l'Output in una finestra", "Detach the whole Output into a window"),
                      command=self._detach_output, state="disabled" if self.out_detached else "normal")
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    def _toggle_output_detach(self):
        (self._attach_output if self.out_detached else self._detach_output)()

    def _detach_output(self, geometry="1100x520"):
        """L'intera finestra Output (filtri + schede) in una finestra a se': il pannello principale resta con panadapter e waterfall."""
        if self.out_detached:
            return False
        if self.pane_out:
            self.main_pw.forget(self.bottom)
            self.pane_out = False
        self.tk.call("wm", "manage", str(self.bottom))
        self.tk.call("wm", "title", str(self.bottom), f"Output - {APP_NAME}")
        self.tk.call("wm", "geometry", str(self.bottom), geometry)
        self.tk.call("wm", "protocol", str(self.bottom), "WM_DELETE_WINDOW", self.register(self._attach_output))
        self.out_detached = True
        self.v_out.set(True)
        self.out_btn.set_mode("attach")
        self._apply_layout()
        return True

    def _attach_output(self):
        if not self.out_detached:
            return False
        self.tk.call("wm", "forget", str(self.bottom))
        self.out_detached = False
        self.pane_out = False
        self.v_out.set(True)
        self.out_btn.set_mode("detach")
        self._apply_layout()
        self._restore_sashes()
        return True

    def _detach_tab(self, frame, geometry="980x460"):
        if frame in self._detached or str(frame) not in self.nb.tabs():
            return False
        title = self.nb.tab(frame, "text")
        self.nb.forget(frame)
        self.tk.call("wm", "manage", str(frame))
        self.tk.call("wm", "title", str(frame), f"{title} - {APP_NAME}")
        self.tk.call("wm", "geometry", str(frame), geometry)
        self.tk.call("wm", "protocol", str(frame), "WM_DELETE_WINDOW", self.register(lambda f=frame: self._attach_tab(f)))
        self._detached[frame] = title
        return True

    def _attach_tab(self, frame):
        if frame not in self._detached:
            return False
        title = self._detached.pop(frame)
        self.tk.call("wm", "forget", str(frame))
        tabs = self.nb.tabs()
        pos = sum(1 for f in self._tab_order[:self._tab_order.index(frame)] if str(f) in tabs)
        self.nb.insert(pos, frame, text=title)
        return True

    # ------------------------------------------------------------ PACKET HF
    WIDE_HINT_HF = ("HFDL: scegli il canale con il menu HFDL della barra. "
                    "Packet HF 300 baud (sintonizza lo slice, es. 14.103 MHz): testo nella scheda Maritime decoder.")
    WIDE_HINT_SDRC = ("Pulsanti ACARS, VDL2 e HFDL: portano SDRconnect sulla frequenza e sul modo giusti. "
                      "Sintonizza il cursore sul canale da decodificare. Packet e RDS: scheda V/UHF decoder.")

    # ------------------------------------------------------------ Maritime decoder
    def _build_time_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="Time Signals")
        self.time_tab = tab
        from .timegui import TimeSignalsPanel
        self.time_panel = TimeSignalsPanel(self, tab)
        self.time_panel.pack(fill="both", expand=True)

    def _build_hf_tab(self, nb):
        """Quattro riquadri con i testi dei 4 segnali piu' forti in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF."""
        from .hfview import HfStreams, N_SLOTS
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="Maritime decoder")
        self._hf_tab = tab
        self.hf_streams = HfStreams()
        self._last_chans = []
        self._ch_ids = {}                       # riga dei Canali attivi -> id del canale del motore
        bar = ttk.Frame(tab, padding=(6, 4))
        bar.pack(fill="x")
        ttk.Label(bar, text="I 4 segnali piu' forti decodificati in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF: "
                            "un riquadro per segnale.", style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Cancella", command=self._hf_clear).pack(side="right")
        grid = ttk.Frame(tab)
        grid.pack(fill="both", expand=True)
        for i in range(2):
            grid.columnconfigure(i, weight=1, uniform="hf")
            grid.rowconfigure(i, weight=1, uniform="hf")
        self.hf_head, self.hf_txt, self.hf_shown = [], [], [None] * N_SLOTS
        for i in range(N_SLOTS):
            box = ttk.Frame(grid, padding=2)
            box.grid(row=i // 2, column=i % 2, sticky="nsew")
            h = ttk.Label(box, text="", style="Muted.TLabel", padding=(4, 2))
            h.pack(fill="x")
            t = tk.Text(box, height=6, width=30, wrap="char", state="disabled", bg=DEC_BG, fg=DEC_FG,
                        relief="flat", font=FONT_MONO, borderwidth=0)
            t.pack(fill="both", expand=True)
            self.hf_head.append(h)
            self.hf_txt.append(t)
        self._hf_render(force=True)
        self._hf_idle()

    def _hf_idle(self):
        """Libera i riquadri senza nuovo testo da oltre 60 s anche quando non arrivano snapshot (es. radio scollegata)."""
        try:
            self._hf_render()
        except Exception:
            pass
        self.after(5000, self._hf_idle)

    def _hf_clear(self):
        self.hf_streams.clear()
        self._hf_render(force=True)

    def _hf_update(self, channels):
        self._last_chans = channels
        try:
            self.hf_streams.update_channels(channels, time.time())
            self._hf_render()
        except Exception:
            pass

    def _hf_render(self, force=False):
        sel = self.hf_streams.select(time.time())
        for i, (key, s) in enumerate(sel):
            if s is None:
                head, text = "— in attesa di un segnale", ""
            else:
                head = f"{s['label']}   {s['freq']:.2f} kHz   {s['snr']:+.0f} dB"
                text = s["text"]
            if not force and self.hf_shown[i] == (head, text):
                continue
            self.hf_shown[i] = (head, text)
            self.hf_head[i].configure(text=head)
            t = self.hf_txt[i]
            t.configure(state="normal")
            t.delete("1.0", "end")
            t.insert("end", text)
            t.see("end")
            t.configure(state="disabled")

    # ------------------------------------------------------------ V/UHF decoder
    def _build_vuhf_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="V/UHF decoder")
        self._vuhf_tab = tab
        bar = ttk.Frame(tab, padding=(6, 4))
        bar.pack(fill="x")
        ttk.Label(bar, text="Packet AX.25 (V/U/SHF) e RDS (Wide FM): usa i pulsanti Packet/RDS della barra (SDRconnect).",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Cancella", command=self._vuhf_clear).pack(side="right")
        cols = (("utc", "UTC", 56, "center"), ("kind", "Tipo", 56, "center"), ("freq", "kHz", 90, "e"),
                ("id", "ID / Reg.", 110, "w"), ("text", "Contenuto", 760, "w"))
        tv = ttk.Treeview(tab, columns=[c[0] for c in cols], show="headings", height=4)
        for c, t, w, a in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor=a, stretch=(c == "text"))
        sb = ttk.Scrollbar(tab, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("RDS", foreground="#ffd479")
        tv.tag_configure("Packet", foreground="#c9a7ff")
        tv.tag_configure("bad", foreground="#7d8a97")
        self.vuhf_tv = tv
        self.vuhf_rows = {}

    def _vuhf_clear(self):
        self.vuhf_tv.delete(*self.vuhf_tv.get_children())
        self.vuhf_rows.clear()

    def _build_wide_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="Aeronautical")
        self._wide_tab = tab
        bar = ttk.Frame(tab, padding=(6, 4))
        bar.pack(fill="x")
        self._wide_hint = ttk.Label(bar, text=self.WIDE_HINT_HF, style="Muted.TLabel")
        self._wide_hint.pack(side="left")
        ttk.Button(bar, text="Cancella", command=self._wide_clear).pack(side="right")
        cols = (("utc", "UTC", 56, "center"), ("kind", "Tipo", 56, "center"), ("freq", "kHz", 90, "e"),
                ("id", "ID / Reg.", 110, "w"), ("text", "Contenuto", 760, "w"))
        # meta' scheda: tabella; meta' scheda: mappa HFDL con stazioni di terra e aeromobili
        pw = tk.PanedWindow(tab, orient="horizontal", sashwidth=6, sashrelief="flat", bg="#2a3340", borderwidth=0)
        pw.pack(fill="both", expand=True)
        upper = ttk.Frame(pw)
        tv = ttk.Treeview(upper, columns=[c[0] for c in cols], show="headings", height=4)
        for c, t, w, a in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor=a, stretch=(c == "text"))
        sb = ttk.Scrollbar(upper, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        from .geo import grid_to_latlon
        self.hfdl_map = HfdlMap(pw, home=grid_to_latlon(self.cfg.my_grid))
        pw.add(upper, minsize=200, stretch="always")
        self._wide_pw = pw
        self._map_shown = False
        self._map_sync()
        tv.tag_configure("PktHF", foreground="#e0b0ff")
        tv.tag_configure("HFDL", foreground="#7fd6ff")
        tv.tag_configure("RDS", foreground="#ffd479")
        tv.tag_configure("VDL2", foreground="#8fe3a2")
        tv.tag_configure("Packet", foreground="#c9a7ff")
        tv.tag_configure("bad", foreground="#7d8a97")
        self.wide_tv = tv
        self.wide_rows = {}                      # chiave -> iid
        self.ctl.on_wide = lambda it: self.q.put(("wide", it))

    def _map_sash(self):
        pw = self._wide_pw
        try:
            if self._map_shown and len(pw.panes()) == 2 and pw.winfo_width() > 400:
                pw.sash_place(0, max(200, pw.winfo_width() // 2), 0)
        except tk.TclError:
            pass

    def _map_sync(self):
        """La mappa HFDL compare solo se il decoder HFDL e' selezionato; altrimenti la tabella usa tutta la scheda."""
        want = bool(getattr(self.cfg, "mode_hfdl", False))
        pw = self._wide_pw
        try:
            if want and not self._map_shown:
                pw.add(self.hfdl_map, minsize=200, stretch="always")
                self._map_shown = True
                self.after(300, self._map_sash)
            elif not want and self._map_shown:
                pw.forget(self.hfdl_map)
                self._map_shown = False
        except tk.TclError:
            pass
        self.after(700, self._map_sync)

    # ------------------------------------------------------------ WSPR
    def _build_wspr_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="WSPR")
        self.wspr_tab = tab
        bar = ttk.Frame(tab, padding=(6, 4))
        bar.pack(fill="x")
        ttk.Label(bar, text="Scegli la banda con il menu WSPR nella barra: il ricevitore va sul dial in USB. "
                            "Le decodifiche compaiono a ogni minuto pari (finestra di 2 minuti).",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Cancella", command=self._wspr_clear).pack(side="right")
        self.wspr_status = ttk.Label(bar, text="", style="Muted.TLabel")
        self.wspr_status.pack(side="right", padx=8)
        cols = (("utc", "UTC", 70, "center"), ("snr", "dB", 44, "center"), ("dt", "DT", 50, "center"),
                ("freq", "MHz", 100, "e"), ("call", "Nominativo", 110, "w"), ("grid", "Locatore", 70, "center"),
                ("dbm", "dBm", 50, "center"), ("entity", "Paese", 260, "w"))
        # a sinistra le stazioni decodificate, a destra la mappa sintetica
        pw = tk.PanedWindow(tab, orient="horizontal", sashwidth=6, sashrelief="flat", bg="#2a3340", borderwidth=0)
        pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw)
        tv = ttk.Treeview(left, columns=[c[0] for c in cols], show="headings", height=6)
        for c, t, w, a in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor=a, stretch=(c == "entity"))
        sb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        from .geo import grid_to_latlon
        self.wspr_map = WsprMap(pw, home=grid_to_latlon(self.cfg.my_grid))
        pw.add(left, minsize=300, stretch="always")
        pw.add(self.wspr_map, minsize=260, stretch="always")
        self._wspr_pw = pw
        self.after(400, lambda: self._wspr_sash())
        self.wspr_tv = tv
        self.wspr_rows = {}

    def _wspr_sash(self):
        pw = self._wspr_pw
        try:
            if pw.winfo_width() > 600:
                pw.sash_place(0, pw.winfo_width() // 2, 0)
            else:
                self.after(400, self._wspr_sash)
        except tk.TclError:
            pass

    def _wspr_clear(self):
        self.wspr_tv.delete(*self.wspr_tv.get_children())
        self.wspr_rows.clear()
        self.wspr_map.clear()

    def _wspr_item(self, it):
        tv = self.wspr_tv
        ent = ""
        try:
            e = self.dxcc.lookup(it["id"])
            ent = (getattr(e, "name", None) or (e.get("name") if isinstance(e, dict) else "") or "") if e else ""
        except Exception:
            pass
        vals = (time.strftime("%H:%M", time.gmtime(it["time"])), f"{it['snr']:+d}", f"{it['dt']:+.1f}",
                f"{it['freq_khz'] / 1000.0:.6f}", it["id"], it["grid"], it["dbm"], ent)
        if it["key"] in self.wspr_rows and tv.exists(self.wspr_rows[it["key"]]):
            return
        self.wspr_rows[it["key"]] = tv.insert("", 0, values=vals)
        try:
            if self.wspr_map.add(it["id"], it["grid"], it["snr"], it["freq_khz"] / 1000.0, it["time"]):
                self.wspr_map.redraw()
        except Exception:
            pass
        self._log(f"WSPR {it['id']} {it['grid']} {it['dbm']} dBm  {it['snr']:+d} dB  {it['freq_khz'] / 1000.0:.6f} MHz")
        kids = tv.get_children()
        if len(kids) > 500:
            tv.delete(*kids[500:])
        self.wspr_status.configure(text=f"{len(kids)} decodifiche")

    def _wide_clear(self):
        self.wide_tv.delete(*self.wide_tv.get_children())
        self.wide_rows.clear()
        self.hfdl_map.clear()

    def _wide_item(self, it):
        if it.get("kind") == "TIME":
            try:
                self.time_panel.update_item(it)
            except Exception:
                pass
            return
        if it.get("kind") == "WSPR":
            return self._wspr_item(it)
        if it.get("kind") == "PktHF":                       # Packet HF: riquadri della scheda "Maritime decoder"
            try:
                self.hf_streams.add_packet(it, time.time())
                self._hf_render()
            except Exception:
                pass
            self._log(f"Packet HF {it['freq_khz'] / 1000:.4f} MHz {it['id']}: {it['text'][:90]}")
            return
        if it.get("kind") == "RDS":
            try:
                self.fm_panel.rds_item(it)
            except Exception:
                pass
        vu = it.get("kind") in ("Packet", "RDS")           # V/UHF: scheda "V/UHF decoder"; il resto in "Aeronautical"
        tv = self.vuhf_tv if vu else self.wide_tv
        rows = self.vuhf_rows if vu else self.wide_rows
        vals = (time.strftime("%H:%M:%S", time.gmtime(it["time"])), it["kind"], f"{it['freq_khz']:.3f}", it["id"],
                it["text"])
        tags = (it["kind"],) if it["ok"] else ("bad",)
        if it.get("kind") == "HFDL":
            try:
                if it.get("gs") is not None:
                    self.hfdl_map.heard_gs(it["gs"], it["time"])
                if it.get("lat") is not None:
                    m = re.search(r"AC (\S+)", it.get("id", ""))
                    lab = it.get("flight") or (m.group(1) if m else "?")
                    self.hfdl_map.add_position(lab, lab, it["lat"], it["lon"], it["time"])
                self.hfdl_map.redraw()
            except Exception:
                pass
        iid = rows.get(it["key"])
        if iid and tv.exists(iid):
            tv.item(iid, values=vals, tags=tags)
        else:
            rows[it["key"]] = tv.insert("", 0, values=vals, tags=tags)
            self._log(f"{it['kind']} {it['freq_khz'] / 1000:.4f} MHz {it['id']}: {it['text'][:90]}")
            kids = tv.get_children()
            if len(kids) > 500:
                tv.delete(*kids[500:])

    # ------------------------------------------------------------ RBN
    RBN_COLS = (("utc", "UTC", 56, "center"), ("age", "Età", 52, "center"), ("call", "Spottato", 110, "w"),
                ("cont", "Cont", 44, "center"), ("freq", "kHz", 84, "e"), ("band", "Banda", 52, "center"),
                ("spotter", "Da (skimmer)", 110, "w"), ("scont", "Cont", 44, "center"), ("dir", "Direzione", 70, "center"),
                ("entity", "Paese", 170, "w"), ("snr", "dB", 40, "center"), ("mode", "Modo", 56, "center"),
                ("wpm", "WPM/Bd", 56, "center"))

    def _build_rbn_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        self._rbn_tab = tab
        nb.add(tab, text="Spot RBN")
        cfg = self.cfg
        bar = ttk.Frame(tab, padding=(6, 4))
        bar.pack(fill="x")
        self.rbn_on = tk.BooleanVar(value=cfg.rbn_enabled)
        ttk.Checkbutton(bar, text="Mostra spot RBN", variable=self.rbn_on, command=self._rbn_toggle).pack(side="left")
        ttk.Label(bar, text="  Min dB").pack(side="left")
        self.rbn_snr = tk.StringVar(value=f"{cfg.rbn_min_snr:g}")
        sp = ttk.Spinbox(bar, from_=0, to=60, increment=2, width=4, textvariable=self.rbn_snr, command=self._rbn_filters)
        sp.pack(side="left", padx=4)
        sp.bind("<KeyRelease>", lambda e: self._rbn_filters())
        ttk.Label(bar, text="Banda").pack(side="left", padx=(8, 0))
        self.rbn_band = tk.StringVar(value=cfg.rbn_band)
        cb = ttk.Combobox(bar, textvariable=self.rbn_band, width=6, state="readonly", values=["Tutte"] + BAND_ORDER)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._rbn_filters())
        self.rbn_mk = tk.BooleanVar(value=cfg.rbn_markers)
        ttk.Checkbutton(bar, text="Marcatori sullo spettro", variable=self.rbn_mk, command=self._rbn_filters).pack(side="left", padx=8)
        self.rbn_status = ttk.Label(bar, text="", style="Muted.TLabel")
        self.rbn_status.pack(side="right")
        for attr, label, cur in (("rbn_from_v", "Lo spotta (continente dello skimmer):", cfg.rbn_from),
                                 ("rbn_to_v", "Viene spottato (continente del segnale):", cfg.rbn_to)):
            row = ttk.Frame(tab, padding=(6, 0))
            row.pack(fill="x")
            ttk.Label(row, text=label, width=38).pack(side="left")
            sel = parse_conts(cur)
            vars_ = {}
            for c in CONTINENTS:
                v = tk.BooleanVar(value=c in sel)
                vars_[c] = v
                ttk.Checkbutton(row, text=c, variable=v, command=self._rbn_filters).pack(side="left", padx=2)
            setattr(self, attr, vars_)
        self.rbn_all = []
        tv = ttk.Treeview(tab, columns=[c[0] for c in self.RBN_COLS], show="headings", height=6)
        for c, t, w, a in self.RBN_COLS:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor=a, stretch=(c == "entity"))
        sb = ttk.Scrollbar(tab, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("cq", foreground="#9ad1ff")
        tv.bind("<Double-Button-1>", self._rbn_dbl)
        self.rbn_tv = tv
        self.rbn_iid = {}
        self.rbn_client = None
        if cfg.rbn_enabled:
            self.after(1500, self._rbn_start)

    def _rbn_sync_cfg(self):
        cfg = self.cfg
        cfg.rbn_enabled = self.rbn_on.get()
        cfg.rbn_from = ",".join(c for c, v in self.rbn_from_v.items() if v.get())
        cfg.rbn_to = ",".join(c for c, v in self.rbn_to_v.items() if v.get())
        try:
            cfg.rbn_min_snr = float(self.rbn_snr.get().replace(",", "."))
        except ValueError:
            cfg.rbn_min_snr = 0.0
        cfg.rbn_band = self.rbn_band.get()
        cfg.rbn_markers = self.rbn_mk.get()

    def _rbn_start(self):
        if self.rbn_client is None:
            self.rbn_client = RbnClient(self.cfg, self.dxcc, lambda m: self.q.put(("log", m)),
                                        lambda sp: self.q.put(("rbn", sp)))
        self.rbn_client.start()

    def _rbn_toggle(self):
        self._rbn_sync_cfg()
        if self.cfg.rbn_enabled:
            self._rbn_start()
        elif self.rbn_client:
            self.rbn_client.stop()
            self._log("RBN disattivato")
        self._refresh_rbn()

    def _rbn_filters(self):
        self._rbn_sync_cfg()
        self._refresh_rbn()

    def _rbn_visible(self):
        return [s for s in self.rbn_all if rbn_passes(s, self.cfg)] if self.cfg.rbn_enabled else []

    def _refresh_rbn(self):
        tv, now = self.rbn_tv, time.time()
        mx = self.cfg.spot_max_age
        if mx > 0:
            self.rbn_all[:] = [s for s in self.rbn_all if s["heard"] >= now - mx * 60]
        rows = sorted(self._rbn_visible(), key=lambda s: -s["heard"])
        tv.delete(*tv.get_children())
        self.rbn_iid = {}
        for s in rows[:500]:
            vals = (time.strftime("%H:%M", time.gmtime(s["time"])), fmt_age(now - s["heard"]), s["call"], s.get("cont", ""),
                    f"{s['freq_khz']:.1f}", s.get("band", ""), s.get("spotter", ""), s.get("spotter_cont", ""),
                    f"{s.get('spotter_cont') or '?'}→{s.get('cont') or '?'}", s.get("entity", ""), s["snr"],
                    s.get("mode", ""), s["wpm"])
            iid = tv.insert("", "end", values=vals, tags=("cq",) if s.get("cq") else ())
            self.rbn_iid[iid] = s
        c = self.rbn_client
        if not self.cfg.rbn_enabled:
            self.rbn_status.configure(text="RBN spento")
        else:
            self.rbn_status.configure(text=f"{'connesso' if c and c.connected else 'in connessione…'} - "
                                           f"{len(rows)}/{len(self.rbn_all)} spot")
        self.view.rbn_marks = ([(s["freq_khz"] * 1000.0, s["call"]) for s in rows if s["band"]]
                               if self.cfg.rbn_markers else [])

    def _rbn_dbl(self, _e):
        sel = self.rbn_tv.selection()
        s = self.rbn_iid.get(sel[0]) if sel else None
        if s:
            self._tune(s["freq_khz"], s.get("mode"))

    # ------------------------------------------------------------ layout
    def _apply_layout(self, first=False):
        spec, wf, out = self.v_spec.get(), self.v_wf.get(), self.v_out.get()
        self.view.set_visible(spec, wf)
        show_view = spec or wf
        if self.out_detached:                                # Output in una finestra a se': la casella la mostra / nasconde
            try:
                self.tk.call("wm", "deiconify" if out else "withdraw", str(self.bottom))
            except tk.TclError:
                pass
        out_pane = out and not self.out_detached
        for w, want, cur in ((self.view, show_view, self.pane_view), (self.bottom, out_pane, self.pane_out)):
            if want and not cur:
                self.main_pw.add(w, minsize=60 if w is self.view else 120, stretch="always")
            elif cur and not want:
                self.main_pw.forget(w)
        if show_view and out_pane:  # ordine: grafici sopra, tabelle sotto
            self.main_pw.forget(self.bottom)
            self.main_pw.add(self.bottom, minsize=120, stretch="always")
        self.pane_view, self.pane_out = show_view, out_pane
        if not (show_view or out):
            self.v_out.set(True)
            self._apply_layout()

    def _restore_sashes(self):
        try:
            if self.cfg.sash_main > 0 and self.pane_view and self.pane_out:
                self.main_pw.sash_place(0, 0, self.cfg.sash_main)
            if self.cfg.sash_spec > 0 and self.view.show_spec and self.view.show_wf:
                self.view.pw.sash_place(0, 0, self.cfg.sash_spec)
        except tk.TclError:
            pass

    def _save_layout(self):
        c = self.cfg
        try:
            c.win_geometry = self.geometry()
            c.show_spec, c.show_wf, c.show_bottom = self.v_spec.get(), self.v_wf.get(), self.v_out.get()
            if self.pane_view and self.pane_out:
                c.sash_main = int(self.main_pw.sash_coord(0)[1])
            if self.view.show_spec and self.view.show_wf:
                c.sash_spec = int(self.view.pw.sash_coord(0)[1])
        except (tk.TclError, ValueError):
            pass

    # ------------------------------------------------------------- utilita'
    def _log(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S ") + msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------------------------------- aggiornamenti
    def _open_registration(self):
        RegistrationDialog(self)

    def _L(self, it, en):
        return en if self.cfg.ui_lang == "en" else it

    def _check_update_async(self, fetch=None):
        """Cerca su GitHub una release piu' recente (in un thread: la rete lenta non blocca l'interfaccia)."""
        from . import updater

        def work():
            try:
                info = updater.check_latest(__version__, fetch)
            except Exception as e:
                self.q.put(("log", f"Controllo aggiornamenti non riuscito: {e}"))
                return
            if info:
                self.q.put(("update", info))
        threading.Thread(target=work, daemon=True).start()

    def _show_update(self, info):
        self._update_info = info
        self.btn_update.configure(text=self._L(f"Aggiorna a {info['version']}", f"Update to {info['version']}"))
        self.btn_update.pack(side="right", padx=6)
        self._log(self._L(f"Nuova versione disponibile: {info['version']} (installata: {__version__}). Premi «Aggiorna a {info['version']}».",
                          f"New version available: {info['version']} (installed: {__version__}). Press «Update to {info['version']}»."))

    def _do_update(self):
        from . import updater
        info = self._update_info
        if not info:
            return
        if not (updater.can_self_update() and info.get("url")):
            # senza installer (programma lanciato dai sorgenti, non Windows, o release senza Setup.exe) non si puo' aggiornare da qui
            why = self._L("L'aggiornamento automatico è possibile solo con la versione installata su Windows.",
                          "Automatic update is only possible with the installed Windows version.") if not updater.can_self_update() else \
                  self._L("La release non contiene l'installer.", "The release does not contain the installer.")
            if messagebox.askyesno(self._L("Aggiornamento", "Update"), self._L(
                    f"È disponibile la versione {info['version']}.\n{why}\nAprire la pagina della release?",
                    f"Version {info['version']} is available.\n{why}\nOpen the release page?")):
                import webbrowser
                webbrowser.open(info.get("page") or updater.RELEASES_PAGE)
            return
        # il clic su Aggiorna basta: scarica, chiude il programma, installa in silenzio e riavvia la nuova versione
        self._log(self._L(f"Aggiornamento alla versione {info['version']}: download dell'installer…",
                          f"Updating to version {info['version']}: downloading the installer…"))
        self.btn_update.configure(state="disabled", text=self._L("Download…", "Downloading…"))

        def work():
            try:
                path = updater.download(info["url"], lambda g, t: self.q.put(("updprog", (g, t))))
                self.q.put(("updready", path))
            except Exception as e:
                self.q.put(("upderr", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _update_ready(self, path):
        from . import updater
        try:
            self.ctl.disconnect()
        except Exception:
            pass
        updater.launch_installer(path)
        self._log(self._L("Installer avviato: il programma si chiude, si aggiorna da solo e si riapre.", "Installer started: the program closes, updates itself and reopens."))
        self.after(300, self._close)

    def _help(self, start=None, lang=None):
        from .helpwin import HelpWindow
        old = getattr(self, "_help_win", None)
        if old is not None and old.winfo_exists() and lang is None:
            old.lift()
            if start:
                old.show(start)
            return
        if lang:
            self.cfg.help_lang = lang
            self.cfg.save()
        lang = getattr(self.cfg, "help_lang", "it")
        self._help_win = HelpWindow(self, ("Help - " if lang == "en" else "Guida - ") + self.brand[0],
                                    dict(bg=BG, panel=PANEL, fg=FG, acc=ACCENT), start, lang)

    def _donate(self):
        import webbrowser
        try:
            url = self.cfg.donate_url
            if url in ("", "https://paypal.me/vitoMassimilano"):          # vecchio valore salvato: usa quello attuale
                url = DONATE_URL
            webbrowser.open(url)
        except Exception:
            pass

    def _settings(self):
        self._dlg = SettingsDialog(self)

    def config_changed(self):
        self.mode_var.set(MODE_LABELS[self.cfg.decode_mode])
        for k, v in self.mv.items():
            v.set(bool(getattr(self.cfg, k)))
        self.auto_var.set(bool(self.cfg.mode_auto))
        self.baud_var.set(self.cfg.rtty_baud)
        self.rev_var.set(self.cfg.rtty_reverse)
        self._modes_label()
        self.dxcc.auto_load(self.cfg.cty_path) if not self.dxcc.full else None
        if self.ctl.connected:
            self.ctl.apply_config()
        self._update_band_buttons()
        self._refresh_spots()

    def _build_modes_menu(self, bar):
        mb = ttk.Menubutton(bar, text="Modi", width=5)
        m = tk.Menu(mb, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
        mb["menu"] = m
        mb.pack(side="left", padx=(6, 0))
        self.modes_btn = mb
        self._modes_menu = m
        self._fill_modes_menu()

    def _fill_modes_menu(self):
        """(Ri)costruisce il menu Modi: ACARS, VDL2, RDS e Packet VHF compaiono solo con SDRconnect."""
        m = self._modes_menu
        m.delete(0, "end")
        self.mv = {}
        self.auto_var = tk.BooleanVar(value=bool(self.cfg.mode_auto))
        m.add_checkbutton(label="Riconoscimento automatico del modo", variable=self.auto_var,
                          command=self._modes_changed)
        m.add_separator()
        for key, label in (("mode_cw", "CW"), ("mode_rtty", "RTTY"), ("mode_psk31", "PSK31"),
                           ("mode_psk63", "PSK63"), ("mode_amtor", "AMTOR / SITOR / NAVTEX"), ("mode_pactor", "PACTOR"), ("mode_dsc", "DSC (GMDSS)"),
                           ("mode_hfpacket", "Packet HF 300 baud (USB sul VFO)")):
            v = tk.BooleanVar(value=bool(getattr(self.cfg, key)))
            self.mv[key] = v
            m.add_checkbutton(label=label, variable=v, command=self._modes_changed)
        m.add_separator()
        extra = [("mode_wspr", "WSPR (usa il menu WSPR della barra)"), ("mode_hfdl", "HFDL (usa il menu HFDL della barra)"),
                 ("mode_dcf77", "DCF77 (usa il pulsante DCF77 della barra)"), ("mode_msf", "MSF (usa il pulsante MSF della barra)")]
        if self.cfg.client == "sdrconnect":
            extra = [("mode_acars", "ACARS (VHF aeronautico)"), ("mode_vdl2", "VDL Mode 2 (136.975 MHz)"),
                     ("mode_rds", "RDS (Wide FM)"), ("mode_packet", "Packet (AX.25 / APRS, da 30 MHz)")] + extra
        for key, label in extra:
            v = tk.BooleanVar(value=bool(getattr(self.cfg, key)))
            self.mv[key] = v
            m.add_checkbutton(label=label, variable=v, command=self._modes_changed)
        m.add_separator()
        self.baud_var = tk.StringVar(value=self.cfg.rtty_baud)
        for val, label in (("auto", "RTTY baud: automatico"), ("45.45", "RTTY baud: 45.45"),
                           ("50", "RTTY baud: 50"), ("75", "RTTY baud: 75"), ("100", "RTTY baud: 100")):
            m.add_radiobutton(label=label, variable=self.baud_var, value=val, command=self._modes_changed)
        m.add_separator()
        self.rev_var = tk.BooleanVar(value=self.cfg.rtty_reverse)
        m.add_checkbutton(label="RTTY inverti (mark/space)", variable=self.rev_var, command=self._modes_changed)
        self._modes_label()

    def _modes_label(self):
        self.modes_btn.configure(text="Auto" if self.cfg.mode_auto else "Modi")

    def _modes_changed(self):
        c = self.cfg
        c.mode_auto = bool(self.auto_var.get())
        for k, v in self.mv.items():
            setattr(c, k, bool(v.get()))
        if not (c.mode_cw or c.mode_rtty or c.mode_psk31 or c.mode_psk63 or c.mode_amtor or c.mode_pactor
                or c.mode_auto or c.mode_acars or c.mode_rds or c.mode_vdl2 or c.mode_packet or c.mode_wspr or c.mode_hfdl or c.mode_hfpacket or c.mode_dsc or c.mode_dcf77 or c.mode_msf):
            c.mode_cw = True
            self.mv["mode_cw"].set(True)
        c.rtty_baud, c.rtty_reverse = self.baud_var.get(), bool(self.rev_var.get())
        c.save()
        self._modes_label()
        if self.ctl.engine:
            with self.ctl.engine.lock:     # i canali digitali ripartono con le nuove impostazioni
                for cid in [i for i, ch in self.ctl.engine.channels.items() if ch.mode != "CW"]:
                    self.ctl.engine.channels.pop(cid)
        if self.ctl.connected:
            self.ctl.apply_config()
        self._update_band_buttons()

    def _mode_changed(self, _e=None):
        rev = {v: k for k, v in MODE_LABELS.items()}
        self.cfg.decode_mode = rev.get(self.mode_var.get(), "bandplan")
        self.cfg.save()
        if self.ctl.connected:
            self.ctl.apply_config()

    # ---- VFO modificabile
    @staticmethod
    def parse_freq_khz(text):
        """Testo digitato -> kHz. Interi = kHz; con decimali: < 1000 = MHz, altrimenti kHz; suffissi k/khz/m/mhz/hz."""
        t = (text or "").strip().lower().replace(",", ".").replace(" ", "")
        mult = None
        for suf, m in (("mhz", 1000.0), ("khz", 1.0), ("hz", 0.001), ("m", 1000.0), ("k", 1.0)):
            if t.endswith(suf):
                t, mult = t[:-len(suf)], m
                break
        v = float(t)
        if mult is not None:
            return v * mult
        if "." in t and v < 1000.0:
            return v * 1000.0
        return v

    def _vfo_show(self, force=False):
        """Aggiorna il campo con la frequenza dello slice (non mentre lo si sta modificando)."""
        try:
            if not force and self.focus_get() is self.vfo_e:
                return
            if not self.ctl.connected:
                txt = ""
                self.vfo_e.configure(state="disabled")
            else:
                self.vfo_e.configure(state="normal")
                v = self.ctl.slice_freqs_hz()
                txt = f"{v[0] / 1e6:.6f}" if v else ""
            if txt != self.vfo_var.get():
                self.vfo_var.set(txt)
        except Exception:
            pass

    def _vfo_apply(self, ev=None):
        if not self.ctl.connected:
            return "break"
        try:
            khz = self.parse_freq_khz(self.vfo_var.get())
            if not (1.0 <= khz <= 6_000_000.0):
                raise ValueError
        except ValueError:
            self._log("Frequenza non valida (es. 14.074 = MHz, oppure 7050k)")
            self._vfo_show(force=True)
            return "break"
        threading.Thread(target=lambda: self.ctl.tune(khz, force=True), daemon=True).start()
        self._log(f"VFO: sintonia su {khz / 1000:.6f} MHz")
        self.focus_set()
        return "break"

    # ---- riconoscimento del modo del segnale sotto il VFO (GEN HF e bande HF)
    def _sig_update(self, snap):
        now = time.time()
        if now - self._sig_t < 0.6:
            return
        self._sig_t = now
        try:
            from .modeid import classify
            vfo = self.view.vfo_hz
            st = ""
            try:
                st = self._eibi_text(vfo / 1000.0, 1.0) if vfo else ""
            except Exception:
                pass
            if not vfo or vfo >= 30e6 or not snap:
                self.sig_var.set(st)
                return
            lab, det = classify(snap["spec"], snap["df"], snap["center"], vfo, snap.get("channels"))
            txt = f"{tr('Segnale')}: {tr(lab)}" if lab else ""
            self.sig_var.set(f"{txt}   {st}".strip() if st else txt)
        except Exception:
            self.sig_var.set("")

    def _hfdl_bands_update(self):
        """HFDL a piu' canali: segna sul panadapter, con due barre rosse sottili, la banda di ogni canale pubblicato
        (dalla frequenza assegnata fino a circa 2,9 kHz sopra: il segnale USB sta a +1440 Hz con circa 3 kHz di larghezza)."""
        try:
            if self.cfg.mode_hfdl and self.cfg.hfdl_chans:
                from .hfdl import parse_chans
                self.view.hfdl_bands = [(k * 1000.0, k * 1000.0 + 2900.0) for k in parse_chans(self.cfg.hfdl_chans)]
            else:
                self.view.hfdl_bands = []
        except Exception:
            self.view.hfdl_bands = []

    # ---- palette
    def _palette_changed(self):
        self.cfg.wf_palette = self.wf_pal_v.get()
        self.cfg.pan_palette = self.pan_pal_v.get()
        self.cfg.save()
        self.view.set_palettes(self.cfg.wf_palette, self.cfg.pan_palette)

    # ---- Report bug
    def _report_bug(self):
        import platform
        import urllib.parse
        import webbrowser
        body = (f"Versione: {self.brand[1]}\nClient: {self.cfg.client}\nSistema: {platform.platform()}\n\n"
                "Descrizione del problema:\n\n\nPassi per riprodurlo:\n\n")
        q = urllib.parse.urlencode({"title": f"[{self.brand[1]}] ", "body": body})
        try:
            webbrowser.open("https://github.com/IU4JNR/SDR-MultiMode-decoder/issues/new?" + q)
        except Exception:
            pass

    # ---- Buy me a coffee al centro della barra
    def _place_coffee(self):
        try:
            top = self.btn_coffee.master
            W = top.winfo_width()
            w = self.btn_coffee.winfo_reqwidth()
            lo = self._topL.winfo_reqwidth() + 14
            hi = W - self._topR.winfo_reqwidth() - w - 14
            x = max(lo, min((W - w) // 2, hi))
            self.btn_coffee.place(x=x, y=max(0, (top.winfo_height() - self.btn_coffee.winfo_reqheight()) // 2))
        except Exception:
            pass

    def _toggle_lang(self):
        """Cambia la lingua di menu e guida (si applica al riavvio del programma)."""
        new = "it" if self.cfg.ui_lang == "en" else "en"
        self.cfg.ui_lang = self.cfg.help_lang = new
        self.cfg.save()
        messagebox.showinfo(APP_NAME, "Lingua impostata: italiano. Riavvia il programma per applicarla." if new == "it"
                            else "Language set to English. Restart the program to apply it.")

    def _band(self, name):
        """Lista a tendina delle bande radioamatoriali e pulsanti GEN HF / V/U/SHF."""
        from .bands import EXTRA_PLAN
        self._goto_tab({"MW": self._mw_tab, "V/U/SHF": self._vuhf_tab}.get(name, self.ch_tab))   # Output sulla scheda del preset
        if name in EXTRA_PLAN and self.cfg.wide_band == name and self._sel == name:    # secondo clic: deseleziona
            self.cfg.wide_band = ""
            self._sel = None
            if name in ("MW", "LF/NDB", "V/U/SHF"):             # questi preset avevano spento i modi HF: si ripristinano
                self._set_modes(self.HF_MODES, auto=True)
            self.cfg.save()
            if self.ctl.connected:
                getattr(self.ctl, "_sync_center", self.ctl.apply_config)()
            self._update_band_buttons()
            self._log(f"{name} disattivato: decodifica solo nel bandplan delle bande radioamatoriali")
            return
        self._sel = name if name in EXTRA_PLAN else None
        self._auto_modes(name)
        if name == "GEN HF" and self.ctl.connected:
            act = self._genhf_action()
            if act:
                self.dsc_var.set(tr("Scegli canale"))
                self.mar_var.set(tr("Scegli frequenza"))
                self.cfg.wide_band = "GEN HF"
                threading.Thread(target=getattr(self.ctl, act), daemon=True).start()
                self._update_band_buttons()
                return
        if self.ctl.connected:
            if name == "V/U/SHF":
                threading.Thread(target=self.ctl.preset_wide, args=("V/U/SHF",), daemon=True).start()
            else:
                threading.Thread(target=self.ctl.go_band, args=(name,), daemon=True).start()
        elif name in EXTRA_PLAN:
            self.cfg.wide_band = name
        self._update_band_buttons()

    def _genhf_action(self):
        """Comportamento di GEN HF in base a dove sta il ricevitore: sotto 30 MHz la frequenza resta e si abilitano tutti i modi HF
        (riconoscimento automatico); sopra 30 MHz solo con SDRconnect si va su 8200 kHz USB. Altrimenti None (preset classico)."""
        try:
            v = self.ctl.slice_freqs_hz()
        except Exception:
            v = []
        if not v:
            return None
        if 0.0 < v[0] < 30e6:
            return "genhf_keep"
        if v[0] >= 30e6 and self.cfg.client == "sdrconnect":
            return "genhf_8200"
        return None

    HF_MODES = ("mode_cw", "mode_rtty", "mode_pactor", "mode_amtor", "mode_psk31", "mode_psk63", "mode_hfpacket")
    ALL_MODES = HF_MODES + VHF_KEYS + ("mode_wspr", "mode_hfdl", "mode_dsc", "mode_dcf77", "mode_msf")

    def _set_modes(self, on_keys, auto=False):
        """Abilita esattamente i modi indicati (gli altri vengono disattivati) e aggiorna menu Modi e motore.
        auto=True mantiene attivo il riconoscimento automatico del modo (bande HF)."""
        on = set(on_keys)
        for k in self.ALL_MODES:
            if k in VHF_KEYS and self.cfg.client != "sdrconnect":
                continue                                  # ACARS, VDL2, RDS e Packet VHF esistono solo con SDRconnect
            setattr(self.cfg, k, k in on)
            if k in self.mv:
                self.mv[k].set(k in on)
        self.cfg.mode_auto = bool(auto)
        self.cfg.fixed_fsk = ""                          # un canale FSK fisso (NAVTEX/DSC) vale solo finche' si resta sul preset
        self.auto_var.set(bool(auto))
        self.cfg.save()
        self._modes_label()
        if self.ctl.engine:
            with self.ctl.engine.lock:
                for cid in [i for i, ch in self.ctl.engine.channels.items() if ch.mode != "CW"]:
                    self.ctl.engine.channels.pop(cid)

    def _auto_modes(self, name):
        """Bande HF (160-10 m) e GEN HF: solo CW, RTTY, PACTOR, AMTOR/SITOR, PSK31, PSK63.
        V/U/SHF: solo Packet."""
        if name == "LF/NDB":                                  # 10-500 kHz: solo CW (identificativi dei radiofari)
            self._set_modes(("mode_cw",), auto=False)
            return
        if name == "MW":                                      # onde medie: solo ascolto, nessun decoder
            self._modes_off_for_mw, self._mw_off_t = True, time.time()
            self._set_modes((), auto=False)
            return
        if name == "V/U/SHF":
            self._set_modes(("mode_packet",))
            return
        self._set_modes(self.HF_MODES, auto=True)           # bande HF: riconoscimento automatico del modo attivo

    def _wide_mode(self, name, key):
        """Pulsanti ACARS / VDL2 / RDS (solo SDRconnect): attivano il decoder e portano SDRconnect sul preset (AM / AM / WFM).
        I decoder si disattivano dal menu Modi."""
        c = self.cfg
        self._sel = name
        self._goto_tab(self._fm_tab if name == "RDS" else self._wide_tab)     # FM -> scheda FM; ACARS/VDL2 -> Aeronautical
        self._set_modes((key,))                     # ACARS / VDL2 / RDS: solo il decoder scelto
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_wide, args=(name,), daemon=True).start()
        else:
            c.wide_band = "V/U/SHF"
        self._update_band_buttons()

    def _update_band_buttons(self):
        from .bands import EXTRA_PLAN, band_of
        wb = self.cfg.wide_band
        from .bands import wide_stale
        eng = self.ctl.engine
        if wb and eng is not None and wide_stale(wb, getattr(eng, "center", 0.0)) and time.time() - getattr(self, "_mw_off_t", 0.0) > 8.0 \
                and time.time() - getattr(self, "_wb_set_t", 0.0) > 8.0:
            self._log(f"Il ricevitore ha lasciato «{wb}»: preset deselezionato, decodifica di nuovo attiva")
            self.cfg.wide_band = wb = ""
            self.cfg.save()
        if getattr(self, "_modes_off_for_mw", False) and wb != "MW" and time.time() - self._mw_off_t > 8.0:      # si e' lasciata la MW (anche dalla radio): modi HF di nuovo attivi
            self._modes_off_for_mw = False
            if not any(getattr(self.cfg, k) for k in self.ALL_MODES):
                self._set_modes(self.HF_MODES, auto=True)
        sel = self._sel
        if not wb or (sel in ("ACARS", "VDL2", "RDS") and wb != "V/U/SHF") or (sel in EXTRA_PLAN and sel != wb):
            sel = None
        if wb and sel is None:
            sel = wb
        self._sel = sel
        cur = None
        if not wb and self.ctl.engine:
            plan = {k: v for k, v in active_plan(self.cfg).items() if k not in EXTRA_PLAN}
            cur = band_of(self.ctl.engine.center / 1000.0, plan)
        if cur != self.band_var.get() and not (cur is None and self.band_var.get() == ""):
            self.band_var.set(cur or "")
        if sel in ("DCF77", "MSF") and not getattr(self.cfg, "mode_dcf77" if sel == "DCF77" else "mode_msf", False):
            sel = self._sel = None
        for n, b in self.band_btns.items():
            b.configure(style="BandGreen.TButton" if n == sel else "Band.TButton")
        for n, b in getattr(self, "time_btns", {}).items():
            b.configure(style="BandGreen.TButton" if n == sel else "Band.TButton")
        names = {"mode_acars": "ACARS", "mode_vdl2": "VDL2", "mode_rds": "RDS"}
        for k, b in getattr(self, "wide_btns", {}).items():
            b.configure(style="BandGreen.TButton" if names[k] == sel else "Band.TButton")
        self._cur_band = cur
        if not self.cfg.mode_wspr and self.wspr_var.get() != tr("Scegli banda"):
            self.wspr_var.set(tr("Scegli banda"))
        if not self.cfg.mode_hfdl and self.hfdl_btn.cget("text") != tr("Scegli banda"):
            self.hfdl_btn.configure(text=tr("Scegli banda"))
        if self.dsc_var.get() != tr("Scegli canale") and not self.cfg.mode_dsc:
            self.dsc_var.set(tr("Scegli canale"))
        if self.mar_var.get() != tr("Scegli frequenza") and not (self.cfg.wide_band == "GEN HF" and self.cfg.mode_amtor
                                                      and not self.cfg.mode_cw):
            self.mar_var.set(tr("Scegli frequenza"))

    def _dsc_pick(self, label):
        """Menu DSC (GMDSS): frequenza assegnata MF/HF; solo il decoder DSC, GEN HF, USB sul dial (frequenza - 1,7 kHz)."""
        try:
            khz = float(label.split()[1])
        except (IndexError, ValueError):
            return
        self._sel = None
        self._goto_tab(self._hf_tab)                          # DSC -> scheda Maritime decoder
        self.mar_var.set(tr("Scegli frequenza"))
        self.dsc_var.set(label)
        self._set_modes(("mode_dsc",), auto=False)
        self.cfg.fixed_fsk = f"DSC:{khz:g}"
        self.cfg.wide_band = "GEN HF"
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_dsc, args=(khz,), daemon=True).start()
        else:
            self._log(f"DSC {khz:g} kHz selezionato; la sintonia avviene alla connessione")
        self._update_band_buttons()

    def _navtex_pick(self, label):
        """Menu Marittimo: NAVTEX (SITOR-B) sulla frequenza scelta; solo il decoder AMTOR/SITOR, GEN HF, USB."""
        try:
            khz = float(label.split()[1])
        except (IndexError, ValueError):
            return
        self._sel = None
        self._goto_tab(self._hf_tab)                          # Marittimo (NAVTEX) -> scheda Maritime decoder
        self.mar_var.set(label)
        self._set_modes(("mode_rtty", "mode_amtor"), auto=False)  # RTTY (baud automatico) + AMTOR/NAVTEX, senza PSK
        self.cfg.fixed_fsk = f"NAVTEX:{khz:g}"
        self.cfg.wide_band = "GEN HF"
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_navtex, args=(khz,), daemon=True).start()
        else:
            self._log(f"NAVTEX {khz:g} kHz selezionato; la sintonia avviene alla connessione")
        self._update_band_buttons()

    def _hfdl_menu_fill(self):
        """Menu HFDL: per banda le finestre 'tutti i canali insieme' (secondo la banda IQ del ricevitore) e i singoli canali."""
        from .hfdl import HFDL_FREQS, hfdl_windows
        m = self.hfdl_menu
        m.delete(0, "end")
        rate = 250000.0 if self.cfg.client == "sdrconnect" else float(self.cfg.rate or 192000.0)
        for band, freqs in HFDL_FREQS.items():
            sub = tk.Menu(m, tearoff=0, bg=PANEL2, fg=FG, activebackground="#1f4a7a", activeforeground="#ffffff", disabledforeground=MUTED)
            wins = hfdl_windows(band, rate)
            for c, ch in wins:
                if len(ch) > 1:
                    sub.add_command(label=f"{tr('Tutti insieme')}: {len(ch)} {tr('canali')} ({ch[0]}-{ch[-1]} kHz)",
                                    command=lambda c=c, ch=list(ch): self._hfdl_pick_multi(c, ch))
            sub.add_separator()
            for f in freqs:
                sub.add_command(label=f"{tr('Solo')} {f / 1000:.3f} MHz", command=lambda k=f: self._hfdl_pick(float(k)))
            m.add_cascade(label=f"{band} ({len(freqs)})", menu=sub)
        m.add_separator()
        m.add_command(label=tr("Registra 60 s del segnale HFDL (diagnosi)…"), command=self._hfdl_record)

    def _hfdl_record(self):
        """Registra 60 s di I/Q del canale HFDL (WAV stereo I/Q) in %APPDATA%: serve per analizzare un segnale reale."""
        w = getattr(self.ctl, "wide", None)               # il motore HFDL e' quello "wide" (non lo skimmer CW)
        if not self.ctl.connected or w is None or not hasattr(w, "request_hfdl_rec") or not self.cfg.mode_hfdl:
            messagebox.showinfo(APP_NAME, tr("Collegati alla radio e scegli un canale HFDL prima di registrare."))
            return
        w.request_hfdl_rec(60)
        self._log("HFDL: registrazione di 60 s richiesta; il file WAV verra' salvato nella cartella di configurazione")

    def _hfdl_pick_multi(self, center_hz, chans):
        """HFDL a piu' canali insieme: centro IQ nella finestra, USB, solo il decoder HFDL."""
        self._goto_tab(self._wide_tab)                      # HFDL -> scheda Aeronautical
        self._sel = None
        self.hfdl_btn.configure(text=f"{len(chans)} {tr('canali')}")
        self._set_modes(("mode_hfdl",))
        self.cfg.hfdl_chans = ",".join(f"{k:g}" for k in chans)
        self.cfg.wide_band = "GEN HF"
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_hfdl_multi, args=(center_hz, chans), daemon=True).start()
        else:
            self._log(f"HFDL {len(chans)} canali selezionati; la sintonia avviene alla connessione")
        self._update_band_buttons()
        try:
            self.nb.select(self._wide_tab)
        except Exception:
            pass

    def _hfdl_pick(self, khz):
        """Menu HFDL: un canale alla volta, sulla frequenza assegnata (USB); attiva solo il decoder HFDL."""
        self._goto_tab(self._wide_tab)
        self._sel = None
        self.hfdl_btn.configure(text=f"{khz:g} kHz")
        self._set_modes(("mode_hfdl",))
        self.cfg.hfdl_chans = ""
        self.cfg.wide_band = "GEN HF"
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_hfdl, args=(khz,), daemon=True).start()
        else:
            self._log(f"HFDL {khz:g} kHz selezionato; la sintonia avviene alla connessione")
        self._update_band_buttons()
        try:
            self.nb.select(self._wide_tab)
        except Exception:
            pass

    def _timesig_pick(self, name):
        """Pulsanti DCF77 / MSF: ricevitore sulla portante (AM) e solo il decoder del segnale orario; la scheda Time Signals si apre.
        Un secondo clic deseleziona e riporta i modi HF."""
        key = "mode_dcf77" if name == "DCF77" else "mode_msf"
        if self._sel == name and getattr(self.cfg, key, False):
            self._sel = None
            self.cfg.wide_band = ""
            self._set_modes(self.HF_MODES, auto=True)
            self.cfg.save()
            if self.ctl.connected:
                getattr(self.ctl, "_sync_center", self.ctl.apply_config)()
            self._update_band_buttons()
            self._log(self._L(f"{name} disattivato: decodifica di nuovo nelle bande radioamatoriali",
                              f"{name} off: decoding the amateur bands again"))
            return
        self._sel = name
        self._wb_set_t = time.time()
        self._goto_tab(self.time_tab)
        self._set_modes((key,))
        self.cfg.wide_band = "LF/NDB"
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_timesig, args=(name,), daemon=True).start()
        else:
            self._log(self._L(f"{name} selezionato; la sintonia avviene alla connessione", f"{name} selected; tuning happens when connected"))
        self._update_band_buttons()

    def _wspr_pick(self, label):
        """Menu WSPR: porta lo slice sul dial della banda scelta (USB) e attiva solo la decodifica WSPR."""
        from .wspr import dial_of
        hz = dial_of(label)
        if hz is None:
            return
        self._sel = None
        self.wspr_var.set(label)
        self._set_modes(("mode_wspr",))
        self.cfg.wspr_dial = float(hz)
        self.cfg.save()
        if self.ctl.connected:
            threading.Thread(target=self.ctl.preset_wspr, args=(hz,), daemon=True).start()
        else:
            self._log(f"WSPR: dial {hz / 1e6:.4f} MHz selezionato; la sintonia avviene alla connessione")
        self._update_band_buttons()
        try:
            self._goto_tab(self.wspr_tab)
        except Exception:
            pass

    def _tune(self, khz, mode=None):
        """mode: modo dello spot (CW, RTTY 45.45, PSK31...): se dato, anche lo slice passa al modo corrispondente."""
        if not self.ctl.connected:
            return
        threading.Thread(target=self.ctl.tune, args=(khz, mode), daemon=True).start()

    # ---- EiBi: emittenti broadcast
    def _eibi_start(self, force=False):
        """Carica il calendario EiBi conservato e, se serve, lo scarica in background (e lo conserva)."""
        from . import eibi

        def work():
            try:
                from . import mwlist
                nm = mwlist.load_saved()
                if nm:
                    self.q.put(("eibi", f"MWLIST: {nm} stazioni LW/MW dal file conservato"))
                self._mwlist_start()
            except Exception:
                pass
            try:
                got = eibi.load_best(eibi.DB)
                if got:
                    self.q.put(("eibi", f"EiBi: {len(eibi.DB)} emissioni da {os.path.basename(got[1])}"))
                nodl = os.environ.get("FMD_NO_UPDATE_CHECK") or not self.cfg.eibi_enabled
                if force or (not nodl and eibi.needs_download()):
                    r = eibi.download()
                    if r and eibi.load_best(eibi.DB):
                        self.q.put(("eibi", f"EiBi: scaricato {os.path.basename(r[1])}, {len(eibi.DB)} emissioni (conservato)"))
                    elif not r:
                        self.q.put(("eibi", "EiBi: download non riuscito" + ("; uso il file conservato" if got else "")
                                    + "; riprovo piu' tardi"))
            except Exception as e:
                self.q.put(("eibi", f"EiBi: errore {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _mwlist_start(self, force=False):
        """Scarica MWLIST con le credenziali (se impostate e se serve) in un thread; l'esito va nel Log."""
        from . import mwlist
        if not force and (not self.cfg.mwlist_auto or os.environ.get("FMD_NO_UPDATE_CHECK") or not mwlist.needs_refresh()):
            return
        if not (self.cfg.mwlist_user and self.cfg.mwlist_pass):
            if force:
                self.q.put(("log", "MWLIST: inserisci utente e password nelle Impostazioni"))
            return

        if getattr(self, "mwl_busy", False):
            return

        def prog(f, t):
            self.mwl_progress = (f, t)

        def work():
            self.mwl_busy = True
            self.mwl_progress = (0.0, "Avvio…")
            try:
                n = mwlist.download(self.cfg.mwlist_user, self.cfg.mwlist_pass, regions=mwlist.parse_regions(self.cfg.mwlist_region),
                                    progress=prog)
                self.q.put(("log", f"MWLIST: scaricate {n} stazioni LW/MW, file {mwlist.saved_path()}"))
                self.q.put(("mwlist_reload", n))
            except Exception as e:
                self.mwl_progress = (0.0, f"Non riuscito: {e}")
                self.q.put(("log", f"MWLIST: download non riuscito: {e}"))
            finally:
                self.mwl_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _eibi_hits(self, khz, tol=1.0):
        from . import eibi
        if not self.cfg.eibi_enabled or not len(eibi.DB):
            return []
        return eibi.DB.lookup(khz, tol=tol, active_only=(self.cfg.eibi_mode != "tutte"))

    def _eibi_text(self, khz, tol=1.0):
        from . import eibi
        h = self._eibi_hits(khz, tol)
        return eibi.describe_hits(h) if h else ""

    def _eibi_marks(self, lo_khz, hi_khz):
        """Marcatori sul panadapter: [(kHz, testo)] delle emissioni nell'intervallo visibile."""
        from . import eibi
        if not self.cfg.eibi_enabled or not len(eibi.DB) or hi_khz - lo_khz > 600.0:
            return []
        return [(k, eibi.DB.describe(e, act), act)
                for k, e, act in eibi.DB.in_range(lo_khz, hi_khz, active_only=(self.cfg.eibi_mode != "tutte"))]

    def _motion(self, khz):
        txt = f"{khz:,.2f} kHz".replace(",", " ")
        try:
            st = self._eibi_text(khz, 1.5)
        except Exception:
            st = ""
        self.cursor_lbl.configure(text=txt + (f"   {st}" if st else ""))

    def _set_status(self):
        if self.ctl.connected:
            s = self.ctl.stats()
            self.led.configure(fg=GOOD)
            self.status.configure(text=f"Connesso · pacchetti {s['pkts']} (persi {s['lost']}) · spot {s['spots']}")
            self.btn.configure(text="Disconnetti", state="normal")
        else:
            self.led.configure(fg=MUTED if not self._busy else WARN)
            self.status.configure(text="Non connesso" if not self._busy else "Connessione…")
            self.btn.configure(text="Connetti" if not self._busy else "Connessione…",
                               state="normal" if not self._busy else "disabled")
        w = self.worked
        self.footer.configure(
            text=f"Paesi: {self.dxcc.source} · Log: {w.qsos} QSO, {len(w.entities)} Paesi"
                 if not w.empty else f"Paesi: {self.dxcc.source} · Nessun log importato (stato nuovo/lavorato non disponibile)")

    # ------------------------------------------------------------- radio
    def _host_of(self, client):
        """Indirizzo memorizzato per il ricevitore: IP della radio (SmartSDR/AetherSDR), computer del server TCI, host:porta di SDRconnect."""
        c = self.cfg
        return {"sdrconnect": c.sdrc_host, "tci": c.tci_host}.get(client, c.radio_ip)

    def _store_host(self, client):
        v = self.ip.get().strip().split(" ")[0] if client != "sdrconnect" else self.ip.get().strip()
        if client == "sdrconnect":
            self.cfg.sdrc_host = v or "127.0.0.1:5454"
        elif client == "tci":
            self.cfg.tci_host = v or "127.0.0.1"
        else:
            self.cfg.radio_ip = v

    def _proto_changed(self):
        """Cambio di ricevitore: ogni tipo ha il suo indirizzo; con SDRconnect compaiono ACARS, VDL2, RDS, V/U/SHF e Packet VHF."""
        new = {v: k for k, v in CLIENTS.items()}.get(self.proto_v.get(), "smartsdr")
        old = self._shown_client
        if new == old:
            self._apply_client_ui()
            return
        if self.ctl.connected:
            self.ctl.disconnect()
            self._log("Disconnesso: cambiato il ricevitore")
            self.view.show_message("Non connesso: premi Connetti")
        self._store_host(old)
        self._shown_client = new
        self.cfg.client = new
        self.cfg.sanitize()
        self.cfg.save()
        if new == "tci":
            self.cfg.tci_host = "127.0.0.1"                  # il server TCI e' sul PC: indirizzo automatico, modificabile
            self._log(self._L("DISCLAIMER TCI: il server TCI e' sempre 127.0.0.1 (il PC su cui gira AetherSDR/ExpertSDR), "
                              "mai l'IP della radio. L'indirizzo resta modificabile.",
                              "TCI DISCLAIMER: the TCI server is always 127.0.0.1 (the PC running AetherSDR/ExpertSDR), "
                              "never the radio's IP. The address stays editable."))
        self.ip.set(self._host_of(new))
        self._busy = False
        self._ensure_ctl()
        self._apply_client_ui()

    def _goto_tab(self, tab):
        """Porta in primo piano la scheda dell'Output (se e' staccata si porta in primo piano la sua finestra)."""
        self._wb_set_t = time.time()                          # un preset e' appena stato scelto: il centro puo' non essere ancora aggiornato
        try:
            if tab in self._detached:
                self.tk.call("raise", str(tab))
            elif self.nb.tab(tab, "state") == "normal":
                self.nb.select(tab)
        except (tk.TclError, AttributeError):
            pass

    def _apply_client_ui(self):
        c = self.cfg.client
        sdrc = c == "sdrconnect"
        self.lbl_radio.configure(text={"sdrconnect": "SDRconnect", "tci": self._L("TCI: PC", "TCI: PC")}.get(c, "Radio"))
        if c == "tci":
            self.tci_port_e.pack(side="left", padx=(0, 4), after=self.ip_cb)
            if not self.ip.get().strip():
                self.ip.set("127.0.0.1")
        else:
            self.tci_port_e.pack_forget()
        if c in ("tci", "sdrconnect"):
            self.btn_search.pack_forget()
        elif not self.btn_search.winfo_manager():
            self.btn_search.pack(side="left", after=self.ip_cb)
        prev = self.band_btns["GEN HF"]                        # dopo GEN HF: FM, V/U/SHF, ACARS, VDL2 (solo SDRconnect)
        order = [self.fm_btn] + [w for w in self.vhf_widgets if w is not self.fm_btn]
        for i, w in enumerate(order):
            if not sdrc:
                w.pack_forget()
                continue
            if not w.winfo_manager():
                w.pack(side="left", padx=(8 if i in (1, 2) else 1, 1), after=prev)
            prev = w
        try:
            if not sdrc:
                self._attach_tab(self._fm_tab)
                self._attach_tab(self._vuhf_tab)
            self.nb.tab(self._fm_tab, state="normal" if sdrc else "hidden")          # scheda FM solo con SDRconnect
            self.nb.tab(self._vuhf_tab, state="normal" if sdrc else "hidden")        # V/UHF decoder: solo con SDRconnect
        except tk.TclError:
            pass
        try:
            self.nb.tab(self._wide_tab, text="Aeronautical")
        except tk.TclError:
            pass
        self._wide_hint.configure(text=self.WIDE_HINT_SDRC if sdrc else self.WIDE_HINT_HF)
        self._fill_modes_menu()
        self._update_band_buttons()

    def _discover(self):
        if self.cfg.client == "sdrconnect":
            self._log("SDRconnect: inserisci host:porta (di solito 127.0.0.1:5454); in SDRconnect avvia il dispositivo e abilita "
                      "la WebSocket API con il FULL IQ.")
            return
        if self.proto_v.get() == CLIENTS["tci"]:
            self._log("TCI: inserisci l'indirizzo del computer con AetherSDR/ExpertSDR (127.0.0.1 se e' questo) e la porta "
                      "del server TCI (50001 per AetherSDR e ExpertSDR3, 40001 per ExpertSDR2); nel programma del server il TCI va attivato.")
            self.ip_cb.configure(values=["127.0.0.1"])
            return
        self._log("Ricerca radio in rete (3 s)…")
        threading.Thread(target=lambda: self.q.put(("radios", discover(3.0))), daemon=True).start()

    def _toggle(self):
        if self._busy:
            return
        if self.ctl.connected:
            self.ctl.disconnect()
            self._log("Disconnesso")
            self.view.show_message("Non connesso: premi Connetti")
            self._set_status()
            return
        client = {v: k for k, v in CLIENTS.items()}.get(self.proto_v.get(), "smartsdr")
        ip = self.ip.get().strip() if client == "sdrconnect" else self.ip.get().strip().split(" ")[0]
        if not ip and client != "sdrconnect":
            messagebox.showinfo(APP_NAME, "Inserisci l'IP della radio o premi Cerca." if client != "tci"
                                else "Inserisci l'indirizzo del computer con il server TCI (127.0.0.1 se e' questo).")
            return
        if client == "sdrconnect":
            ip = ip or "127.0.0.1:5454"
        self.cfg.client = client
        self._shown_client = client
        self._store_host(client)
        try:
            self.cfg.tci_port = int(self.tci_port_v.get())
        except ValueError:
            self.cfg.tci_port = 50001
        self.cfg.sanitize()
        self.cfg.save()
        self._ensure_ctl()
        if client == "sdrconnect":
            self._sdrc_notice()
        self._busy = True
        self._set_status()

        def work():
            try:
                self.ctl.connect(ip)
                self.q.put(("connected", None))
            except Exception as e:
                self.ctl.disconnect()
                self.q.put(("error", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _sdrc_notice(self):
        """Primo collegamento a SDRconnect: ricorda che serve il FULL IQ."""
        if not self.cfg.sdrc_notice or os.environ.get("FLEXCW_NO_DISCLAIMER") or os.environ.get("FMD_NO_STARTUP_DIALOG"):
            return
        self.cfg.sdrc_notice = False
        self.cfg.save()
        messagebox.showinfo("SDRconnect", self._L(
            "Per funzionare con SDRconnect serve il FULL IQ (flusso IQ completo sulla WebSocket API, porta 5454).\n\n"
            "Prima di collegarti:\n  1. avvia il dispositivo in SDRconnect (Start);\n"
            "  2. abilita la WebSocket API e il Full IQ nelle impostazioni;\n  3. poi premi Connetti.\n\n"
            "Senza Full IQ non arrivano campioni IQ e non viene decodificato nulla.",
            "SDRconnect requires FULL IQ (complete IQ stream on the WebSocket API, port 5454).\n\n"
            "Before connecting:\n  1. start the device in SDRconnect (Start);\n"
            "  2. enable the WebSocket API and Full IQ in its settings;\n  3. then press Connect.\n\n"
            "Without Full IQ no IQ samples arrive and nothing is decoded."), parent=self)

    def _close(self):
        try:
            self.ctl.disconnect()
        finally:
            self.cfg.view_min_snr = self._snr_filter()
            self._save_layout()
            for w in list(self.decoders):
                w.close()
            self.cfg.view_min_quality = self._q_filter()
            self.cfg.view_band = self.f_band.get()
            self.cfg.view_only_new = self.f_new.get()
            self.cfg.view_only_cq = self.f_cq.get()
            self._rbn_sync_cfg()
            if self.rbn_client:
                self.rbn_client.stop()
            self.cfg.save()
            self.destroy()

    # --------------------------------------------------------------- spot
    def _snr_filter(self):
        try:
            return float(self.f_snr.get().replace(",", "."))
        except ValueError:
            return 0.0

    def _q_filter(self):
        try:
            return float(self.f_q.get().replace(",", "."))
        except ValueError:
            return 0.0

    def _passes(self, s):
        if s["snr"] < self._snr_filter():
            return False
        if s.get("quality", 100) < self._q_filter():
            return False
        if self.f_band.get() not in ("Tutte", "") and s.get("band") != self.f_band.get():
            return False
        if self.f_new.get() and s.get("status") not in (NEW_DXCC, NEW_BAND):
            return False
        if self.f_cq.get() and not s.get("cq"):
            return False
        t = self.f_text.get().strip().upper()
        if t and t not in s["call"] and t not in (s.get("entity") or "").upper():
            return False
        return True

    def _filters_changed(self):
        self._refresh_spots()

    def _sort_by(self, col):
        key, rev = self.sort
        self.sort = (col, not rev if key == col else (col in ("utc", "age", "snr", "qual", "wpm")))
        self._refresh_spots()

    def _call_label(self, c):
        """Nominativo da mostrare sul panadapter e colore, in base a quante volte e' stato decodificato:
        in banda radioamatoriale: verde se >=2 volte e nel master, oppure >=3 volte non nel master;
        bianco se >=2 volte non nel master. Fuori dalle bande radioamatoriali: verde se >=3 volte."""
        calls = c.get("calls") or {}
        if not calls:
            return None
        call, n = max(calls.items(), key=lambda kv: kv[1])
        cfg, m = self.cfg, self.master_db
        fk = c["freq"] / 1000.0
        ham = any(lo <= fk <= hi for lo, hi in HAM_BANDS_KHZ)      # bande radioamatoriali (IARU), non solo CW/digitale
        known = bool(m is not None and m.count and call in m)
        if 10.0 <= fk <= 500.0:                                     # radiofari / LF: identificativo ripetuto almeno 2 volte
            return (call, True) if n >= 2 else None
        if ham:
            if known:
                return (call, True) if n >= 2 else None
            if n >= 3:
                return (call, True)
            return (call, False) if n >= 2 else None
        return (call, True) if n >= 3 else None

    def _entity_cell(self, s):
        e = s.get("entity") or ""
        f = flag_of(e)
        return f"{f} {e}" if f and e else e

    def _bearing_of(self, s):
        """Azimut (gradi) dal tuo locatore verso il paese del nominativo; None se non calcolabile."""
        from .geo import grid_to_latlon, bearing
        ent = s.get("entity") or ""
        home = grid_to_latlon(getattr(self.cfg, "my_grid", ""))
        if not ent or home is None:
            return None
        pos = self.dxcc.latlon(ent)
        if pos is None or (abs(pos[0] - home[0]) < 0.05 and abs(pos[1] - home[1]) < 0.05):
            return None
        return bearing(home, pos)

    def _distance_of(self, s):
        """Distanza (km) dal tuo locatore al centro del paese del nominativo; None se non calcolabile."""
        from .geo import grid_to_latlon, distance_km
        ent = s.get("entity") or ""
        home = grid_to_latlon(getattr(self.cfg, "my_grid", ""))
        if not ent or home is None:
            return None
        pos = self.dxcc.latlon(ent)
        if pos is None:
            return None
        return distance_km(home, pos)

    def _spot_values(self, s, now):
        b = self._bearing_of(s)
        d = self._distance_of(s)
        return (time.strftime("%H:%M", time.gmtime(s["time"])), fmt_age(now - s.get("heard", s["time"])), s["call"],
                f"{s['freq_khz']:.1f}", s.get("mode", "CW"), s.get("band") or "", self._entity_cell(s),
                "" if b is None else f"{b}°", "" if d is None else f"{d:,}".replace(",", "."), STATUS_LABEL.get(s.get("status", ""), ""), s["snr"],
                s.get("quality", ""), s["wpm"])

    def _refresh_spots(self):
        tv, now = self.spot_tv, time.time()
        key, rev = self.sort
        rows = [s for s in self.spots_all if self._passes(s)]
        if key == "dir":
            for s in rows:
                b = self._bearing_of(s)
                s["_dir"] = 999 if b is None else b
        elif key == "dist":
            for s in rows:
                d = self._distance_of(s)
                s["_dist"] = 10 ** 6 if d is None else d
        rows.sort(key=SORT_KEYS[key], reverse=rev)
        tv.delete(*tv.get_children())
        self.iid_spot = {}
        pick = getattr(self, "_pick_call", None)
        if pick and time.time() > getattr(self, "_pick_until", 0):
            pick = self._pick_call = None
        first = None
        for s in rows[:600]:
            tag = s.get("status") or ""
            tags = ((tag,) if tag else ()) + (("pick",) if pick and s["call"] == pick else ())
            iid = tv.insert("", "end", values=self._spot_values(s, now), tags=tags)
            self.iid_spot[iid] = s
            if pick and s["call"] == pick and first is None:
                first = iid
        for c, t, *_ in SPOT_COLS:
            arrow = (" ▼" if rev else " ▲") if c == key else ""
            tv.heading(c, text=t + arrow)
        if first is not None and getattr(self, "_pick_scroll", False):
            self._pick_scroll = False
            tv.see(first)

    def _add_spot(self, sp):
        self.spots_all.insert(0, sp)
        del self.spots_all[3000:]
        self._refresh_spots()
        self._log(f"SPOT {sp['call']} {sp['freq_khz']:.1f} kHz {sp['entity'] or '?'} {sp['snr']} dB {sp.get('mode', 'CW')} {sp['wpm']}"
                  + (f" [{STATUS_LABEL[sp['status']]}]" if sp.get("status") else ""))
        if sp.get("status") == NEW_DXCC and self.cfg.beep_new and self._passes(sp):
            self.bell()

    def _clear_spots(self):
        self.spots_all.clear()
        self.ctl.clear_spots()
        self._refresh_spots()
        self._log("Spot cancellati, timer azzerati")

    def _selected_spot(self):
        sel = self.spot_tv.selection()
        return self.iid_spot.get(sel[0]) if sel else None

    def _pick_call_on_spots(self, call):
        """Clic su un nominativo del panadapter: la riga del suo spot in Spot DX viene evidenziata e portata in vista."""
        self._pick_call, self._pick_until, self._pick_scroll = call, time.time() + 60.0, True
        try:
            self.nb.select(self.spot_tab)
        except Exception:
            pass
        self._refresh_spots()
        if not any(s["call"] == call for s in self.spots_all if self._passes(s)):
            self._log(f"{call}: nessuno spot in elenco (filtri attivi?)")

    def _spot_dbl(self, _e):
        s = self._selected_spot()
        if s:
            self._tune(s["freq_khz"], s.get("mode"))

    def _spot_menu(self, ev):
        iid = self.spot_tv.identify_row(ev.y)
        if iid:
            self.spot_tv.selection_set(iid)
            self._menu_spot = self.iid_spot.get(iid)
            self.menu.tk_popup(ev.x_root, ev.y_root)

    def _menu_decoder(self):
        if self._menu_spot:
            self.open_decoder_at(self._menu_spot["freq_khz"] * 1000.0)

    def _ch_ctx(self, ev):
        """Tasto destro su un canale attivo: menu con la finestra di decodifica e, per i segnali HF (< 30 MHz),
        l'invio a uno dei 4 riquadri della scheda Maritime decoder."""
        iid = self.ch_tv.identify_row(ev.y)
        if not iid:
            return
        self.ch_tv.selection_set(iid)
        try:
            khz = float(self.ch_tv.set(iid, "freq"))
        except ValueError:
            return
        m = tk.Menu(self, tearoff=0, bg=PANEL, fg=FG, activebackground=ACCENT, activeforeground="#ffffff")
        m.add_command(label=tr("Apri finestra di decodifica"), command=lambda: self.open_decoder_at(khz * 1000.0))
        cid = self._ch_ids.get(iid)
        if khz < 30000.0 and cid is not None:
            sub = tk.Menu(m, tearoff=0, bg=PANEL, fg=FG, activebackground=ACCENT, activeforeground="#ffffff")
            sel = self.hf_streams.select(time.time())
            for i in range(4):
                st = sel[i][1]
                what = f"{st['label']} {st['freq']:.2f} kHz" if st else tr("libero")
                sub.add_command(label=f"{tr('Riquadro')} {i + 1}  ({what})", command=lambda i=i: self._hf_send(i, cid))
            m.add_cascade(label=tr("Invia a Maritime decoder"), menu=sub)
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    def _hf_send(self, slot, cid):
        ch = next((c for c in self._last_chans if c.get("id") == cid), None)
        if ch is None:
            self._log("Maritime decoder: il canale non e' piu' attivo")
            return
        self.hf_streams.send(slot, ch, time.time())
        self._hf_render(force=True)
        self._log(f"Maritime decoder: {ch.get('mode', '')} {ch['freq'] / 1000:.2f} kHz inviato al riquadro {slot + 1}")
        try:
            self.nb.select(self._hf_tab)
        except tk.TclError:
            pass

    def dec_style_dialog(self, win=None):
        """Aspetto delle finestre di decodifica: carattere, dimensione, colore del testo e dello sfondo."""
        old = getattr(self, "_dec_dlg", None)
        if old is not None and old.winfo_exists():
            old.lift()
            return
        d = tk.Toplevel(self)
        self._dec_dlg = d
        d.title("Aspetto finestre di decodifica")
        d.resizable(False, False)
        d.transient(self)
        c = self.cfg
        fr = ttk.Frame(d, padding=12)
        fr.pack(fill="both", expand=True)
        fams = sorted({f for f in tkfont.families() if not f.startswith("@")})
        mono = [f for f in ("Consolas", "Courier New", "Lucida Console", "DejaVu Sans Mono", "Menlo", "Monaco")
                if f in fams]
        v_font, v_size = tk.StringVar(value=c.dec_font), tk.IntVar(value=int(c.dec_size))
        ttk.Label(fr, text="Carattere").grid(row=0, column=0, sticky="w", pady=4)
        cb = ttk.Combobox(fr, textvariable=v_font, values=mono + [f for f in fams if f not in mono], width=26)
        cb.grid(row=0, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(fr, text="Dimensione").grid(row=1, column=0, sticky="w", pady=4)
        sp = ttk.Spinbox(fr, from_=7, to=48, textvariable=v_size, width=6)
        sp.grid(row=1, column=1, sticky="w", padx=6)
        sw = {}

        def pick(key, title):
            r = colorchooser.askcolor(color=getattr(c, key), title=title, parent=d)
            if r and r[1]:
                setattr(c, key, r[1])
                sw[key].configure(bg=r[1])
                apply()

        for i, (key, lbl) in enumerate((("dec_fg", "Colore del testo"), ("dec_bg", "Colore dello sfondo"))):
            ttk.Label(fr, text=lbl).grid(row=2 + i, column=0, sticky="w", pady=4)
            b = tk.Button(fr, text="      ", bg=getattr(c, key), relief="solid", bd=1,
                          command=lambda k=key, t=lbl: pick(k, t))
            b.grid(row=2 + i, column=1, sticky="w", padx=6)
            sw[key] = b

        def apply(*_):
            try:
                c.dec_font = v_font.get() or "Consolas"
                c.dec_size = max(7, min(48, int(v_size.get())))
            except (tk.TclError, ValueError):
                return
            for w in self.decoders:
                if w.alive:
                    w.apply_style()
            c.save()

        def reset():
            c.dec_font, c.dec_size, c.dec_fg, c.dec_bg = "Consolas", 13, "#ffffff", "#000000"
            v_font.set(c.dec_font)
            v_size.set(c.dec_size)
            for k in sw:
                sw[k].configure(bg=getattr(c, k))
            apply()

        cb.bind("<<ComboboxSelected>>", apply)
        cb.bind("<Return>", apply)
        sp.bind("<Return>", apply)
        sp.configure(command=apply)
        v_size.trace_add("write", lambda *a: apply())
        ttk.Button(fr, text="Predefiniti", command=reset).grid(row=4, column=0, pady=(10, 0), sticky="w")
        ttk.Button(fr, text="Chiudi", command=d.destroy).grid(row=4, column=2, pady=(10, 0), sticky="e")

    # ------------------------------------------- finestre di decodifica flottanti
    def open_decoder_at(self, freq_hz):
        snap = self._snap
        ch = None
        if snap and snap["channels"]:
            ch = min(snap["channels"], key=lambda c: abs(c["freq"] - freq_hz))
            if abs(ch["freq"] - freq_hz) > 400.0:
                ch = None
        if ch is None:                    # nessun segnale rilevato: la finestra si apre comunque, a quella frequenza
            r = self.ctl.add_manual_channel(freq_hz) if hasattr(self.ctl, "add_manual_channel") else None
            if r is None:
                self._log("Finestra di decodifica: non disponibile a questa frequenza")
                return
            ch = dict(id=r[0], freq=r[1], rawn=0, raw="", mode="CW", call="", wpm=0.0, snr=0.0, good=0.0)
        else:
            if hasattr(self.ctl, "pin_channel"):                           # il canale resta aperto finche' c'e' la finestra
                self.ctl.pin_channel(ch["id"])
        for w in self.decoders:
            if w.alive and w.chan_id == ch["id"]:
                w.lift()
                return
        n = len(self.decoders)
        self.decoders.append(DecoderWindow(self, ch, 40 + 28 * (n % 8), 120 + 28 * (n % 8)))
        self.decoders = [w for w in self.decoders if w.alive]

    def _menu_tune(self):
        if self._menu_spot:
            self._tune(self._menu_spot["freq_khz"], self._menu_spot.get("mode"))

    def _menu_copy(self):
        if self._menu_spot:
            self.clipboard_clear()
            self.clipboard_append(self._menu_spot["call"])

    def _expire_spots(self):
        """Rimuove dall'elenco gli spot piu' vecchi della durata massima impostata."""
        mx = self.cfg.spot_max_age
        if mx <= 0 or not self.spots_all:
            return
        limit = time.time() - mx * 60
        keep = [s for s in self.spots_all if s.get("heard", s["time"]) >= limit]
        if len(keep) != len(self.spots_all):
            self.spots_all[:] = keep
            self._refresh_spots()

    def _ch_dbl(self, _e):
        sel = self.ch_tv.selection()
        if sel:
            try:
                self._tune(float(self.ch_tv.set(sel[0], "freq")))
            except ValueError:
                pass

    def _export(self, kind):
        rows = [s for s in self.spots_all if self._passes(s)]
        if not rows:
            messagebox.showinfo(APP_NAME, "Nessuno spot da esportare (controlla i filtri).")
            return
        ext = ".csv" if kind == "csv" else ".adi"
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile="spot_cw" + ext,
                                            filetypes=[("CSV" if kind == "csv" else "ADIF", "*" + ext)])
        if not path:
            return
        try:
            (export_csv(rows, path) if kind == "csv" else export_adif(rows, path, self.cfg.my_call))
            self._log(f"Esportati {len(rows)} spot in {path}")
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Esportazione non riuscita: {e}")

    # ------------------------------------------------------------ DXCC / log
    def download_cty(self):
        self._log("Scarico cty.dat…")

        def work():
            p = Dxcc.download_cty()
            self.q.put(("cty", p))
        threading.Thread(target=work, daemon=True).start()

    def download_master(self):
        self._log("Scarico il database master…")

        def work():
            self.q.put(("master", MasterDB.download()))
        threading.Thread(target=work, daemon=True).start()

    def load_master_file(self):
        path = filedialog.askopenfilename(title="MASTER.DTA / MASTER.SCP",
                                          filetypes=[("Master", "*.dta *.scp *.txt"), ("Tutti", "*.*")])
        if path:
            try:
                n = self.master_db.load_file(path)
                self.cfg.master_path = path
                self.cfg.save()
                self._log(f"Master caricato: {n} nominativi")
            except Exception as e:
                messagebox.showerror(APP_NAME, f"File non valido: {e}")
            self._cty_refresh()

    def load_cty_file(self):
        path = filedialog.askopenfilename(title="cty.dat", filetypes=[("cty.dat", "*.dat"), ("Tutti", "*.*")])
        if path:
            try:
                n = self.dxcc.load_cty_file(path)
                self.cfg.cty_path = path
                self.cfg.save()
                self._log(f"cty.dat caricato: {n} entità")
            except Exception as e:
                messagebox.showerror(APP_NAME, f"File non valido: {e}")
            self._cty_refresh()

    def import_adif(self):
        path = filedialog.askopenfilename(title="Log ADIF",
                                          filetypes=[("ADIF", "*.adi *.adif"), ("Tutti", "*.*")])
        if not path:
            return
        try:
            tot, ok = self.worked.import_adif_file(path, self.dxcc)
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Importazione non riuscita: {e}")
            return
        self._log(f"Log importato: {tot} record, {ok} con Paese riconosciuto; "
                  f"{len(self.worked.entities)} Paesi lavorati")
        self._cty_refresh()
        self._refresh_spots()

    def clear_worked(self):
        if messagebox.askyesno(APP_NAME, "Azzerare i Paesi lavorati importati?"):
            self.worked.clear()
            self._cty_refresh()
            self._refresh_spots()

    def _cty_refresh(self):
        dlg = getattr(self, "_dlg", None)
        try:
            if dlg and dlg.winfo_exists():
                dlg.refresh_dxcc_info()
        except tk.TclError:
            pass
        self._set_status()

    # ------------------------------------------------------------ refresh
    def _tick(self):
        """Ciclo periodico dell'interfaccia: un errore non deve MAI fermarlo (altrimenti panadapter, cursore e
        tabelle si bloccano): viene scritto nel Log e il ciclo riparte."""
        try:
            self._tick_body()
        except Exception as e:
            import traceback
            tb = traceback.extract_tb(e.__traceback__)[-1]
            msg = f"ERRORE interno ({type(e).__name__}: {e}) in {tb.name} riga {tb.lineno}"
            if msg != getattr(self, "_last_tick_err", None):
                self._last_tick_err = msg
                try:
                    self._log(msg)
                except Exception:
                    pass
        finally:
            self.after(REFRESH_MS, self._tick)

    def _tick_body(self):
        self._tick_n += 1
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self._log(val)
                elif kind == "spot":
                    self._add_spot(val)
                elif kind == "update":
                    self._show_update(val)
                elif kind == "updprog":
                    g, t = val
                    self.btn_update.configure(text=(f"{100 * g // t}%" if t else f"{g // 1024} kB"))
                elif kind == "updready":
                    self._update_ready(val)
                elif kind == "upderr":
                    self.btn_update.configure(state="normal", text=self._L(f"Aggiorna a {self._update_info['version']}", f"Update to {self._update_info['version']}"))
                    messagebox.showerror(self._L("Aggiornamento", "Update"), self._L(f"Download non riuscito: {val}", f"Download failed: {val}"))
                elif kind == "eibi":
                    self._log(val)
                elif kind == "bcreport":
                    self.mw_panel.report_ready(val)
                elif kind == "mwlist_reload":
                    self.mw_panel.refresh_list(force=True)
                elif kind == "bcdone":
                    self.mw_panel.rec_btn.configure(state="normal")
                    self.mw_panel.prog.configure(text="")
                elif kind == "wide":
                    self._wide_item(val)
                elif kind == "rbn":
                    self.rbn_all.insert(0, val)
                    del self.rbn_all[6000:]
                elif kind == "unspot":
                    n = len(self.spots_all)
                    self.spots_all[:] = [s for s in self.spots_all if s is not val]
                    if len(self.spots_all) != n:
                        self._refresh_spots()
                elif kind == "master":
                    if val:
                        try:
                            n = self.master_db.load_file(val)
                            self.cfg.master_path = val
                            self._log(f"Master caricato: {n} nominativi")
                        except Exception as e:
                            self._log(f"Master non leggibile: {e}")
                    else:
                        self._log("Download del master non riuscito: usa 'Carica master da file…'")
                    self._cty_refresh()
                elif kind == "radios":
                    items = [f"{r.get('ip', '?')}  {r.get('model', '')} {r.get('nickname', '')}".strip()
                             for r in val]
                    self.ip_cb["values"] = items
                    if items:
                        self.ip.set(items[0])
                    self._log(f"Trovate {len(items)} radio" if items else
                              "Nessuna radio trovata (inserisci l'IP a mano)")
                elif kind == "connected":
                    self._busy = False
                    self._set_status()
                    self._update_band_buttons()
                elif kind == "error":
                    self._busy = False
                    self._set_status()
                    self._log("ERRORE: " + val)
                    messagebox.showerror(APP_NAME, val)
                elif kind == "cty":
                    if val:
                        self.dxcc.load_cty_file(val)
                        self._log(f"cty.dat scaricato: {self.dxcc.count} entità")
                    else:
                        self._log("Download di cty.dat non riuscito: usa 'Carica cty.dat da file…'")
                    self._cty_refresh()
        except queue.Empty:
            pass

        for w in list(self.decoders):
            if w.alive:
                w.refresh(self._snap)
            else:
                self.decoders.remove(w)
        eng = self.ctl.engine if self.ctl.connected else None
        if eng:
            snap = eng.snapshot()
            self._snap = snap
            if not snap:                                  # spettro non ancora disponibile (dopo un cambio di centro): il cursore segue comunque
                try:
                    v = self.ctl.slice_freqs_hz()
                    self.view.vfo_hz = v[0] if v else None
                    self.view.vfo_band = self.ctl.vfo_band_hz()
                except Exception:
                    pass
            if snap:
                try:
                    v = self.ctl.slice_freqs_hz()
                    self.view.vfo_hz = v[0] if v else None
                    self.view.vfo_band = self.ctl.vfo_band_hz() if hasattr(self.ctl, "vfo_band_hz") else None
                except Exception:
                    self.view.vfo_hz = None
                vsnap, vrows = self.ctl.view_snapshot(snap) if hasattr(self.ctl, "view_snapshot") else (snap, None)
                rows = eng.drain_rows()
                self.view.dbm_offset = float(getattr(self.cfg, "dbm_offset", 0.0))
                self._vfo_show()
                self._sig_update(snap)
                self._hfdl_bands_update()
                self.view.update(vsnap, rows if vrows is None else vrows)
                self._fill_channels(snap)
                self._hf_update(snap["channels"])
                try:
                    vfo = self.view.vfo_hz
                    off = float(getattr(self.cfg, "dbm_offset", 0.0))
                    if self.cfg.wide_band == "MW" or self.nb.select() == str(self._mw_tab) or self._mw_tab in self._detached:
                        self.mw_panel.update(vsnap, vfo, off)
                    if self.cfg.client == "sdrconnect" and (self.nb.select() == str(self._fm_tab) or self._fm_tab in self._detached
                                                           or self.cfg.mode_rds):
                        self.fm_panel.update(vsnap, vfo, off)
                except Exception:
                    pass
                self.range_lbl.configure(
                    text=describe_ranges(snap["ranges"] or []) if snap["ranges"] is not None else "tutto")
            if self._tick_n % 5 == 0:
                self._set_status()
                self._update_band_buttons()
        if self._tick_n % 10 == 0:
            self._refresh_rbn()
        if self._tick_n % 5 == 0:
            self._expire_spots()
            now = time.time()
            for iid, s in list(self.iid_spot.items())[:300]:
                try:
                    self.spot_tv.set(iid, "age", fmt_age(now - s.get("heard", s["time"])))
                except tk.TclError:
                    pass

    def _fill_channels(self, snap):
        if self.nb.select() != str(self.ch_tab) and self.ch_tab not in self._detached:
            return
        tv = self.ch_tv
        tv.delete(*tv.get_children())
        self._ch_ids = {}
        try:       # testo piu' lungo possibile: gli ultimi caratteri che stanno nella colonna (~7 px per carattere)
            ncar = max(48, int(tv.column("text", "width")) // 7)
        except (tk.TclError, ValueError):
            ncar = 120
        for c in sorted(snap["channels"], key=lambda c: c["freq"]):
            try:
                st = self._eibi_text(c["freq"] / 1000.0, 1.0)
            except Exception:
                st = ""
            iid = tv.insert("", "end", values=(f"{c['freq'] / 1000:.2f}", c["call"], c.get("mode", "CW"), f"{c.get('drift', 0):+.0f}",
                                               f"{c['snr']:.0f}", f"{c['wpm']:.0f}", f"{c['good'] * 100:.0f}%", st,
                                               c["text"].strip()[-ncar:]))
            self._ch_ids[iid] = c.get("id")


def main(edition="flex"):
    App(edition).mainloop()
