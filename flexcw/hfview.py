"""Scheda "Maritime decoder": i testi dei 4 segnali piu' forti decodificati in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF.

Logica senza interfaccia grafica (testabile da sola): HfStreams riceve i canali del motore (uno snapshot al secondo) e
i messaggi Packet HF, e decide quali 4 flussi mostrare nei 4 riquadri."""
import re

HF_MODES = ("NAVTEX", "DSC", "PACTOR", "AMTOR", "SITOR")
N_SLOTS = 4
FREE_S = 60.0                  # un riquadro senza nuovo testo da piu' di 60 s viene liberato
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
        self.streams = {}        # chiave -> dict(label, freq, snr, text, raw, seen, text_t, manual)
        self.slots = [None] * N_SLOTS

    def _stream(self, key, now, **kw):
        s = self.streams.get(key)
        if s is None:
            s = self.streams[key] = dict(label="", freq=0.0, snr=0.0, text="", raw="", seen=now, text_t=now, manual=False)
        s.update(kw)
        return s

    def _set_text(self, s, raw, now):
        raw = _CTRL.sub("", raw or "")
        if raw and raw != s["raw"]:                      # nuovo testo: azzera il conto dei 60 s
            s["raw"] = raw
            s["text"] = raw[-MAX_CHARS:]
            s["text_t"] = now

    def update_channels(self, channels, now):
        """channels: elenco dei canali dello snapshot del motore (dict con id, freq [Hz], snr, mode, raw)."""
        manual = {s["cid"]: k for k, s in self.streams.items() if s.get("manual") and "cid" in s}
        for c in channels:
            cid = c.get("id")
            if cid in manual:                                           # inviato a mano: segue il canale (anche se non HF-digitale)
                s = self._stream(manual[cid], now, label=c.get("mode", "") or "HF", freq=c["freq"] / 1000.0,
                                 snr=float(c.get("snr", 0.0)), seen=now)
                self._set_text(s, c.get("raw", ""), now)
                continue
            lab = hf_label(c.get("mode", ""))
            if not lab:
                continue
            key = (lab.split("-")[0].split(" ")[0], round(c["freq"] / 1000.0, 1))      # modo + frequenza al decimo di kHz
            s = self._stream(key, now, label=lab, freq=c["freq"] / 1000.0, snr=float(c.get("snr", 0.0)), seen=now)
            self._set_text(s, c.get("raw", ""), now)

    def add_packet(self, item, now):
        """Messaggio Packet HF (kind PktHF) dalla decodifica a banda larga."""
        key = ("PktHF", round(item["freq_khz"], 1))
        s = self._stream(key, now, label="Packet HF", freq=item["freq_khz"], snr=PKT_SCORE, seen=now)
        line = f"{item.get('text', '')}".strip()
        if line:
            s["text"] = (s["text"] + line + "\n")[-MAX_CHARS:]
            s["text_t"] = now

    def send(self, slot, ch, now):
        """Invia a mano un canale (dict dello snapshot) al riquadro slot (0..3); sostituisce il contenuto del riquadro."""
        key = ("manual", ch["id"])
        for k, s in list(self.streams.items()):
            if s.get("manual") and s.get("cid") == ch["id"] and k != key:
                del self.streams[k]
        self.streams.pop(key, None)
        s = self._stream(key, now, label=ch.get("mode", "") or "HF", freq=ch["freq"] / 1000.0,
                         snr=float(ch.get("snr", 0.0)), seen=now, manual=True, cid=ch["id"])
        self._set_text(s, ch.get("raw", ""), now)
        s["text_t"] = now
        self.slots = [None if k == key else k for k in self.slots]      # lo stesso canale non compare in due riquadri
        self.slots[slot] = key

    def _score(self, s, now):
        return s["snr"] - (0.0 if now - s["seen"] < 15.0 else 100.0)     # i flussi non piu' attivi passano dopo quelli vivi

    def select(self, now):
        """Aggiorna i 4 riquadri: un flusso resta nel suo riquadro finche' e' tra i 4 piu' forti (o finche' e' stato inviato
        a mano); un riquadro senza nuovo testo da oltre 60 s viene liberato. Restituisce 4 elementi (chiave, flusso) o (None, None)."""
        for k in [k for k, s in self.streams.items() if now - s["seen"] > KEEP_S]:
            del self.streams[k]
        live = {k for k, s in self.streams.items() if now - s["text_t"] <= FREE_S}
        slots = [k if k in live else None for k in self.slots]
        auto = sorted((k for k in live if k not in slots and not self.streams[k].get("manual")),
                      key=lambda k: -self._score(self.streams[k], now))
        for k in auto:
            if None not in slots:
                # tutti occupati: un flusso piu' forte prende il posto del piu' debole tra quelli non inviati a mano
                weak = [i for i, x in enumerate(slots) if x and not self.streams[x].get("manual")]
                if not weak:
                    break
                w = min(weak, key=lambda i: self._score(self.streams[slots[i]], now))
                if self._score(self.streams[k], now) > self._score(self.streams[slots[w]], now):
                    slots[w] = k
                continue
            slots[slots.index(None)] = k
        self.slots = slots
        return [(k, self.streams[k]) if k else (None, None) for k in slots]

    def clear(self):
        self.streams.clear()
        self.slots = [None] * N_SLOTS
