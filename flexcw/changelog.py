"""Finestra «Novità» mostrata alla prima partenza dopo l'installazione o l'aggiornamento (una volta per versione)."""
import tkinter as tk
from tkinter import ttk

NEWS = {
    "1.31": {
        "it": [
            "Versione finale 1.31 (non è più una release candidate).",
            "Segnali orari: nuovi pulsanti DCF77 (77,5 kHz) e MSF (60 kHz) portano il ricevitore sulla portante e la scheda Time Signals mostra ora e data decodificate, con i bit del minuto, la qualità e lo scarto dall'orologio del PC.",
            "Barra: Decodifica e Filtro accanto a Ham Band, poi DCF77, MSF, LF/NDB, MW e GEN HF.",
            "Aggiornamento automatico: il pulsante Aggiorna scarica l'installer, lo avvia e riapre il programma da solo, senza passare da GitHub (prima un errore sul nome del repository lo impediva).",
            "Elenco onde medie: importazione e scarico MWLIST unito a EiBi, scelta della stazione quando più emittenti sono sulla stessa frequenza.",
            "Schede: «Maritime decoder» (ex HF decoder), l'Output segue i pulsanti, la scheda V/UHF compare solo con SDRconnect, Output staccabile con la freccia grigia.",
            "Impostazioni ridimensionabili e scorrevoli (Salva e Annulla sempre visibili sui monitor piccoli); «Buy me a coffee» con la tazzina.",
            "Correzione: un preset MW, LF/NDB o V/U/SHF rimasto memorizzato non blocca più i nominativi in banda radioamatoriale.",
            "Nota: è stato provato con radio e segnali simulati; i riscontri con radio reali sono benvenuti (Report bug).",
        ],
        "en": [
            "Final release 1.31 (no longer a release candidate).",
            "Time signals: new DCF77 (77.5 kHz) and MSF (60 kHz) buttons move the receiver to the carrier, and the Time Signals tab shows the decoded time and date, the minute's bits, the quality and the offset from the PC clock.",
            "Bar: Decoding and Filter next to Ham Band, then DCF77, MSF, LF/NDB, MW and GEN HF.",
            "Automatic update: the Update button downloads the installer, starts it and reopens the program by itself, without going through GitHub (a repository-name error prevented it before).",
            "Medium-wave list: MWLIST import and download merged with EiBi, a station chooser when several broadcasters share a frequency.",
            "Tabs: \"Maritime decoder\" (formerly HF decoder), the Output follows the buttons, the V/UHF tab only appears with SDRconnect, detachable Output with the grey arrow.",
            "Resizable, scrollable Settings (Save and Cancel always visible on small monitors); \"Buy me a coffee\" with the coffee cup.",
            "Fix: a leftover MW, LF/NDB or V/U/SHF preset no longer blocks callsigns in the amateur bands.",
            "Note: tested with simulated radios and signals; feedback from real radios is welcome (Report bug).",
        ],
    },
}


def has_news(version):
    return version in NEWS


def title(version, lang):
    return (f"What's new in version {version}" if lang == "en" else f"Novità della versione {version}")


class ChangelogDialog(tk.Toplevel):
    def __init__(self, app, version, lang, colors):
        super().__init__(app)
        bg, panel, fg, muted, acc = colors
        self.title(title(version, lang))
        self.configure(bg=bg)
        self.transient(app)
        self.resizable(True, True)
        tk.Label(self, text=title(version, lang), bg=bg, fg=acc, font=("Segoe UI", 15, "bold"), anchor="w").pack(fill="x", padx=18, pady=(16, 6))
        frame = tk.Frame(self, bg=panel, highlightthickness=1, highlightbackground="#2d3745")
        frame.pack(fill="both", expand=True, padx=18, pady=6)
        txt = tk.Text(frame, bg=panel, fg=fg, wrap="word", relief="flat", borderwidth=0, padx=12, pady=10, font=("Segoe UI", 10),
                      width=82, height=18, spacing3=6, cursor="arrow")
        sb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        for line in NEWS[version][lang if lang in ("it", "en") else "it"]:
            txt.insert("end", "•  " + line + "\n")
        txt.configure(state="disabled")
        bar = tk.Frame(self, bg=bg)
        bar.pack(fill="x", padx=18, pady=(6, 14))
        ttk.Button(bar, text="OK", style="Accent.TButton", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - self.winfo_reqwidth()) // 2)
        y = app.winfo_rooty() + 60
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.lift()
        self.focus_set()
