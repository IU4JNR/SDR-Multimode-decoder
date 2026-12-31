"""Scheda «Time Signals»: stato e testo decodificato di DCF77 (77,5 kHz) e MSF (60 kHz)."""
import time
import tkinter as tk
from tkinter import ttk

from .i18n import get_lang

BG, PANEL, PANEL2, FG, MUTED, ACCENT, LINE = "#10151c", "#171d26", "#1f2733", "#e6edf3", "#8b98a9", "#4cc2ff", "#2d3745"
GOOD, WARN, BAD = "#5fd38d", "#ffb454", "#ff6b6b"

CARDS = (("DCF77", 77.5, "Mainflingen (DE)"), ("MSF", 60.0, "Anthorn (UK)"))
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
MONTHS_IT = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")


def L(it, en):
    return en if get_lang() == "en" else it


def state_text(st, sec):
    return {
        "idle": L("Non in ascolto: premi il pulsante nella barra", "Not listening: press the button in the bar"),
        "searching": L("Cerco la portante e il ritmo dei secondi…", "Looking for the carrier and the seconds pulse…"),
        "weak": L("Segnale troppo debole o instabile", "Signal too weak or unstable"),
        "locked": L("Secondi agganciati: attendo il segnale di inizio minuto", "Seconds locked: waiting for the minute mark"),
        "receiving": L(f"Ricevo il minuto: secondo {sec if sec is not None else '–'} di 60",
                       f"Receiving the minute: second {sec if sec is not None else '–'} of 60"),
        "decoded": L("Ora decodificata (attendo la conferma del minuto successivo)", "Time decoded (waiting for the next minute to confirm)"),
        "synced": L("Sincronizzato: minuti consecutivi concordi", "Synchronised: consecutive minutes agree"),
    }.get(st, st)


def state_color(st):
    return {"synced": GOOD, "decoded": GOOD, "receiving": ACCENT, "locked": ACCENT, "weak": WARN, "searching": WARN}.get(st, MUTED)


class Card(tk.Frame):
    def __init__(self, master, name, khz, site):
        super().__init__(master, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        self.name = name
        self.item = None
        self.seen = 0.0
        head = tk.Frame(self, bg=PANEL)
        head.pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(head, text=name, bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).pack(side="left")
        tk.Label(head, text=f"  {khz:g} kHz · {site}", bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).pack(side="left", pady=(5, 0))
        self.st = tk.Label(self, text="", bg=PANEL, fg=MUTED, anchor="w", font=("Segoe UI", 10, "bold"))
        self.st.pack(fill="x", padx=14, pady=(2, 6))
        self.time_l = tk.Label(self, text="--:--", bg=PANEL, fg=FG, anchor="w", font=("Consolas", 34, "bold"))
        self.time_l.pack(fill="x", padx=14)
        self.date_l = tk.Label(self, text="", bg=PANEL, fg=FG, anchor="w", font=("Segoe UI", 12))
        self.date_l.pack(fill="x", padx=14)
        self.utc_l = tk.Label(self, text="", bg=PANEL, fg=MUTED, anchor="w", font=("Segoe UI", 10))
        self.utc_l.pack(fill="x", padx=14, pady=(0, 6))
        self.cv = tk.Canvas(self, height=44 if name == "MSF" else 30, bg=PANEL, highlightthickness=0)
        self.cv.pack(fill="x", padx=14, pady=(2, 4))
        self.cv.bind("<Configure>", lambda e: self.draw_bits())
        self.info = tk.Label(self, text="", bg=PANEL, fg=MUTED, anchor="w", justify="left", font=("Segoe UI", 9), wraplength=520)
        self.info.pack(fill="x", padx=14, pady=(0, 10))
        self.render(None)

    def draw_bits(self):
        c = self.cv
        c.delete("all")
        it = self.item or {}
        w = max(120, c.winfo_width() - 2)
        cell = w / 60.0
        rows = [("bits", 2)] + ([("bitsB", 24)] if self.name == "MSF" else [])
        h = 16 if self.name == "DCF77" else 16
        sec = it.get("second")
        for key, y in rows:
            bits = it.get(key)
            for i in range(60):
                x0 = 1 + i * cell
                v = bits[i] if bits is not None and i < len(bits) else "future"
                known = sec is not None and (i < sec)
                if bits is None or (v is None and not known):
                    fill, out = PANEL2, LINE
                elif v is None:
                    fill, out = PANEL, BAD
                elif v == "future":
                    fill, out = PANEL2, LINE
                else:
                    fill, out = (ACCENT if v else "#46566b"), PANEL
                c.create_rectangle(x0, y, x0 + cell - 1.5, y + h, fill=fill, outline=out)
            if sec is not None and 0 <= sec < 60 and key == "bits":
                c.create_line(1 + sec * cell, 0, 1 + sec * cell, y + h + 2, fill=WARN)

    def render(self, it):
        self.item = it
        if it is None or time.time() - self.seen > 6:
            self.st.configure(text=state_text("idle", None), fg=MUTED)
            if it is None:
                self.time_l.configure(text="--:--", fg=MUTED)
                self.date_l.configure(text="")
                self.utc_l.configure(text="")
                self.info.configure(text="")
            self.draw_bits()
            return
        st = it.get("state", "searching")
        self.st.configure(text=state_text(st, it.get("second")), fg=state_color(st))
        last = it.get("last")
        if last:
            loc = last["local"]
            mon = (MONTHS_EN if get_lang() == "en" else MONTHS_IT)[loc.month - 1]
            wd = (("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday") if get_lang() == "en"
                  else ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"))[loc.isoweekday() - 1]
            self.time_l.configure(text=f"{loc:%H:%M} {last['dst_name']}", fg=FG if st in ("synced", "decoded") else WARN)
            self.date_l.configure(text=f"{wd} {loc.day} {mon} {loc.year}")
            extra = ""
            if last.get("announce"):
                extra += L("  ·  cambio ora legale annunciato", "  ·  clock change announced")
            if last.get("leap"):
                extra += L("  ·  secondo intercalare annunciato", "  ·  leap second announced")
            self.utc_l.configure(text=f"UTC {last['utc']:%H:%M}" + extra)
        txt = (L(f"Portante {it.get('level', 0):.1f} dB · contrasto {it.get('contrast', 0):.2f} · minuti validi {it.get('minutes_ok', 0)}"
                 f" · errori {it.get('minutes_bad', 0)}",
                 f"Carrier {it.get('level', 0):.1f} dB · contrast {it.get('contrast', 0):.2f} · valid minutes {it.get('minutes_ok', 0)}"
                 f" · errors {it.get('minutes_bad', 0)}"))
        if it.get("error"):
            txt += L(f"\nUltimo errore: {it['error']}", f"\nLast error: {it['error']}")
        if last and last.get("offset") is not None:
            txt += L(f"\nOrologio del PC rispetto al segnale: {last['offset']:+.1f} s (indicativo: comprende la latenza dei flussi IQ)",
                     f"\nPC clock versus the signal: {last['offset']:+.1f} s (indicative: includes the IQ stream latency)")
        self.info.configure(text=txt)
        self.draw_bits()


class TimeSignalsPanel(tk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent, bg=BG)
        self.app = app
        ttk.Label(self, text=L("Premi DCF77 o MSF nella barra: il ricevitore va sulla portante (AM) e il decoder legge ora e data. "
                               "Il tempo trasmesso descrive il minuto che inizia al segnale di minuto successivo; servono circa due minuti.",
                               "Press DCF77 or MSF in the bar: the receiver goes to the carrier (AM) and the decoder reads time and date. "
                               "The transmitted time describes the minute that starts at the next minute mark; it takes about two minutes."),
                  style="Muted.TLabel", wraplength=1200, justify="left").pack(fill="x", padx=8, pady=(6, 2))
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=8, pady=4)
        self.cards = {}
        for i, (n, k, s) in enumerate(CARDS):
            c = Card(row, n, k, s)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            row.columnconfigure(i, weight=1, uniform="c")
            self.cards[n] = c
        cols = (("utc", "UTC", 130, "center"), ("st", "Station", 70, "center"), ("local", "Ora locale", 150, "center"),
                ("zone", "Zona", 60, "center"), ("off", "PC (s)", 70, "center"), ("run", "Minuti consecutivi", 120, "center"),
                ("note", "Nota", 400, "w"))
        self.tv = ttk.Treeview(self, columns=[c[0] for c in cols], show="headings", height=5)
        for cid, t, w, a in cols:
            self.tv.heading(cid, text={"st": L("Stazione", "Station"), "zone": L("Zona", "Zone"), "local": L("Ora locale", "Local time"),
                                       "run": L("Minuti consecutivi", "Consecutive minutes"), "note": L("Nota", "Note"),
                                       "off": L("PC (s)", "PC (s)")}.get(cid, t))
            self.tv.column(cid, width=w, anchor=a, stretch=(cid == "note"))
        self.tv.tag_configure("bad", foreground=BAD)
        self.tv.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.after(1000, self._tick)

    def update_item(self, it):
        c = self.cards.get(it.get("station"))
        if c is None:
            return
        c.seen = time.time()
        c.render(it)
        ev = it.get("event")
        if ev == "decoded":
            d = it["decoded"]
            off = d.get("offset")
            self.tv.insert("", 0, values=(f"{d['utc']:%Y-%m-%d %H:%M}", it["station"], f"{d['local']:%Y-%m-%d %H:%M}", d["dst_name"],
                                          "" if off is None else f"{off:+.1f}", d.get("valid_run", 1),
                                          L("sincronizzato", "synchronised") if d.get("valid_run", 1) >= 2 else L("primo minuto valido", "first valid minute")))
        elif ev == "bad":
            self.tv.insert("", 0, values=(time.strftime("%Y-%m-%d %H:%M", time.gmtime()), it["station"], "", "", "", 0,
                                          L("minuto scartato: ", "minute discarded: ") + str(it.get("error", ""))), tags=("bad",))
        kids = self.tv.get_children()
        if len(kids) > 200:
            self.tv.delete(*kids[200:])

    def _tick(self):
        try:
            for c in self.cards.values():
                if c.item is not None and time.time() - c.seen > 6:
                    c.render(c.item)
            self.after(1000, self._tick)
        except tk.TclError:
            pass
