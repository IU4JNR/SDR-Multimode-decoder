"""Scheda "HF decoder": i testi dei 4 segnali piu' forti decodificati in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF.

Logica senza interfaccia grafica (testabile da sola): HfStreams riceve i canali del motore (uno snapshot al secondo) e
i messaggi Packet HF, e decide quali 4 flussi mostrare nei 4 riquadri."""
import re

HF_MODES = ("NAVTEX", "DSC", "PACTOR", "AMTOR", "SITOR")
N_SLOTS = 4
KEEP_S = 180.0                 # un flusso non piu' ricevuto resta visibile ancora per 3 minuti
PKT_SCORE = 10.0               # Packet HF non ha una misura di segnale: valore nominale finche' e' recente
MAX_CHARS = 2500

_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def hf_label(mode):
    """Etichetta del canale del motore se e' una delle modalita' di questa scheda, altrimenti ''."""
    m = (mode or "").upper()
    for k in HF_MODES:
        if m.startswith(k):
            return mode
    return ""


class HfStreams:
    def __init__(self):
        self.streams = {}        # chiave -> dict(label, freq, snr, text, seen)
        self.slots = [None] * N_SLOTS

    def update_channels(self, channels, now):
        """channels: elenco dei canali dello snapshot del motore (dict con freq [Hz], snr, mode, raw)."""
        for c in channels:
            lab = hf_label(c.get("mode", ""))
            if not lab:
                continue
            key = (lab.split("-")[0].split(" ")[0], round(c["freq"] / 1000.0, 1))      # modo + frequenza al decimo di kHz
            s = self.streams.setdefault(key, dict(label=lab, freq=c["freq"] / 1000.0, snr=0.0, text="", seen=now))
            s.update(label=lab, freq=c["freq"] / 1000.0, snr=float(c.get("snr", 0.0)), seen=now)
            raw = _CTRL.sub("", c.get("raw", "") or "")
            if raw:
                s["text"] = raw[-MAX_CHARS:]

    def add_packet(self, item, now):
        """Messaggio Packet HF (kind PktHF) dalla decodifica a banda larga."""
        key = ("PktHF", round(item["freq_khz"], 1))
        s = self.streams.setdefault(key, dict(label="Packet HF", freq=item["freq_khz"], snr=PKT_SCORE, text="", seen=now))
        s["seen"] = now
        s["snr"] = PKT_SCORE
        line = f"{item.get('text', '')}".strip()
        if line:
            s["text"] = (s["text"] + line + "\n")[-MAX_CHARS:]

    def _score(self, s, now):
        return s["snr"] - (0.0 if now - s["seen"] < 15.0 else 100.0)     # i flussi non piu' attivi passano dopo quelli vivi

    def select(self, now):
        """Aggiorna i 4 riquadri: un flusso resta nel suo riquadro finche' e' tra i 4 piu' forti. Restituisce l'elenco di 4
        elementi (flusso o None)."""
        for k in [k for k, s in self.streams.items() if now - s["seen"] > KEEP_S]:
            del self.streams[k]
        ranked = sorted(self.streams, key=lambda k: -self._score(self.streams[k], now))[:N_SLOTS]
        slots = [k if k in ranked else None for k in self.slots]
        for k in ranked:
            if k not in slots:
                slots[slots.index(None)] = k
        self.slots = slots
        return [(k, self.streams[k]) if k else (None, None) for k in slots]

    def clear(self):
        self.streams.clear()
        self.slots = [None] * N_SLOTS
