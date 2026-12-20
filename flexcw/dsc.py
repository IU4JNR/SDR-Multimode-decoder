"""GMDSS / DSC (Digital Selective Calling) in MF/HF: ITU-R M.493, FSK 100 baud, shift 170 Hz (tono alto = B = 0,
tono basso = Y = 1; per il J2B il centro audio e' 1700 Hz).

Simbolo da 10 bit: 7 bit di informazione (LSB per primo) + 3 bit con il numero di elementi B (zeri) fra i 7 bit
(MSB per primo). Fasatura: 6 caratteri DX (125) alternati a RX 111...104; ogni carattere e' ripetuto 5 posizioni piu'
avanti (diversita' nel tempo). Segue il formato (due volte), indirizzo, categoria, auto-identificazione, messaggi,
EOS (tre volte nelle posizioni DX) e il carattere di controllo ECC (OR esclusivo dei caratteri da formato a EOS).

Verificato solo con segnali sintetici prodotti da encode_call() e con le tabelle della raccomandazione; non con
trasmissioni reali."""
import numpy as np

from .digital import FskBits, DigiStats

W7 = (1 << np.arange(7)).astype(np.int64)

FORMATS = {102: "AREA GEOGRAFICA", 112: "SOCCORSO", 114: "GRUPPO", 116: "TUTTE LE NAVI", 120: "INDIVIDUALE",
           123: "INDIVIDUALE AUTOMATICA"}
CATEGORY = {100: "ROUTINE", 106: "AFFARI DI BORDO", 108: "SICUREZZA", 110: "URGENZA", 112: "SOCCORSO"}
NATURE = {100: "INCENDIO/ESPLOSIONE", 101: "ALLAGAMENTO", 102: "COLLISIONE", 103: "INCAGLIO", 104: "INCLINAZIONE",
          105: "AFFONDAMENTO", 106: "DERIVA SENZA GOVERNO", 107: "NON SPECIFICATO", 108: "ABBANDONO NAVE",
          109: "PIRATERIA", 110: "UOMO IN MARE", 112: "EPIRB"}
TELECMD = {100: "TELEFONIA F3E/G3E SIMPLEX", 101: "TELEFONIA F3E/G3E DUPLEX", 103: "POLLING", 104: "IMPOSSIBILE RISPONDERE",
           105: "FINE CHIAMATA", 106: "DATI", 109: "TELEFONIA J3E", 110: "ACK SOCCORSO", 111: "RELAY SOCCORSO",
           112: "FEC F1B/J2B", 113: "ARQ F1B/J2B", 118: "TEST", 119: "AGGIORNAMENTO POSIZIONE", 121: "RICHIESTA POSIZIONE",
           126: "NESSUNA INFORMAZIONE"}
EOS = {117: "RQ", 122: "BQ", 127: ""}
DSC_KHZ = (2187.5, 4207.5, 6312.0, 8414.5, 12577.0, 16804.5)       # frequenze assegnate DSC MF/HF (kHz)
DSC_DIAL_OFFSET_KHZ = 1.7                                          # USB: i toni stanno a 1615/1785 Hz sopra il dial


def sym_bits(v):
    """Simbolo 0..127 -> 10 bit (lista di 0/1): info LSB first + numero di zeri in 3 bit MSB first."""
    info = [(v >> i) & 1 for i in range(7)]
    z = 7 - sum(info)
    return info + [(z >> 2) & 1, (z >> 1) & 1, z & 1]


def digits_to_syms(s):
    return [int(s[i:i + 2]) for i in range(0, len(s), 2)]


def encode_call(fs, addr=None, cat=None, selfid="", tc=(), nature=None, pos="", utc="", sub=126, eos=127, dot=200):
    """Genera i bit di una chiamata DSC (per i test). addr/selfid: stringhe di 10 cifre; pos: 10 cifre; utc: 4 cifre."""
    msg = [fs, fs]
    if fs in (102, 114, 120, 123) and addr:
        msg += digits_to_syms(addr)
    if fs == 112:
        msg += digits_to_syms(selfid) + [nature] + digits_to_syms(pos) + digits_to_syms(utc) + [sub]
    else:
        msg += ([cat] if cat is not None else []) + digits_to_syms(selfid) + list(tc)
    ecc = 0
    for v in [msg[0]] + msg[2:] + [eos]:
        ecc ^= v
    dx = [125] * 6 + msg + [eos, eos, eos, ecc]
    # posizioni: DX nei posti pari, RX nei dispari; RX = fasatura 111..104 e poi il carattere DX di 5 posizioni prima
    n = 12 + 2 * (len(msg) + 4)
    slots = [None] * (n + 12)
    for i in range(6):
        slots[2 * i] = 125
        slots[2 * i + 1] = 111 - i
    slots[12 + 1], slots[14 + 1] = 105, 104
    for j, v in enumerate(dx[6:]):
        slots[12 + 2 * j] = v
    for k in range(len(slots)):
        if k % 2 == 1 and slots[k] is None and k - 5 >= 12:
            slots[k] = slots[k - 5]
    slots = [s if s is not None else 126 for s in slots[:n + 6]]
    bits = [1, 0] * (dot // 2)
    for s in slots:
        bits += sym_bits(s)
    return bits


class DscDecoder:
    """Decoder DSC: cerca la fasatura nel flusso di bit (10 fasi x 2 polarita'), poi interpreta la chiamata."""

    def __init__(self, fs, reverse=False):
        self.fb = FskBits(fs, 100.0, 170.0, reverse)
        self.bits = []
        self.since = 0
        self.found = 0.0                    # istante (in campioni elaborati /100 baud) dell'ultimo aggancio di fasatura
        self.seen = 0
        self.calls = 0
        self.q = 0.0
        self.stats = DigiStats("DSC", 100.0)
        self.last = None
        self.pending_since = 0

    def label(self):
        return "DSC"

    def evidence(self):
        return 30 if self.calls or self.pending_since else 0

    def is_locked(self):
        return True

    def feed(self, bb):
        new = self.fb.feed(bb)
        if not new:
            return ""
        self.bits.extend(new)
        self.since += len(new)
        out = ""
        if len(self.bits) >= 300 and self.since >= 40:
            self.since = 0
            out = self._scan()
        if len(self.bits) > 7000:
            del self.bits[:len(self.bits) - 5000]
        return out

    def diag(self):
        """Riga di stato per il Log: quanti bit, quanti simboli a 10 bit sono validi (con rumore ~12%, con un segnale DSC ~100%)."""
        n = len(self.bits)
        if n < 100:
            return f"{n} bit"
        B = np.array(self.bits[-1500:], np.int8)
        best = (0.0, False, 0)
        for inv in (False, True):
            for a in range(10):
                S = self._symbols(B, inv, a)
                if len(S):
                    best = max(best, (float((S >= 0).mean()), inv, a))
        return f"{n} bit, simboli validi {best[0] * 100:.0f}% ({'inv' if best[1] else 'dir'}, fase {best[2]}), chiamate {self.calls}"

    # ------------------------------------------------------------------ ricerca e decodifica
    @staticmethod
    def _symbols(B, inv, a):
        n = (len(B) - a) // 10
        if n < 1:
            return np.zeros(0, np.int64)
        M = B[a:a + 10 * n].reshape(n, 10).astype(np.int64)
        if inv:
            M = 1 - M
        info = M[:, :7] @ W7
        zeros = 7 - M[:, :7].sum(axis=1)
        chk = M[:, 7] * 4 + M[:, 8] * 2 + M[:, 9]
        return np.where(zeros == chk, info, -1)

    @staticmethod
    def _phasing(S):
        """Trova la posizione s0 del primo carattere DX della fasatura; None se non c'e' evidenza sufficiente."""
        votes = {}
        for m in range(len(S)):
            v = S[m]
            if 104 <= v <= 111:
                s0 = m - 1 - 2 * (111 - v)
                if s0 >= 0:
                    votes[s0] = votes.get(s0, 0) + 1
        best = None
        for s0, rx in votes.items():
            dx = sum(1 for i in range(6) if s0 + 2 * i < len(S) and S[s0 + 2 * i] == 125)
            if rx >= 2 and dx >= 2 and rx + dx >= 6 and (best is None or rx + dx > best[0]):
                best = (rx + dx, s0)
        return None if best is None else best[1]

    def _scan(self):
        B = np.array(self.bits, np.int8)
        best = None
        for inv in (False, True):
            for a in range(10):
                S = self._symbols(B, inv, a)
                if len(S) < 40:
                    continue
                s0 = self._phasing(S)
                if s0 is None:
                    continue
                r = self._parse(S, s0)
                if r is None:
                    continue
                if best is None or r[0] > best[0]:
                    best = (r[0], r, inv, a, s0, len(S))
        if best is None:
            return ""
        done, r, inv, a, s0, nS = best
        if not self.pending_since:
            self.pending_since = 1
        if r[1] is None:                     # chiamata ancora incompleta: si aspettano altri bit (max ~30 s)
            if len(self.bits) > 3500:
                self.bits = self.bits[-500:]
                self.pending_since = 0
            return ""
        text, ok, nvalid, nsym, endsym = r[1]
        key = (text, endsym)
        self.bits = self.bits[a + 10 * (s0 + 12 + 2 * endsym + 6):]       # il resto (se c'e') e' un'altra chiamata
        self.pending_since = 0
        self.calls += 1
        self.q = nvalid / max(1, nsym)
        self.stats.q = self.q
        self.stats.letters += len(text)
        return text + "\n"

    def _parse(self, S, s0):
        """-> (peso, None) se incompleta oppure (peso, (testo, ecc_ok, simboli_validi, simboli, indice_fine))."""
        base = s0 + 12
        nS = len(S)
        nd = (nS - base) // 2

        def d(j):
            s = base + 2 * j
            if s >= nS:
                return None
            v = int(S[s])
            if v >= 0:
                return v
            if s + 5 < nS and S[s + 5] >= 0:
                return int(S[s + 5])
            return -1 if s + 5 < nS else None

        if nd < 4:
            return (0, None)
        fs = d(0) if d(0) not in (None, -1) else d(1)
        if fs not in FORMATS:
            return (1, None) if fs is None else None
        i = 2
        fields = []

        def take(n):
            nonlocal i
            vals = []
            for _ in range(n):
                v = d(i)
                if v is None:
                    return None
                vals.append(v)
                i += 1
            return vals

        parts = {}
        if fs == 112:
            plan = (("self", 5), ("nature", 1), ("pos", 5), ("utc", 2), ("sub", 1))
        elif fs in (102, 114, 120, 123):
            plan = (("addr", 5), ("cat", 1), ("self", 5), ("tc", 2))
        else:
            plan = (("cat", 1), ("self", 5), ("tc", 2))
        for name, n in plan:
            v = take(n)
            if v is None:
                return (2 + i, None)
            parts[name] = v
        # estensione fino all'EOS (ripetuto tre volte nelle posizioni DX)
        ext = []
        eos_at = None
        while True:
            v = d(i)
            if v is None:
                return (2 + i, None)
            if v in EOS and d(i + 1) in (v, None) and (d(i + 2) in (v, None)):
                if d(i + 1) is None or d(i + 2) is None:
                    return (2 + i, None)
                eos_at = i
                break
            if len(ext) > 40:
                return None
            ext.append(v)
            i += 1
        ecc = d(eos_at + 3)
        if ecc is None:
            return (2 + eos_at, None)
        chars = [fs] + [d(k) for k in range(2, eos_at + 1)]
        ok = all(c is not None and c >= 0 for c in chars) and ecc >= 0
        x = 0
        if ok:
            for c in chars:
                x ^= c
        ecc_ok = ok and x == ecc
        total = eos_at + 4
        valid = sum(1 for k in range(total) if d(k) not in (None, -1))
        if valid < 0.8 * total:
            return None
        return (total, (self._format(fs, parts, ext, d(eos_at), ecc_ok), ecc_ok, valid, total, eos_at + 3))

    @staticmethod
    def _mmsi(v):
        if any(c < 0 or c > 99 for c in v):
            return "?"
        return "".join(f"{c:02d}" for c in v)[:9]

    @staticmethod
    def _pos(v):
        if any(c < 0 or c > 99 for c in v):
            return "?"
        s = "".join(f"{c:02d}" for c in v)
        if s == "9" * 10:
            return "NON DISPONIBILE"
        q = int(s[0])
        ns = "N" if q in (0, 1) else "S"
        ew = "E" if q in (0, 2) else "W"
        return f"{s[1:3]} {s[3:5]}'{ns} {s[5:8]} {s[8:10]}'{ew}"

    @classmethod
    def _format(cls, fs, p, ext, eos, ecc_ok):
        out = [f"DSC {FORMATS[fs]}"]
        if "addr" in p:
            out.append("A " + (cls._mmsi(p["addr"]) if fs != 102 else "".join(f"{c:02d}" for c in p["addr"])))
        if "cat" in p:
            out.append("CAT " + CATEGORY.get(p["cat"][0], str(p["cat"][0])))
        out.append("DA " + cls._mmsi(p["self"]))
        if "nature" in p:
            out.append("NATURA " + NATURE.get(p["nature"][0], str(p["nature"][0])))
            out.append("POS " + cls._pos(p["pos"]))
            u = p["utc"]
            out.append("UTC " + (f"{u[0]:02d}:{u[1]:02d}" if u[0] < 25 and u[1] < 60 else "N/D"))
        if "tc" in p:
            out.append("TC " + " ".join(TELECMD.get(c, str(c)) for c in p["tc"]))
        if ext:
            out.append("EXT " + " ".join(str(c) for c in ext))
        if EOS.get(eos):
            out.append(EOS[eos])
        out.append("ECC OK" if ecc_ok else "ECC ERRATO")
        return "; ".join(out)
