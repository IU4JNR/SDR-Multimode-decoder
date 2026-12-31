"""Segnali orari in onde lunghe: DCF77 (77,5 kHz, Mainflingen) e MSF (60 kHz, Anthorn).

Il flusso IQ viene portato in banda base attorno alla portante (LfDownconverter, circa 1 kS/s), se ne calcola
l'inviluppo e TimeSigDecoder fa il resto: trova l'inizio del secondo ripiegando l'inviluppo su un secondo, misura
l'impulso di ogni secondo, trova il segnale di inizio minuto, assembla i 59 bit e li controlla (parita', intervalli,
data valida). Il tempo codificato descrive il minuto che INIZIA al successivo segnale di minuto.

DCF77: la portante scende al 15% per 100 ms (bit 0) o 200 ms (bit 1) a ogni secondo; manca l'impulso del secondo 59.
MSF:   la portante e' spenta per 100 ms a ogni secondo; i bit A (100-200 ms) e B (200-300 ms) la tengono spenta
       ancora se valgono 1; il minuto comincia con 500 ms di portante spenta.
"""
import calendar
import datetime
import math
import time

import numpy as np
from scipy.signal import lfilter

STATIONS = {"DCF77": 77.5, "MSF": 60.0}                 # kHz
OUT_RATE = 1000.0                                       # campioni al secondo dopo la discesa in banda base
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAYS_IT = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
NBIN = 100                                              # il secondo e' diviso in 100 intervalli da 10 ms


# ------------------------------------------------------------------------------------------ discesa in banda base
class _Box:
    """Decimazione a media mobile (boxcar) di un flusso complesso continuo."""

    def __init__(self, d):
        self.d = max(1, int(d))
        self.carry = np.zeros(0, np.complex64)

    def feed(self, x):
        if self.d == 1:
            return x
        if len(self.carry):
            x = np.concatenate([self.carry, x])
        m = (len(x) // self.d) * self.d
        self.carry = x[m:]
        if m == 0:
            return np.zeros(0, np.complex64)
        return x[:m].reshape(-1, self.d).mean(axis=1).astype(np.complex64)


def _split(r):
    """r = a*b con a e b il piu' vicini possibile (per due stadi di decimazione)."""
    a = int(math.sqrt(r))
    while a > 1 and r % a:
        a -= 1
    return a, r // a


class LfDownconverter:
    """Porta la portante (offset_hz rispetto al centro IQ) a 0 Hz e decima a circa OUT_RATE campioni al secondo."""

    def __init__(self, fs, offset_hz):
        self.fs = float(fs)
        self.offset = float(offset_hz)
        self.R = max(1, int(self.fs // OUT_RATE))
        self.fs_o = self.fs / self.R
        ra, rb = _split(self.R)
        self.stage = [_Box(ra), _Box(rb)]
        self.phase = 0.0

    def feed(self, x):
        n = len(x)
        if n == 0:
            return np.zeros(0, np.complex64)
        w = -2.0 * math.pi * self.offset / self.fs
        ph = self.phase + w * np.arange(n)
        self.phase = (self.phase + w * n) % (2.0 * math.pi)
        y = np.asarray(x, np.complex64) * np.exp(1j * ph).astype(np.complex64)
        for s in self.stage:
            y = s.feed(y)
        return y


# ------------------------------------------------------------------------------------------ codifica (prove) e lettura
def _bcd(v, weights):
    """Bit (nell'ordine dei pesi) che rappresentano v come somma dei pesi indicati (BCD)."""
    out = []
    for w in weights:
        out.append(1 if v >= w else 0)
        v -= w if v >= w else 0
    return out


def _asc(v, n):
    """Cifre binarie di v, bit meno significativo per primo (ordine DCF77)."""
    return [(v >> i) & 1 for i in range(n)]


def dcf77_bits(local, cest, leap=False, announce=False):
    """I 59 bit DCF77 (secondi 0-58) per il minuto che inizia all'ora locale 'local' (datetime naif)."""
    b = [0] * 59
    b[17], b[18] = (1, 0) if cest else (0, 1)
    b[16] = 1 if announce else 0
    b[19] = 1 if leap else 0
    b[20] = 1
    m = _asc(local.minute % 10, 4) + _asc(local.minute // 10, 3)
    b[21:28] = m
    b[28] = sum(m) % 2
    h = _asc(local.hour % 10, 4) + _asc(local.hour // 10, 2)
    b[29:35] = h
    b[35] = sum(h) % 2
    d = (_asc(local.day % 10, 4) + _asc(local.day // 10, 2) + _asc(local.isoweekday(), 3)
         + _asc(local.month % 10, 4) + _asc(local.month // 10, 1)
         + _asc((local.year % 100) % 10, 4) + _asc((local.year % 100) // 10, 4))
    b[36:58] = d
    b[58] = sum(d) % 2
    return b


def _num(bits, weights):
    if any(x is None for x in bits):
        return None
    return sum(w for x, w in zip(bits, weights) if x)


def parse_dcf77(bits):
    """bits: 59 valori 0/1/None (secondi 0-58). Ritorna (dict, None) oppure (None, motivo)."""
    if len(bits) < 59:
        return None, "frame incompleto"
    bits = list(bits[:59])
    chk = (0, 20, 17, 18)
    if any(bits[i] is None for i in chk):
        return None, "bit di servizio illeggibili"
    if bits[0] != 0:
        return None, "bit di inizio (s0) diverso da 0"
    if bits[20] != 1:
        return None, "bit s20 diverso da 1"
    if bits[17] == bits[18]:
        return None, "indicatori CET/CEST incoerenti"
    for name, lo, hi in (("minuto", 21, 28), ("ora", 29, 35), ("data", 36, 58)):
        seg = bits[lo:hi + 1]
        if any(x is None for x in seg):
            return None, f"bit mancanti ({name})"
        if sum(seg) % 2:
            return None, f"parita' errata ({name})"
    minute = _num(bits[21:28], (1, 2, 4, 8, 10, 20, 40))
    hour = _num(bits[29:35], (1, 2, 4, 8, 10, 20))
    day = _num(bits[36:42], (1, 2, 4, 8, 10, 20))
    wd = _num(bits[42:45], (1, 2, 4))
    month = _num(bits[45:50], (1, 2, 4, 8, 10))
    year = _num(bits[50:58], (1, 2, 4, 8, 10, 20, 40, 80))
    if not (minute < 60 and hour < 24 and 1 <= wd <= 7 and 1 <= month <= 12 and day >= 1):
        return None, "valori fuori intervallo"
    try:
        dt = datetime.datetime(2000 + year, month, day, hour, minute)
    except ValueError:
        return None, "data non valida"
    if dt.isoweekday() != wd:
        return None, "giorno della settimana incoerente con la data"
    cest = bool(bits[17])
    return dict(station="DCF77", local=dt, utc=dt - datetime.timedelta(hours=2 if cest else 1), dst=cest,
                dst_name="CEST" if cest else "CET", leap=bool(bits[19]), announce=bool(bits[16]), weekday=wd), None


def msf_bits(utc, bst=False, change=False):
    """(A, B): 60 bit ciascuno per il minuto che inizia all'istante UTC 'utc' (datetime naif); BST = ora legale UK."""
    A, B = [0] * 60, [0] * 60
    loc = utc + datetime.timedelta(hours=1 if bst else 0)
    yy = loc.year % 100
    A[17:25] = _bcd(yy // 10, (8, 4, 2, 1)) + _bcd(yy % 10, (8, 4, 2, 1))
    A[25:30] = _bcd(loc.month // 10, (1,)) + _bcd(loc.month % 10, (8, 4, 2, 1))
    A[30:36] = _bcd(loc.day // 10, (2, 1)) + _bcd(loc.day % 10, (8, 4, 2, 1))
    A[36:39] = _bcd(loc.isoweekday() % 7, (4, 2, 1))
    A[39:45] = _bcd(loc.hour // 10, (2, 1)) + _bcd(loc.hour % 10, (8, 4, 2, 1))
    A[45:52] = _bcd(loc.minute // 10, (4, 2, 1)) + _bcd(loc.minute % 10, (8, 4, 2, 1))
    A[52:60] = [0, 1, 1, 1, 1, 1, 1, 0]
    B[53] = 1 if change else 0
    B[58] = 1 if bst else 0
    for pos, (lo, hi) in ((54, (17, 24)), (55, (25, 35)), (56, (36, 38)), (57, (39, 51))):
        B[pos] = 0 if sum(A[lo:hi + 1]) % 2 else 1           # parita' dispari (il bit di parita' e' incluso)
    return A, B


def parse_msf(A, B):
    """A, B: 60 valori 0/1/None (secondi 0-59). Ritorna (dict, None) oppure (None, motivo)."""
    if len(A) < 60 or len(B) < 60:
        return None, "frame incompleto"
    if list(A[52:60]) != [0, 1, 1, 1, 1, 1, 1, 0]:
        return None, "marcatore di fine minuto (01111110) assente"
    for pos, (lo, hi), name in ((54, (17, 24), "anno"), (55, (25, 35), "data"), (56, (36, 38), "giorno"), (57, (39, 51), "ora")):
        seg = list(A[lo:hi + 1]) + [B[pos]]
        if any(x is None for x in seg):
            return None, f"bit mancanti ({name})"
        if sum(seg) % 2 == 0:
            return None, f"parita' errata ({name})"
    yy = _num(A[17:25], (80, 40, 20, 10, 8, 4, 2, 1))
    month = _num(A[25:30], (10, 8, 4, 2, 1))
    day = _num(A[30:36], (20, 10, 8, 4, 2, 1))
    wd = _num(A[36:39], (4, 2, 1))
    hour = _num(A[39:45], (20, 10, 8, 4, 2, 1))
    minute = _num(A[45:52], (40, 20, 10, 8, 4, 2, 1))
    if B[58] is None:
        return None, "indicatore BST illeggibile"
    if not (yy < 100 and 1 <= month <= 12 and day >= 1 and wd < 7 and hour < 24 and minute < 60):
        return None, "valori fuori intervallo"
    try:
        loc = datetime.datetime(2000 + yy, month, day, hour, minute)
    except ValueError:
        return None, "data non valida"
    if loc.isoweekday() % 7 != wd:
        return None, "giorno della settimana incoerente con la data"
    bst = bool(B[58])
    return dict(station="MSF", local=loc, utc=loc - datetime.timedelta(hours=1 if bst else 0), dst=bst,
                dst_name="BST" if bst else "GMT", leap=False, announce=bool(B[53]), weekday=wd if wd else 7), None


# ------------------------------------------------------------------------------------------ decodificatore
class TimeSigDecoder:
    """Decodifica un segnale orario dal flusso complesso a bassa velocita' (uscita di LfDownconverter).

    on_event(dict) riceve lo stato circa una volta al secondo (chiavi in status()) e, a ogni minuto decodificato,
    la stessa struttura con 'decoded' valorizzato."""

    def __init__(self, kind, fs_o, on_event=None):
        assert kind in STATIONS
        self.kind, self.fs_o = kind, float(fs_o)
        self.on_event = on_event or (lambda d: None)
        self._ntap = max(2, int(round(0.008 * self.fs_o)))
        self._taps = np.ones(self._ntap) / self._ntap
        self._zi = None
        self.reset()

    def reset(self):
        self.buf = np.zeros(0, np.float32)
        self.buf0 = 0                                   # indice globale del primo campione in buf
        self.nsamp = 0
        self.fold = np.zeros(NBIN)
        self.cnt = np.zeros(NBIN)
        self.high = None                                # livello della portante piena (media mobile)
        self.p0 = None                                  # istante (s) dell'inizio nominale del secondo, modulo 1
        self.next_k = None
        self.k = None                                   # secondo corrente nel minuto (None: marcatore non ancora trovato)
        self.bits = None
        self.bitsB = None
        self.contrast = 0.0
        self.good = 0                                   # secondi con impulso valido (media mobile 0-1)
        self.last = None                                # ultimo minuto decodificato
        self.valid_run = 0
        self.minutes_ok = 0
        self.minutes_bad = 0
        self.last_error = ""
        self.wallmap = []                               # [(campione, istante reale)] per stimare lo scarto dal PC
        self.pending = None
        self._since_lock = 0
        self._relock = 0

    # ---------------------------------------------------------------- ingresso
    def feed(self, x, wall_end=None):
        if len(x) == 0:
            return
        x = np.asarray(x, np.complex64)
        if self._zi is None:
            self._zi = np.zeros(self._ntap - 1, np.complex64)
        y, self._zi = lfilter(self._taps, [1.0], x, zi=self._zi)       # media mobile complessiva: banda di circa 55 Hz attorno alla portante
        env = np.abs(y).astype(np.float32)
        n0 = self.nsamp
        self.nsamp += len(env)
        if wall_end is not None:
            self.wallmap.append((self.nsamp, float(wall_end)))
            del self.wallmap[:-40]
        if self.high is None:
            self.high = float(np.percentile(env, 90)) + 1e-9
        else:
            self.high = 0.98 * self.high + 0.02 * float(np.percentile(env, 90)) + 1e-12
        # ripiegamento su un secondo (normalizzato)
        idx = ((np.arange(n0, n0 + len(env)) / self.fs_o) % 1.0 * NBIN).astype(int) % NBIN
        self.fold += np.bincount(idx, weights=env / self.high, minlength=NBIN)
        self.cnt += np.bincount(idx, minlength=NBIN)
        self.buf = np.concatenate([self.buf, env])
        self._process()

    def _wall(self, n):
        """Istante reale (s) del campione n, stimato dall'ultimo blocco ricevuto."""
        if not self.wallmap:
            return None
        nn, w = self.wallmap[-1]
        return w - (nn - n) / self.fs_o

    # ---------------------------------------------------------------- fase del secondo
    def _phase(self):
        """Inizio dell'impulso nel secondo (s, risoluzione 10 ms) e contrasto, dal profilo ripiegato."""
        if self.cnt.min() < 4:
            return None, 0.0
        f = self.fold / np.maximum(self.cnt, 1)
        W = 6
        ext = np.concatenate([f, f[:W]])
        win = np.convolve(ext, np.ones(W) / W, mode="valid")[:NBIN]
        b = int(np.argmin(win))
        low = float(win[b])
        hi = float(np.percentile(f, 80)) + 1e-12
        contrast = 1.0 - low / hi
        mid = 0.5 * (low + hi)
        s = b
        for _ in range(NBIN):
            if f[(s - 1) % NBIN] < mid:
                s = (s - 1) % NBIN
            else:
                break
        return s / NBIN, contrast

    # ---------------------------------------------------------------- elaborazione dei secondi
    def _process(self):
        fs = self.fs_o
        secs_done = int(self.nsamp / fs)
        if self.p0 is None:
            if self.nsamp < 12 * fs:
                return
            p, c = self._phase()
            self.contrast = c
            if p is None or c < 0.35:
                self._status_event(False)
                self._trim(int(self.nsamp - 3 * fs))
                self._since_lock += 1
                return
            self.p0 = p - 0.05                          # la finestra di analisi parte 50 ms prima dell'impulso
            self.next_k = int(math.ceil(self.buf0 / fs - self.p0))
            self._since_lock = 0
        while True:
            t0 = self.p0 + self.next_k
            i0 = int(round(t0 * fs)) - self.buf0
            i1 = i0 + int(round(1.0 * fs)) + int(0.4 * fs)      # un secondo piu' 400 ms (finestre A/B di MSF)
            if i0 < 0:
                self.next_k += 1
                continue
            if i1 > len(self.buf):
                break
            self._second(self.next_k, self.buf[i0:i1], int(round(t0 * fs)))
            self.next_k += 1
            if self.next_k % 10 == 0:
                self._refine()
        self._trim(int(round((self.p0 + self.next_k) * fs)) - int(0.2 * fs))

    def _trim(self, glob):
        cut = max(0, min(glob - self.buf0, len(self.buf)))
        if cut:
            self.buf = self.buf[cut:]
            self.buf0 += cut

    def _refine(self):
        self.fold *= 0.97
        self.cnt *= 0.97
        p, c = self._phase()
        if p is None:
            return
        self.contrast = 0.7 * self.contrast + 0.3 * c
        nominal = (self.p0 + 0.05) % 1.0
        d = (p - nominal + 0.5) % 1.0 - 0.5
        if abs(d) > 0.2 and c > 0.35:
            self._relock += 1
            if self._relock >= 3:                       # la fase e' cambiata davvero: si riparte
                self.p0, self.next_k, self.k = None, None, None
                self._relock = 0
                self.fold[:] = 0
                self.cnt[:] = 0
                return
        else:
            self._relock = 0
            if abs(d) > 0.01:
                self.p0 += max(-0.02, min(0.02, d * 0.5))
        if c < 0.2:
            self.good *= 0.9

    # ---------------------------------------------------------------- un secondo
    def _lowmask(self, seg, thr):
        return seg < thr

    def _second(self, k, seg, i0_glob):
        fs = self.fs_o
        # livello della portante piena: mediana nella parte finale del secondo (nessuna modulazione dopo 600 ms)
        tail = seg[int(0.6 * fs):int(1.0 * fs)]
        hi = float(np.median(tail)) if len(tail) else self.high
        self.high = 0.9 * self.high + 0.1 * hi if self.high else hi
        thr = 0.5 * max(self.high, 1e-9)
        low = seg < thr
        # inizio dell'impulso: primo campione basso entro 160 ms dall'inizio della finestra (50 ms di anticipo)
        first = np.flatnonzero(low[:int(0.16 * fs)])
        if len(first) == 0:
            pulse_start, dur = None, 0.0
        else:
            pulse_start = int(first[0])
            rel = low[pulse_start:int(0.9 * fs)]
            end = np.flatnonzero(~rel)
            dur = (end[0] if len(end) else len(rel)) / fs
        self.good = 0.9 * self.good + 0.1 * (1.0 if pulse_start is not None else 0.0)
        wall = None
        if pulse_start is not None:
            wall = self._wall(i0_glob + pulse_start)
        if self.kind == "DCF77":
            self._dcf_second(pulse_start, dur, wall)
        else:
            self._msf_second(seg, pulse_start, dur, thr, wall)
        self._status_event(True)

    def _dcf_second(self, pulse_start, dur, wall):
        if pulse_start is None:                          # nessun impulso: il secondo 59 (segnale di minuto)
            self.pending = None
            if self.k == 59:                             # atteso: il frame 0-58 e' completo
                self._finish_frame()
            elif self.k is not None:
                self._lost("segnale di minuto fuori posto")
            self.k = 0
            self.bits = [None] * 59
            return "mark"
        if dur >= 0.15:
            bit = 1
        elif dur >= 0.05:
            bit = 0
        else:
            bit = None
        if self.k is not None:
            if self.k == 0 and self.pending is not None:
                self.pending["wall"] = wall              # inizio del secondo 0 del minuto descritto
                self._emit_decoded(self.pending)
                self.pending = None
            if self.k < 59:
                self.bits[self.k] = bit
            self.k += 1
            if self.k > 59:
                self._lost("segnale di minuto non trovato")
        return bit

    def _msf_second(self, seg, pulse_start, dur, thr, wall):
        fs = self.fs_o
        if pulse_start is None:
            if self.k is not None and self.k <= 59:
                self.bits[self.k] = None
                self.bitsB[self.k] = None
                self.k += 1
                if self.k > 60:
                    self._lost("segnale di minuto non trovato")
            return None
        if dur >= 0.4:                                   # 500 ms di portante spenta: inizio del minuto
            if self.k == 60:
                self._finish_frame(wall)
            elif self.k is not None:
                self._lost("segnale di minuto fuori posto")
            self.k = 1
            self.bits = [None] * 60
            self.bitsB = [None] * 60
            self.bits[0], self.bitsB[0] = 0, 0
            return "mark"
        if self.k is None:
            return None
        def lvl(a, b):
            s = seg[pulse_start + int(a * fs):pulse_start + int(b * fs)]
            return float(np.mean(s)) if len(s) else None
        la, lb = lvl(0.12, 0.18), lvl(0.22, 0.28)
        A = None if la is None else (1 if la < thr else 0)
        B = None if lb is None else (1 if lb < thr else 0)
        if self.k < 60:
            self.bits[self.k], self.bitsB[self.k] = A, B
        self.k += 1
        if self.k > 60:
            self._lost("segnale di minuto non trovato")
        return A

    def _lost(self, why):
        self.k = None
        self.bits = None
        self.bitsB = None
        self.last_error = why

    # ---------------------------------------------------------------- frame completo
    def _finish_frame(self, wall=None):
        if self.kind == "DCF77":
            res, err = parse_dcf77(self.bits)
        else:
            res, err = parse_msf(self.bits, self.bitsB)
        if res is None:
            self.minutes_bad += 1
            self.valid_run = 0
            self.last_error = err
            self.on_event(dict(self.status(), event="bad", error=err))
            return
        prev = self.last
        res["consecutive"] = bool(prev and 0 < (res["utc"] - prev["utc"]).total_seconds() <= 60.5)
        self.valid_run = self.valid_run + 1 if (res["consecutive"] or self.valid_run == 0) else 1
        self.minutes_ok += 1
        res["valid_run"] = self.valid_run
        self.last = res
        self.last_error = ""
        if self.kind == "DCF77":
            self.pending = res                           # il riferimento e' l'impulso del secondo 0, che arriva dopo
        else:
            res["wall"] = wall
            self._emit_decoded(res)

    def _emit_decoded(self, res):
        off = None
        if res.get("wall") is not None:
            utc = calendar.timegm(res["utc"].timetuple())
            off = res["wall"] - utc                      # >0: l'orologio del PC (comprensivo della latenza dei flussi) e' avanti
        res["offset"] = off
        self.on_event(dict(self.status(), event="decoded", decoded=res))

    # ---------------------------------------------------------------- stato
    def state(self):
        if self.p0 is None:
            return "searching"
        if self.good < 0.5:
            return "weak"
        if self.valid_run >= 2:
            return "synced"
        if self.last is not None and self.valid_run >= 1:
            return "decoded"
        if self.k is None:
            return "locked"
        return "receiving"

    def status(self):
        d = dict(kind="TIME", station=self.kind, state=self.state(), second=self.k, contrast=round(self.contrast, 2),
                 level=round(20 * math.log10(max(self.high or 1e-9, 1e-9)), 1), good=round(self.good, 2),
                 minutes_ok=self.minutes_ok, minutes_bad=self.minutes_bad, valid_run=self.valid_run,
                 error=self.last_error, last=self.last)
        if self.bits is not None:
            d["bits"] = list(self.bits)
        if self.kind == "MSF" and self.bitsB is not None:
            d["bitsB"] = list(self.bitsB)
        return d

    def _status_event(self, ok):
        sec = int(self.nsamp / self.fs_o)
        if sec == getattr(self, "_tick", None):
            return
        self._tick = sec
        self.on_event(dict(self.status(), event="tick"))
