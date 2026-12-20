"""Decodifica RTTY (45.45/50/75/100 baud, autoselezione o manuale) e PSK31/PSK63.

Ogni canale digitale viene portato in banda base con un convertitore digitale (Ddc: mixer + media +
decimazione a ~2 kHz), poi passa ai decoder. Tutto in numpy, senza dipendenze extra.
"""
import numpy as np

BB_RATE_TARGET = 8000.0

# ----------------------------------------------------------------------------------- Ddc


class Ddc:
    """Porta un canale in banda base complessa a ~2000 Hz. Flusso continuo di blocchi consecutivi."""

    def __init__(self, fs):
        self.fs = float(fs)
        self.d1 = max(1, int(round(self.fs / BB_RATE_TARGET)))
        self.fs1 = self.fs / self.d1
        self.d2 = 4
        self.fs2 = self.fs1 / self.d2
        n = 101
        fc = 0.42 * self.fs2 / self.fs1               # taglio ~0.42*fs2: banda utile +-840 Hz a 2 kHz
        k = np.arange(n) - (n - 1) / 2
        h = np.sinc(2 * fc * k) * np.hamming(n)
        self.h = (h / h.sum()).astype(np.float64)
        self.phase = 0.0
        self.carry = np.zeros(0, np.complex64)      # campioni non ancora multipli di d1
        self.tail = np.zeros(n - 1, np.complex64)
        self.pos = 0

    def feed(self, x, freq_off):
        """x: IQ nuovi (complessi) alla frequenza fs; freq_off: frequenza del canale rispetto al centro (Hz)."""
        n = len(x)
        w = -2 * np.pi * freq_off / self.fs
        ph = self.phase + w * np.arange(n)
        self.phase = float((self.phase + w * n) % (2 * np.pi))
        y = x * np.exp(1j * ph).astype(np.complex64)
        if len(self.carry):
            y = np.concatenate([self.carry, y])
        m = (len(y) // self.d1) * self.d1
        self.carry = y[m:]
        if m == 0:
            return np.zeros(0, np.complex64)
        s1 = y[:m].reshape(-1, self.d1).mean(axis=1)
        z = np.concatenate([self.tail, s1])
        self.tail = z[-(len(self.h) - 1):]
        yf = np.convolve(z, self.h, mode="valid")           # lunghezza = len(s1)
        start = (self.d2 - self.pos % self.d2) % self.d2
        self.pos += len(yf)
        return yf[start::self.d2].astype(np.complex64)


# ----------------------------------------------------------------------------------- statistiche


class DigiStats:
    """Interfaccia compatibile con KeyDecoder per il resto del programma (qualita', velocita')."""

    def __init__(self, label, rate):
        self.label = label
        self.rate = rate            # baud
        self.letters = 0
        self.valid = 1.0            # (non usato per i modi digitali: il testo non viene filtrato)
        self.short = 0.0
        self.q = 0.0                # qualita' 0..1 (aggiornata dal decoder)

    @property
    def wpm(self):
        return self.rate

    @property
    def good(self):
        return self.q

    @property
    def quality(self):
        return max(0.0, min(1.0, self.q))


# ----------------------------------------------------------------------------------- Baudot

LTRS = ["\0", "E", "\n", "A", " ", "S", "I", "U", "\r", "D", "R", "J", "N", "F", "C", "K",
        "T", "Z", "L", "W", "H", "Y", "P", "Q", "O", "B", "G", "\x01", "M", "X", "V", "\x02"]
FIGS = ["\0", "3", "\n", "-", " ", "'", "8", "7", "\r", "$", "4", "'", ",", "!", ":", "(",
        "5", '"', ")", "2", "#", "6", "0", "1", "9", "?", "&", "\x01", ".", "/", ";", "\x02"]
CODE_FIGS, CODE_LTRS = 27, 31


class BaudotDecoder:
    def __init__(self, usos=True):
        self.figs = False
        self.usos = usos

    def feed(self, code):
        if code == CODE_FIGS:
            self.figs = True
            return ""
        if code == CODE_LTRS:
            self.figs = False
            return ""
        c = (FIGS if self.figs else LTRS)[code]
        if code == 4 and self.usos:
            self.figs = False
        if c in ("\0", "\x01", "\x02"):
            return ""
        if c == "\r":
            return ""
        if c == "\n":
            return " "
        return c


def plausible(c):
    return c.isalnum() or c in " .,/?-+=:;'()@!\"#$&"


# ----------------------------------------------------------------------------------- RTTY

RTTY_BAUDS = {"45.45": 45.45, "50": 50.0, "75": 75.0, "100": 100.0}
RTTY_SHIFT = 170.0
RTTY_SHIFTS = (170.0, 425.0, 450.0, 850.0)     # shift usati in pratica (450 Hz: stazioni meteo come DDK9); 200 Hz e' PACTOR


class _RttyOne:
    """Decoder RTTY asincrono 5N1 per un baud rate, su banda base centrata a meta' tra i due toni."""

    def __init__(self, fs, baud, reverse, shift=RTTY_SHIFT):
        self.fs, self.baud = float(fs), float(baud)
        self.Tb = fs / baud
        self.L = max(4, int(round(self.Tb)))
        self.Ls = max(8, int(round(self.Tb / 2.5)))
        self.reverse = reverse
        self.flo, self.fhi = -shift / 2, shift / 2     # frequenze dei due toni in banda base (Hz)
        self.ph_m = self.ph_s = 0.0
        self.n = 0                              # indice globale del primo campione del buffer
        self.d_full = np.zeros(0)
        self.d_short = np.zeros(0)
        self.p = 0.0                             # puntatore di ricerca (indice globale)
        self.ok = 0
        self.bad = 0
        self.q = 0.0
        self.bd = BaudotDecoder()
        self.text = ""                          # testo decodificato (finche' non e' selezionato)
        self.chars = 0
        self.jn = 0
        self.jit = 0.25                         # scarto medio dei fronti dai multipli interi di Tb (basso = baud giusto)

    def _mean(self, sig, tail, L):
        z = np.concatenate([tail, sig])
        c = np.cumsum(np.concatenate([[0], z]))
        out = (c[L:] - c[:-L]) / L
        return out[-len(sig):], z[-(L - 1):] if L > 1 else z[:0]

    def feed(self, bb, t0_index):
        """bb: banda base (complessa) a fs; t0_index: indice globale del primo campione."""
        n = len(bb)
        if n == 0:
            return ""
        idx = t0_index + np.arange(n)
        # toni misurati dall'AFC fine (flo basso, fhi alto); reverse inverte i ruoli di mark e space
        fm, fs_ = (self.fhi, self.flo) if self.reverse else (self.flo, self.fhi)
        # oscillatori a fase continua: l'AFC puo' cambiare i toni senza salti di fase che spezzerebbero le medie
        k = np.arange(1, n + 1)
        phm = self.ph_m - 2 * np.pi * fm * k / self.fs
        phs = self.ph_s - 2 * np.pi * fs_ * k / self.fs
        self.ph_m, self.ph_s = float(phm[-1] % (2 * np.pi)), float(phs[-1] % (2 * np.pi))
        mm = bb * np.exp(1j * phm).astype(np.complex64)
        ss = bb * np.exp(1j * phs).astype(np.complex64)
        # medie mobili: una lunga (un bit) per la decisione, una corta per il fronte di partenza
        out = {}
        for key, L in (("f", self.L), ("s", self.Ls)):
            if key == "f":
                em, self.tm_f = self._mean(mm, getattr(self, "tm_f", np.zeros(L - 1, np.complex64)), L)
                es, self.ts_f = self._mean(ss, getattr(self, "ts_f", np.zeros(L - 1, np.complex64)), L)
            else:
                em, self.tm_s = self._mean(mm, getattr(self, "tm_s", np.zeros(L - 1, np.complex64)), L)
                es, self.ts_s = self._mean(ss, getattr(self, "ts_s", np.zeros(L - 1, np.complex64)), L)
            pm, ps = (em.real ** 2 + em.imag ** 2), (es.real ** 2 + es.imag ** 2)
            out[key] = (pm - ps) / (pm + ps + 1e-12)
        self.d_full = np.concatenate([self.d_full, out["f"]])
        self.d_short = np.concatenate([self.d_short, out["s"]])
        return self._scan()

    def _scan(self):
        Tb = self.Tb
        text = ""
        base = self.n
        end = base + len(self.d_full)
        if self.p < base:
            self.p = base
        need = int(8.2 * Tb) + self.L
        ds = self.d_short
        while True:
            lo = int(self.p - base)
            hi = len(ds) - need
            if hi <= lo + 2:
                break
            seg = ds[lo:hi]
            cross = np.where((seg[1:] < 0) & (seg[:-1] >= 0))[0] + 1
            if len(cross) == 0:
                self.p = base + hi
                break
            found = False
            for c in cross:
                gi = lo + int(c)                                      # indice locale del fronte
                a = max(0, gi - int(0.7 * Tb))
                if gi - a < int(0.5 * Tb) or ds[a:gi].mean() < 0.3:      # prima ci vuole il riposo (mark)
                    continue
                t0 = gi - self.Ls / 2.0                              # inizio del bit di start
                v = []
                for k in range(7):
                    cen = t0 + (k + 0.5) * Tb + (0.25 * Tb if k == 6 else 0.0)
                    j = int(round(cen + self.L / 2.0))
                    v.append(self.d_full[j] if 0 <= j < len(self.d_full) else 0.0)
                if v[0] < -0.1 and v[6] > 0.1:
                    code = 0
                    for k in range(5):
                        if v[1 + k] > 0:
                            code |= 1 << k
                    self.ok += 1
                    a0, a1 = int(t0), int(t0 + 6.5 * Tb)
                    sg = ds[a0:a1]
                    xs = np.where((sg[1:] < 0) != (sg[:-1] < 0))[0] + 1
                    if len(xs):
                        x = (xs + a0 - self.Ls / 2.0 - t0) / Tb
                        res = float(np.mean(np.abs(x - np.round(x))))
                        self.jit = res if self.jn == 0 else 0.9 * self.jit + 0.1 * res
                        self.jn += 1
                    self.q = 0.97 * self.q + 0.03 * 1.0
                    ch = self.bd.feed(code)
                    if ch:
                        text += ch
                        self.chars += 1
                    self.p = base + t0 + 6.9 * Tb
                else:
                    self.bad += 1
                    self.q = 0.97 * self.q + 0.03 * 0.0
                    self.p = base + gi + 0.5 * Tb
                found = True
                break
            if not found:
                self.p = base + hi
                break
        # scarta il buffer vecchio
        keep_from = int(min(self.p, end) - base - 2 * Tb)
        if keep_from > 4000:
            self.d_full = self.d_full[keep_from:]
            self.d_short = self.d_short[keep_from:]
            self.n += keep_from
        return text


class RttyDecoder:
    """RTTY con baud fisso oppure autoselezione tra 45.45/50/75/100 baud.

    La polarita' (quale tono e' mark) e' automatica: ogni baud viene provato con i due versi e vince quello
    che da' framing corretto (i trasmettitori in USB e in LSB invertono i due toni). Con reverse=True la
    polarita' e' invece forzata invertita."""

    def __init__(self, fs, baud="auto", reverse=False, shift=RTTY_SHIFT):
        self.fs = fs
        self.reverse = reverse
        self.shift = float(shift)
        names = list(RTTY_BAUDS) if baud == "auto" else [baud if baud in RTTY_BAUDS else "45.45"]
        pols = (True,) if reverse else (False, True)
        self.dec = {(nm, r): _RttyOne(fs, RTTY_BAUDS[nm], r, self.shift) for nm in names for r in pols}
        self.auto = baud == "auto"
        self.locked = None                      # baud scelto (nome)
        self.pol = None                         # polarita' scelta (True = invertita)
        if len(self.dec) == 1:                  # un solo candidato (baud fisso e polarita' forzata): nessuna scelta
            (self.locked, self.pol), = self.dec
        self.stats = DigiStats("RTTY", RTTY_BAUDS[names[0]] if not self.auto else 0)
        self.index = 0
        self.pending = {k: "" for k in self.dec}
        self.age = 0
        # AFC fine: misura i due toni nella banda base (risoluzione ~1 Hz) e li insegue
        self.flo, self.fhi = -self.shift / 2, self.shift / 2
        self.shift_fixed = False                # lo shift viene provato per i primi secondi e poi fissato
        self._shift_ema, self._shift_n = {}, 0
        self.tracking = False                   # True quando i due toni sono stati misurati almeno una volta
        self.last_conf = -10 ** 9               # indice del campione dell'ultima misura sicura
        self._buf = np.zeros(0, np.complex64)
        self._psd = None
        self._since = 0
        self._win = np.hanning(2048).astype(np.float32)
        # oscilloscopio (croce XY): inviluppi dei filtri mark e space, ultimi SC_N punti
        self.SC_N = 480
        self._sc_m = np.zeros(0, np.float32)
        self._sc_s = np.zeros(0, np.float32)
        self._sc_ph = [0.0, 0.0]
        self._sc_tail = [None, None]

    # ------------------------------------------------------------------ oscilloscopio
    def _scope_feed(self, bb):
        """Inviluppo dei filtri adattati ai due toni (mark = X, space = Y) con frequenze e polarita' correnti."""
        n = len(bb)
        if n == 0:
            return
        rev = self.pol if self.pol is not None else self.reverse
        fm, fs_ = (self.fhi, self.flo) if rev else (self.flo, self.fhi)
        L = max(4, int(self.fs / 90.0))                     # circa 11 ms: meno di meta' bit a 45 baud
        step = max(1, int(self.fs / 800.0))
        k = np.arange(1, n + 1)
        outs = []
        for i, f in enumerate((fm, fs_)):
            ph = self._sc_ph[i] - 2 * np.pi * f * k / self.fs
            self._sc_ph[i] = float(ph[-1] % (2 * np.pi))
            z = bb * np.exp(1j * ph).astype(np.complex64)
            tail = self._sc_tail[i] if self._sc_tail[i] is not None else np.zeros(L - 1, np.complex64)
            zz = np.concatenate([tail, z])
            self._sc_tail[i] = zz[-(L - 1):]
            c = np.cumsum(np.concatenate([[0], zz]))
            e = np.abs((c[L:] - c[:-L]) / L)[-n:]
            outs.append(e[::step].astype(np.float32))
        m = min(len(outs[0]), len(outs[1]))
        self._sc_m = np.concatenate([self._sc_m, outs[0][:m]])[-self.SC_N:]
        self._sc_s = np.concatenate([self._sc_s, outs[1][:m]])[-self.SC_N:]

    def scope(self):
        """Dati per l'oscilloscopio di sintonia: inviluppi mark/space, toni misurati, scostamento e spettro dei toni."""
        spec = None
        if len(self._buf) >= 2048:
            p = np.abs(np.fft.fftshift(np.fft.fft(self._buf[-2048:] * self._win))) ** 2
            df = self.fs / 2048.0
            half = int((1.6 * self.shift + 120.0) / df)
            sl = p[1024 - half:1024 + half + 1]
            spec = dict(db=(10 * np.log10(sl + 1e-12)).astype(np.float32), df=df, f0=-half * df)
        return dict(m=self._sc_m.copy(), s=self._sc_s.copy(), flo=self.flo, fhi=self.fhi, shift=self.shift,
                    off=self.fine_offset(), tracking=self.tracking, spec=spec,
                    baud=self.locked, pol=self.pol)

    # ------------------------------------------------------------------ AFC fine
    def fine_offset(self):
        """Scostamento (Hz) del centro dei due toni dal centro della banda base, se misurato di recente."""
        if self.tracking and self.index - self.last_conf < 1.0 * self.fs:
            return 0.5 * (self.flo + self.fhi)
        return None

    def fine_shift(self, df):
        """Il DDC e' stato ritarato di df Hz: i toni misurati restano validi rispetto al nuovo centro e i campioni
        gia' raccolti vengono riportati al nuovo centro (niente buco di misura)."""
        if self.tracking:
            self.flo -= df
            self.fhi -= df
            for d in self.dec.values():
                d.flo, d.fhi = self.flo, self.fhi
        n = len(self._buf)
        if n:
            self._buf = (self._buf * np.exp(-2j * np.pi * df * np.arange(n) / self.fs)).astype(np.complex64)
        if self._psd is not None:
            self._psd = np.roll(self._psd, -int(round(df / (self.fs / len(self._psd)))))

    def _pick_shift(self, psd, df, c0):
        """Prova gli shift usuali (170, 425, 450, 850 Hz) e fissa quello che concentra piu' potenza sui due toni."""
        if self.shift_fixed:
            return
        sc = {}
        n = len(psd)
        for S in RTTY_SHIFTS:
            if abs(S - self.shift) > 80.0 and S != self.shift:
                continue
            best = 0.0
            for d in np.arange(c0 - 36.0, c0 + 36.0 + 0.5 * df, df):
                v = psd[int(round((d - S / 2) / df)) % n] + psd[int(round((d + S / 2) / df)) % n]
                best = max(best, float(v))
            sc[S] = best
        top = max(sc, key=sc.get)
        for S, v in sc.items():
            self._shift_ema[S] = 0.7 * self._shift_ema.get(S, v) + 0.3 * v
        self._shift_n += 1
        if self._shift_n < 8:
            return
        best = max(self._shift_ema, key=self._shift_ema.get)
        others = [v for S, v in self._shift_ema.items() if S != best]
        if best != self.shift and (not others or self._shift_ema[best] > 1.3 * max(others)):
            c = 0.5 * (self.flo + self.fhi)
            self.shift = best
            self.flo, self.fhi = c - best / 2, c + best / 2
            for dd in self.dec.values():
                dd.flo, dd.fhi = self.flo, self.fhi
        if self._shift_n >= 24:
            self.shift_fixed = True                  # dopo ~6 s di misure lo shift e' fissato

    def _track(self, bb):
        """Cerca lo scostamento d (Hz) che massimizza la potenza nei due toni d-85 e d+85 (filtro adattato,
        senza la distorsione dei picchi singoli quando le due righe si sovrappongono)."""
        self._buf = np.concatenate([self._buf, bb])[-2048:]
        self._since += len(bb)
        if len(self._buf) < 2048 or self._since < 512:
            return
        self._since = 0
        p = np.abs(np.fft.fft(self._buf * self._win)) ** 2
        self._psd = p if self._psd is None else 0.5 * self._psd + 0.5 * p
        psd = np.convolve(np.concatenate([self._psd[-3:], self._psd, self._psd[:3]]), np.ones(5) / 5.0, mode="valid")
        n = len(psd)
        df = self.fs / n
        half = self.shift / 2
        c0 = 0.5 * (self.flo + self.fhi)
        med = float(np.median(psd))
        def search(span):
            dd = np.arange(c0 - span, c0 + span + 0.5 * df, df)
            sc = np.array([psd[int(round((d - half) / df)) % n] + psd[int(round((d + half) / df)) % n] for d in dd])
            kk = int(np.argmax(sc))
            return dd, sc, kk
        ds, sc, k = search(36.0)                              # vicino al centro attuale
        dw, scw, kw = search(160.0)                           # ricerca larga: salti di frequenza
        if scw[kw] > 2.5 * sc[k] and scw[kw] >= 40.0 * med and abs(dw[kw] - ds[k]) > 30.0:
            ds, sc, k = dw, scw, kw                           # il segnale vero e' altrove: l'energia vicina e' un'eco
        if sc[k] < 24.0 * med:
            return
        self._pick_shift(psd, df, c0)
        d = ds[k]
        if 0 < k < len(ds) - 1:
            y0, y1, y2 = np.log(sc[k - 1:k + 2] + 1e-30)
            den = y0 - 2 * y1 + y2
            if den != 0:
                d += float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5)) * df
        d = float(np.clip(d, -120.0, 120.0))
        c = c0 + (0.6 if abs(d - c0) < 40.0 else 1.0) * (d - c0)
        self.tracking = True
        self.last_conf = self.index
        self.flo, self.fhi = c - half, c + half
        for dd in self.dec.values():
            dd.flo, dd.fhi = self.flo, self.fhi

    def baud_label(self):
        return self.locked or "auto"

    def label(self):
        return "RTTY " + self.locked if self.locked else "RTTY"

    def is_locked(self):
        return bool(self.locked)

    def feed(self, bb):
        txt = ""
        self._track(bb)
        self._scope_feed(bb)
        for k, d in self.dec.items():
            t = d.feed(bb, self.index)
            if self.locked is None:
                self.pending[k] += t
            elif k == (self.locked, self.pol):
                txt += t
        self.index += len(bb)
        if self.locked is None:
            self._try_lock()
        d = self.dec[(self.locked, self.pol)] if self.locked else max(self.dec.values(), key=lambda x: x.q)
        self.stats.q = d.q
        self.stats.letters = d.chars
        if self.locked:
            self.stats.rate = RTTY_BAUDS[self.locked]
            key = (self.locked, self.pol)
            if self.pending.get(key):
                txt = self.pending[key] + txt          # testo accumulato prima della selezione
                self.pending[key] = ""
        return txt

    def _try_lock(self):
        """Sceglie baud e polarita': tra quelli con framing corretto vince chi ha i fronti meglio allineati ai bit."""
        good = {k: d for k, d in self.dec.items()
                if d.ok >= 24 and d.jn >= 20 and d.ok / max(1, d.ok + d.bad) >= 0.8}
        if not good:
            return
        order = sorted(good, key=lambda k: good[k].jit)
        best = order[0]
        if len(order) > 1 and good[best].jit > 0.7 * good[order[1]].jit and good[best].ok < 90:
            return                                    # ancora ambiguo (es. 45.45 contro 50): si attende ancora un po'
        self.locked, self.pol = best
        self.stats.rate = RTTY_BAUDS[self.locked]
        for k in list(self.dec):
            if k != best:
                del self.dec[k]
                self.pending.pop(k, None)


# ----------------------------------------------------------------------------------- PSK

VARICODE = [
    "1010101011", "1011011011", "1011101101", "1101110111", "1011101011", "1101011111", "1011101111",
    "1011111101", "1011111111", "11101111", "11101", "1101101111", "1011011101", "11111", "1101110101",
    "1110101011", "1011110111", "1011110101", "1110101101", "1110101111", "1101011011", "1101101011",
    "1101101101", "1101010111", "1101111011", "1101111101", "1110110111", "1101010101", "1101011101",
    "1110111011", "1011111011", "1101111111", "1", "111111111", "101011111", "111110101", "111011011",
    "1011010101", "1010111011", "101111111", "11111011", "11110111", "101101111", "111011111", "1110101",
    "110101", "1010111", "110101111", "10110111", "10111101", "11101101", "11111111", "101110111",
    "101011011", "101101011", "110101101", "110101011", "110110111", "11110101", "110111101", "111101101",
    "1010101", "111010111", "1010101111", "1010111101", "1111101", "11101011", "10101101", "10110101",
    "1110111", "11011011", "11111101", "101010101", "1111111", "111111101", "101111101", "11010111",
    "10111011", "11011101", "10101011", "11010101", "111011101", "10101111", "1101111", "1101101",
    "101010111", "110110101", "101011101", "101110101", "101111011", "1010101101", "111110111",
    "111101111", "111111011", "1010111111", "101101101", "1011011111", "1011", "1011111", "101111",
    "101101", "11", "111101", "1011011", "101011", "1101", "111101011", "10111111", "11011", "111011",
    "1111", "111", "111111", "110111111", "10101", "10111", "101", "110111", "1111011", "1101011",
    "11011111", "1011101", "111010101", "1010110111", "110111011", "1010110101", "1011010111",
    "1110110101"]
VARI_DECODE = {code: chr(i) for i, code in enumerate(VARICODE)}
VARI_ENCODE = {chr(i): code for i, code in enumerate(VARICODE)}


class PskDecoder:
    """BPSK differenziale a 31.25 o 62.5 baud su banda base a ~2 kHz."""

    ACQ_N = 4096

    def __init__(self, fs, baud):
        self.fs = float(fs)
        self.baud = float(baud)
        self.sps = int(round(self.fs / self.baud))
        self.E = np.zeros(self.sps)                  # inviluppo^2 ripiegato sul periodo di simbolo
        self.gi = 0                                  # indice globale del prossimo campione
        self.buf = np.zeros(0, np.complex64)         # campioni corretti non ancora consumati
        self.buf0 = 0                                # indice globale di buf[0]
        self.raw = np.zeros(0, np.complex64)         # ultimi campioni grezzi per l'acquisizione
        self.fc = 0.0                                # correzione di frequenza (Hz)
        self.ph = 0.0
        self.nb = None                               # prossimo confine di simbolo (indice globale)
        self.prev = None
        self.cur = ""
        self.since_acq = 0
        self.coh = 0.0                               # coerenza decisioni (0 = rumore, 1 = ideale)
        self.chars = 0
        self.stats = DigiStats("PSK31" if baud < 40 else "PSK63", baud)
        self.acq_ok = False
        self.symbols = 0

    # -- acquisizione frequenza: la banda base al quadrato ha una riga a 2*offset
    def _acquire(self):
        r = self.raw[-self.ACQ_N:]
        if len(r) < self.ACQ_N:
            return
        z2 = (r * np.hanning(len(r))) ** 2
        nfft = 16384
        S = np.abs(np.fft.fft(z2, nfft))
        f = np.fft.fftfreq(nfft, 1.0 / self.fs)
        sel = np.abs(f) < 120.0                        # offset fino a +-60 Hz
        Ssel = S[sel]
        k = int(np.argmax(Ssel))
        if Ssel[k] > 6.0 * np.median(Ssel) + 1e-12:
            self.fc = float(f[sel][k] / 2.0)
            self.acq_ok = True

    def feed(self, bb):
        n = len(bb)
        if n == 0:
            return ""
        self.raw = np.concatenate([self.raw, bb])[-self.ACQ_N * 2:]
        self.since_acq += n
        if self.since_acq >= int(self.fs * 1.0):
            self.since_acq = 0
            self._acquire()
        w = -2 * np.pi * self.fc / self.fs
        z = bb * np.exp(1j * (self.ph + w * np.arange(n))).astype(np.complex64)
        self.ph = float((self.ph + w * n) % (2 * np.pi))
        # tempo dei simboli: media dell'inviluppo^2 per fase
        env = (z.real ** 2 + z.imag ** 2).astype(np.float64)
        ph_idx = (self.gi + np.arange(n)) % self.sps
        s = np.bincount(ph_idx, weights=env, minlength=self.sps)
        c = np.bincount(ph_idx, minlength=self.sps)
        m = np.where(c > 0, s / np.maximum(c, 1), self.E)
        self.E = 0.93 * self.E + 0.07 * m
        self.gi += n
        self.buf = np.concatenate([self.buf, z])
        text = ""
        if self.nb is None:
            if self.symbols == 0 and self.gi < self.sps * 12:
                return ""
            self.nb = float(self._boundary()) + (self.buf0 // self.sps) * self.sps
            while self.nb < self.buf0:
                self.nb += self.sps
        while True:
            a = int(round(self.nb)) - self.buf0
            if a < 0:
                self.nb += self.sps
                continue
            if a + self.sps > len(self.buf):
                break
            Z = self.buf[a:a + self.sps].sum()
            self.nb += self.sps
            # lieve inseguimento della fase di simbolo
            err = (self._boundary() - (self.nb % self.sps) + self.sps / 2) % self.sps - self.sps / 2
            self.nb += 0.05 * err
            text += self._symbol(Z)
        drop = int(round(self.nb)) - self.buf0 - 2
        if drop > 0:
            self.buf = self.buf[drop:]
            self.buf0 += drop
        self.stats.q = self.coh if self.acq_ok else 0.0
        self.stats.letters = self.chars
        return text if self.acq_ok else ""

    def _boundary(self):
        """Fase (campioni) del minimo dell'inviluppo = confine tra simboli."""
        k = np.arange(self.sps)
        F = np.sum(self.E * np.exp(-2j * np.pi * k / self.sps))
        pmax = (np.angle(F) / (2 * np.pi)) * self.sps
        return (pmax + self.sps / 2.0) % self.sps

    def _symbol(self, Z):
        self.symbols += 1
        if self.prev is None:
            self.prev = Z
            return ""
        d = Z * np.conj(self.prev)
        mag = abs(d)
        self.prev = Z
        if mag <= 1e-12:
            return ""
        conf = abs(d.real) / mag                       # 1 = fase esatta 0/pi, 0.64 = rumore
        self.coh = 0.97 * self.coh + 0.03 * max(0.0, min(1.0, (conf - 0.64) / 0.36))
        bit = "1" if d.real > 0 else "0"
        if bit == "0" and self.cur.endswith("0"):       # "00" = fine carattere
            code = self.cur[:-1] if self.cur else ""
            self.cur = ""
            if not code:
                return ""
            ch = VARI_DECODE.get(code)
            if ch is None:
                return ""
            self.chars += 1
            if ch in "\r\n\t":
                return " "
            if ord(ch) < 32 or ord(ch) == 127:
                return ""
            return ch
        if bit == "0" and not self.cur:
            return ""
        self.cur += bit
        if len(self.cur) > 12:
            self.cur = ""
        return ""


class PskMulti:
    """PSK31 e/o PSK63: con entrambi attivi prova i due baud e si blocca su quello che decodifica testo plausibile."""

    def __init__(self, fs, bauds=(31.25, 62.5)):
        self.dec = {b: PskDecoder(fs, b) for b in bauds}
        self.pending = {b: "" for b in bauds}
        self.good = {b: 0 for b in bauds}
        self.tot = {b: 0 for b in bauds}
        self.locked = bauds[0] if len(bauds) == 1 else None
        b0 = bauds[0]
        self.stats = DigiStats("PSK31" if b0 < 40 else "PSK63", b0)

    def baud_label(self):
        b = self.locked
        return "" if b is None else ("PSK31" if b < 40 else "PSK63")

    def feed(self, bb):
        out = ""
        for b, d in self.dec.items():
            t = d.feed(bb)
            if self.locked is None:
                self.pending[b] += t
                for c in t:
                    self.tot[b] += 1
                    self.good[b] += 1 if (c.isalnum() or c == " ") else 0
            elif b == self.locked:
                out += t
        if self.locked is None:
            ranked = sorted(self.dec, key=lambda b: self.good[b], reverse=True)
            b = ranked[0]
            other = self.good[ranked[1]] if len(ranked) > 1 else 0
            if self.good[b] >= 8 and self.good[b] >= 0.85 * self.tot[b] and self.good[b] >= 2 * other:
                self.locked = b
                for k in list(self.dec):
                    if k != b:
                        del self.dec[k]
                out = self.pending[b]
                self.pending = {}
        if self.locked is not None:
            d = self.dec[self.locked]
            self.stats.label = "PSK31" if self.locked < 40 else "PSK63"
            self.stats.rate = self.locked
        else:
            d = max(self.dec.values(), key=lambda x: x.coh)
        self.stats.q = d.stats.q
        self.stats.letters = d.chars
        return out


# ----------------------------------------------------------------------------------- FSK a bit sincroni

class FskBits:
    """Demodulatore FSK a due toni con recupero del clock di bit. Restituisce i bit (1 = mark)."""

    def __init__(self, fs, baud, shift, reverse=False):
        self.fs, self.baud, self.shift, self.reverse = float(fs), float(baud), float(shift), reverse
        self.Tb = self.fs / self.baud
        self.L = max(4, int(round(self.Tb)))
        self.Ls = max(4, int(round(self.Tb / 2)))
        self.base = 0                    # indice globale di d_full[0]
        self.total = 0                   # campioni ricevuti in tutto
        self.d_full = np.zeros(0)
        self.d_short = np.zeros(0)
        self.V = 0j
        self.ncross = 0
        self.tn = None
        self.tails = {}

    def _disc(self, bb, key, L, idx):
        sign = -1.0 if self.reverse else 1.0
        fm, fsp = -sign * self.shift / 2, sign * self.shift / 2
        out = []
        for nm, f in (("m", fm), ("s", fsp)):
            z = bb * np.exp(-2j * np.pi * f * idx / self.fs).astype(np.complex64)
            tail = self.tails.get((key, nm), np.zeros(L - 1, np.complex64))
            zz = np.concatenate([tail, z])
            c = np.cumsum(np.concatenate([[0], zz]))
            m = (c[L:] - c[:-L]) / L
            self.tails[(key, nm)] = zz[-(L - 1):]
            out.append(m[-len(bb):])
        pm, ps = np.abs(out[0]) ** 2, np.abs(out[1]) ** 2
        return (pm - ps) / (pm + ps + 1e-12)

    def feed(self, bb):
        n = len(bb)
        if n == 0:
            return []
        idx = self.total + np.arange(n)
        df = self._disc(bb, "f", self.L, idx)
        ds = self._disc(bb, "s", self.Ls, idx)
        old = len(self.d_short)
        self.d_full = np.concatenate([self.d_full, df])
        self.d_short = np.concatenate([self.d_short, ds])
        self.total += n
        # fronti: passaggi per zero del discriminatore corto (ritardo Ls/2)
        s = self.d_short
        lo = max(old, 3)
        for i in range(lo, len(s) - 2):
            if (s[i - 1] < 0) != (s[i] < 0) and abs(s[i - 3]) > 0.25 and abs(s[i + 2]) > 0.25 \
                    and (s[i - 3] < 0) != (s[i + 2] < 0):
                x = self.base + i - self.Ls / 2.0
                self.V = 0.97 * self.V + np.exp(2j * np.pi * x / self.Tb)
                self.ncross += 1
        bits = []
        if self.ncross >= 8:
            ph = (np.angle(self.V) / (2 * np.pi) * self.Tb) % self.Tb
            target = ph - 1.0
            if self.tn is None:
                t = self.base + old
                self.tn = t + ((target - t) % self.Tb)
            end = self.base + len(self.d_full)
            while self.tn < end - 1:
                i = int(round(self.tn)) - self.base
                if i >= 0:
                    bits.append(1 if self.d_full[i] > 0 else 0)
                ideal = self.tn + self.Tb
                dlt = ((target - ideal) + self.Tb / 2) % self.Tb - self.Tb / 2
                self.tn += self.Tb + 0.12 * dlt
        keep = len(self.d_full) - int(4 * self.Tb) - 8
        if keep > 4000:
            if self.tn is not None:
                keep = min(keep, int(self.tn) - self.base - 4)
            if keep > 0:
                self.d_full = self.d_full[keep:]
                self.d_short = self.d_short[keep:]
                self.base += keep
        return bits


# ----------------------------------------------------------------------------------- CCIR 476 (AMTOR / SITOR)

_CCIR_L = {0x0F: "α", 0x17: "J", 0x1B: "F", 0x1D: "C", 0x1E: "K", 0x27: "W", 0x2B: "Y", 0x2D: "P", 0x2E: "Q",
           0x33: "β", 0x35: "G", 0x36: "FIGS", 0x39: "M", 0x3A: "X", 0x3C: "V", 0x47: "A", 0x4B: "S", 0x4D: "I",
           0x4E: "U", 0x53: "D", 0x55: "R", 0x56: "E", 0x59: "N", 0x5A: "LTRS", 0x5C: " ", 0x63: "Z", 0x65: "L",
           0x66: "RQ", 0x69: "H", 0x6A: "BLK", 0x6C: "\n", 0x71: "O", 0x72: "B", 0x74: "T", 0x78: "\r"}
_CCIR_F = dict(_CCIR_L)
_CCIR_F.update({0x17: "", 0x1B: "!", 0x1D: ":", 0x1E: "(", 0x27: "2", 0x2B: "6", 0x2D: "0", 0x2E: "1", 0x35: "&",
                0x39: ".", 0x3A: "/", 0x3C: "=", 0x47: "-", 0x4B: "'", 0x4D: "8", 0x4E: "7", 0x53: "", 0x55: "4",
                0x56: "3", 0x59: ",", 0x63: "+", 0x65: ")", 0x69: "#", 0x71: "9", 0x72: "?", 0x74: "5"})
CCIR_VALID = set(_CCIR_L)
CCIR_ENCODE_L = {c: k for k, c in _CCIR_L.items() if len(c) == 1 and c not in "αβ"}
CCIR_ENCODE_F = {c: k for k, c in _CCIR_F.items() if len(c) == 1 and c not in "αβ" and c}
CCIR_LTRS, CCIR_FIGS, CCIR_ALPHA, CCIR_BETA, CCIR_RQ = 0x5A, 0x36, 0x0F, 0x33, 0x66
_POW7 = 1 << np.arange(7)          # ITU-R M.476: il primo bit trasmesso e' il meno significativo del valore esadecimale (A = BBBYYYB)
_VALID_ARR = np.zeros(128, bool)
_VALID_ARR[list(CCIR_VALID)] = True


class CcirText:
    def __init__(self):
        self.figs = False

    def feed(self, code):
        if code == CCIR_FIGS:
            self.figs = True
            return ""
        if code == CCIR_LTRS:
            self.figs = False
            return ""
        c = (_CCIR_F if self.figs else _CCIR_L).get(code, "")
        if len(c) != 1 or c in "αβ\r":
            return ""
        if c == "\n":
            return " "
        return c


def _codes(bits, inv):
    """bits (array lunga 7*k) -> codici a 7 bit (con eventuale inversione mark/space)."""
    a = np.asarray(bits, np.int64).reshape(-1, 7)
    if inv:
        a = 1 - a
    return a @ _POW7


class AmtorDecoder:
    """AMTOR / SITOR: modo B (FEC, caratteri ripetuti dopo 4 caratteri) e modo A (ARQ, blocchi da 3 caratteri
    ogni 450 ms). Il tipo viene riconosciuto da solo."""

    FEC_N = 40
    ARQ_C = 8

    def __init__(self, fs, reverse=False):
        self.fb = FskBits(fs, 100.0, 170.0, reverse)
        self.bits = []
        self.b0 = 0                      # indice assoluto di bits[0]
        self.kind = None                 # "FEC" / "ARQ"
        self.inv = False
        self.ref = 0                     # indice assoluto del primo carattere (FEC) o blocco (ARQ)
        self.ptr = 0                     # prossimo carattere/blocco da decodificare
        self.txt = CcirText()
        self.slots = []
        self.par = 0
        self.emit_k = 0
        self.nvalid = 0
        self.ratio = 0.0
        self.last_block = None
        self.since = 0
        self.stats = DigiStats("AMTOR", 100.0)
        self.sent = 0

    def label(self):
        return "" if self.kind is None else "AMTOR-" + self.kind

    def diag(self):
        return f"{len(self.bits)} bit, {'agganciato ' + self.kind if self.kind else 'non agganciato'}, caratteri validi {self.nvalid}, rapporto {self.ratio:.2f}"

    def evidence(self):
        return self.nvalid if self.kind and self.ratio > 0.6 else 0

    def is_locked(self):
        return self.kind is not None

    def feed(self, bb):
        new = self.fb.feed(bb)
        if not new:
            self.stats.q = self.ratio if self.kind else 0.0
            return ""
        self.bits.extend(new)
        self.since += len(new)
        out = ""
        if self.kind is None:
            if self.since >= 45 and len(self.bits) >= 360:
                self.since = 0
                self._try_lock()
        if self.kind:
            out = self._decode()
        if len(self.bits) > 4000:
            cut = len(self.bits) - 2000
            if self.kind:
                cut = min(cut, max(0, (self.ptr_abs() - self.b0) - 10))
            if cut > 0:
                del self.bits[:cut]
                self.b0 += cut
        self.stats.q = self.ratio if self.kind else 0.0
        self.stats.letters = self.nvalid
        return out

    def ptr_abs(self):
        return self.ref + self.ptr * (7 if self.kind == "FEC" else 45)

    def _try_lock(self):
        arr = np.array(self.bits[-(self.FEC_N * 7 + 7):], np.int8)
        base = self.b0 + len(self.bits) - len(arr)
        best = None
        for inv in (False, True):
            for a in range(7):
                seg = arr[a:a + self.FEC_N * 7]
                if len(seg) < self.FEC_N * 7:
                    continue
                v = _VALID_ARR[_codes(seg, inv)].mean()
                if v >= 0.92 and (best is None or v > best[0]):
                    best = (v, "FEC", inv, base + a)
        if best is None:
            arr = np.array(self.bits[-45 * self.ARQ_C:], np.int8)
            base = self.b0 + len(self.bits) - len(arr)
            if len(arr) >= 45 * self.ARQ_C:
                for inv in (False, True):
                    for ph in range(45):
                        ok = 0
                        for c in range(self.ARQ_C - 1):
                            s0 = ph + 45 * c
                            blk = arr[s0:s0 + 21]
                            if len(blk) == 21 and _VALID_ARR[_codes(blk, inv)].all():
                                ok += 1
                        if ok >= self.ARQ_C - 2 and (best is None or ok > best[0]):
                            best = (ok, "ARQ", inv, base + ph)
        if best:
            _, self.kind, self.inv, self.ref = best
            self.ptr = 0
            self.slots, self.emit_k, self.nvalid, self.ratio, self.last_block = [], 0, 0, 1.0, None
            self.txt = CcirText()

    def _decode(self):
        out = ""
        if self.kind == "FEC":
            while True:
                a = self.ref + self.ptr * 7 - self.b0
                if a < 0:
                    self.ptr += 1
                    continue
                if a + 7 > len(self.bits):
                    break
                code = int(_codes(self.bits[a:a + 7], self.inv)[0])
                self.ptr += 1
                ok = code in CCIR_VALID
                self.ratio = 0.97 * self.ratio + 0.03 * (1.0 if ok else 0.0)
                self.slots.append(code if ok else None)
                if ok:
                    self.nvalid += 1
            # parita': gli slot "nuovi" sono quelli il cui valore ritorna 5 slot dopo
            n = len(self.slots)
            if n >= 16:
                rec = self.slots[-30:]
                eq = [0, 0]
                tot = [0, 0]
                for i in range(len(rec) - 5):
                    p = (n - len(rec) + i) % 2
                    if rec[i] is not None and rec[i + 5] is not None:
                        tot[p] += 1
                        eq[p] += rec[i] == rec[i + 5]
                r0 = eq[0] / tot[0] if tot[0] else 0
                r1 = eq[1] / tot[1] if tot[1] else 0
                if abs(r0 - r1) > 0.25:
                    self.par = 0 if r0 > r1 else 1
            while self.emit_k + 5 < len(self.slots):
                k = self.emit_k
                self.emit_k += 1
                if k % 2 != self.par:
                    continue
                c = self.slots[k] if self.slots[k] is not None else self.slots[k + 5]
                if c is not None:
                    out += self.txt.feed(c)
            if len(self.slots) > 400:
                drop = len(self.slots) - 100
                drop -= drop % 2
                self.slots = self.slots[drop:]
                self.emit_k -= drop
        else:
            while True:
                a = self.ref + self.ptr * 45 - self.b0
                if a < 0:
                    self.ptr += 1
                    continue
                if a + 21 > len(self.bits):
                    break
                codes = _codes(self.bits[a:a + 21], self.inv)
                self.ptr += 1
                ok = all(int(c) in CCIR_VALID for c in codes)
                self.ratio = 0.9 * self.ratio + 0.1 * (1.0 if ok else 0.0)
                if not ok:
                    continue
                blk = tuple(int(c) for c in codes)
                self.nvalid += 3
                if blk == self.last_block:
                    continue                      # blocco ripetuto (RQ): gia' decodificato
                self.last_block = blk
                for c in blk:
                    out += self.txt.feed(c)
        if self.kind and self.ratio < 0.45:
            self.kind = None                       # segnale perso: nuova ricerca
            self.ratio = 0.0
        return out


# ----------------------------------------------------------------------------------- PACTOR (I)

def _crc16(data, reflected, init, xorout):
    crc = init
    if reflected:
        for b in data:
            crc ^= b
            for _ in range(8):
                crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    else:
        for b in data:
            crc ^= b << 8
            for _ in range(8):
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc ^ xorout


PACTOR_VARIANTS = [(refl, init, xo, order, lsb, status)
                   for refl in (True, False) for init in (0xFFFF, 0) for xo in (0xFFFF, 0)
                   for order in (0, 1) for lsb in (True, False) for status in (True, False)]


def pactor_bytes(bits, lsb):
    out = []
    for i in range(0, len(bits) - 7, 8):
        v = 0
        for k in range(8):
            b = bits[i + k]
            v |= b << (k if lsb else 7 - k)
        out.append(v)
    return out


def pactor_check(frame_bits, var, ndata):
    """frame_bits: bit dopo l'header (data + status + CRC). Restituisce (data, status) se il CRC torna."""
    refl, init, xo, order, lsb, with_status = var
    by = pactor_bytes(frame_bits, lsb)
    if len(by) != ndata + 3:
        return None
    data, status, c1, c2 = by[:ndata], by[ndata], by[ndata + 1], by[ndata + 2]
    got = (c2 << 8 | c1) if order == 0 else (c1 << 8 | c2)
    calc = _crc16(bytes(data + ([status] if with_status else [])), refl, init, xo)
    return (data, status) if calc == got else None


class _PactorOne:
    """Un baud (100 o 200) di PACTOR-I: pacchetti header(0x55) + dati + stato + CRC16."""

    def __init__(self, fs, baud, reverse):
        self.baud = baud
        self.fb = FskBits(fs, baud, 200.0, reverse)
        self.ndata = 8 if baud < 150 else 20
        self.flen = 8 + 8 * self.ndata + 8 + 16
        self.bits = []
        self.hits = {}
        self.var = None
        self.pending = ""
        self.last = None
        self.frames = 0
        self.age = 0

    def feed(self, bb):
        new = self.fb.feed(bb)
        out = ""
        for b in new:
            self.bits.append(b)
            if len(self.bits) > self.flen:
                del self.bits[0]
            self.age += 1
            if len(self.bits) < self.flen:
                continue
            h = self.bits[:8]
            alt = all(h[i] != h[i + 1] for i in range(7))
            if not alt:
                continue
            for inv in (False, True):
                fb = [1 - x for x in self.bits[8:]] if inv else self.bits[8:]
                vars_ = [self.var] if self.var else PACTOR_VARIANTS
                for v in vars_:
                    r = pactor_check(fb, v, self.ndata)
                    if r is None:
                        continue
                    key = (v, inv)
                    if self.var is None:
                        self.hits[key] = self.hits.get(key, 0) + 1
                        if self.hits[key] >= 2:
                            self.var = v
                            self.inv = inv
                    self.frames += 1
                    self.age = 0
                    out += self._text(r)
                    self.bits = []
                    break
                else:
                    continue
                break
        return out

    def _text(self, r):
        data, status = r
        if self.last == (tuple(data), status):
            return ""
        self.last = (tuple(data), status)
        # CRC e ordine dei bit nel byte sono equivalenti tra loro: il testo dice quale lettura e' giusta
        rev = [int(format(b, "08b")[::-1], 2) for b in data]
        pr = lambda v: sum(1 for b in v if 32 <= b < 127 or b in (10, 13))
        if pr(rev) > pr(data):
            data = rev
        good = [b for b in data if 32 <= b < 127 or b in (10, 13)]
        if len(good) < 0.75 * len(data):
            return ""                                   # dati binari / compressi (Huffman)
        t = "".join(" " if b in (10, 13) else chr(b) for b in data if 32 <= b < 127 or b in (10, 13))
        return t


class PactorDecoder:
    def __init__(self, fs, reverse=False):
        self.dec = {b: _PactorOne(fs, b, reverse) for b in (100.0, 200.0)}
        self.stats = DigiStats("PACTOR", 100.0)
        self.sel = None
        self.pending = {b: "" for b in self.dec}
        self.nvalid = 0

    def label(self):
        return "" if self.sel is None else "PACTOR %d" % self.sel

    def evidence(self):
        best = max(d.frames if d.var else 0 for d in self.dec.values())
        return 12 * best if best >= 2 else 0

    def is_locked(self):
        return self.sel is not None

    def feed(self, bb):
        out = ""
        for b, d in self.dec.items():
            t = d.feed(bb)
            if self.sel is None:
                self.pending[b] += t
            elif b == self.sel:
                out += t
        if self.sel is None:
            for b, d in self.dec.items():
                if d.var and d.frames >= 2:
                    self.sel = b
                    out = self.pending[b]
                    for k in list(self.dec):
                        if k != b:
                            del self.dec[k]
                    break
        if self.sel is not None:
            d = self.dec[self.sel]
            self.stats.rate = self.sel
            self.stats.q = 1.0 if d.age < d.fb.baud * 3 else max(0.0, 1.0 - (d.age - d.fb.baud * 3) / (d.fb.baud * 20))
            self.stats.letters = d.frames * d.ndata
        return out


# ----------------------------------------------------------------------------------- FSK: riconoscimento del modo

class FskMulti:
    """Su una coppia di toni prova RTTY, AMTOR/SITOR e PACTOR insieme e si blocca sul modo che
    produce dati validi (caratteri con framing corretto, 4 mark su 7, pacchetti con CRC)."""

    def __init__(self, fs, rtty_baud="auto", reverse=False, rtty=True, amtor=True, pactor=True, shift=RTTY_SHIFT, dsc=False):
        self.sub = {}
        if shift != RTTY_SHIFT:                       # AMTOR, PACTOR e DSC usano solo 170 Hz
            amtor = pactor = dsc = False
        if rtty:
            self.sub["RTTY"] = RttyDecoder(fs, rtty_baud, reverse, shift)
        if amtor:
            self.sub["AMTOR"] = AmtorDecoder(fs, reverse)
        if pactor:
            self.sub["PACTOR"] = PactorDecoder(fs, reverse)
        if dsc:
            from .dsc import DscDecoder
            self.sub["DSC"] = DscDecoder(fs, reverse)
        self.sel = next(iter(self.sub)) if len(self.sub) == 1 else None
        self.pending = {k: "" for k in self.sub}
        self.stats = DigiStats("FSK", 0)
        self.ev0 = {"RTTY": 24, "AMTOR": 24, "PACTOR": 24, "DSC": 20}
        self.n = 0

    @staticmethod
    def _ev(name, d):
        if name == "RTTY":
            dd = [x for x in d.dec.values() if x.ok >= 20 and x.ok / max(1, x.ok + x.bad) >= 0.8]
            return max((x.ok for x in dd), default=0) if (d.locked or not d.auto) else 0
        return d.evidence()

    def label(self):
        if self.sel is None:
            return ""
        d = self.sub[self.sel]
        if self.sel == "RTTY":
            return "RTTY " + d.baud_label() if d.baud_label() != "auto" else "RTTY"
        return d.label() or self.sel

    def is_locked(self):
        return self.sel is not None and (self.sel != "RTTY" or self._ev("RTTY", self.sub["RTTY"]) > 0)

    def fine_offset(self):
        d = self.sub.get("RTTY")
        return d.fine_offset() if d is not None else None

    def scope(self):
        d = self.sub.get("RTTY")
        return d.scope() if d is not None else None

    @property
    def shift(self):
        d = self.sub.get("RTTY")
        return d.shift if d is not None else RTTY_SHIFT

    def fine_shift(self, df):
        d = self.sub.get("RTTY")
        if d is not None:
            d.fine_shift(df)

    def feed(self, bb):
        out = ""
        for k, d in self.sub.items():
            t = d.feed(bb)
            if self.sel is None:
                self.pending[k] += t
            elif k == self.sel:
                out += t
        if self.sel is None:
            self.n += len(bb)
            ev = {k: self._ev(k, d) for k, d in self.sub.items()}
            # prove strutturali (CRC, 4 mark su 7) battono il solo framing start/stop, che il rumore
            # o un altro modo puo' imitare: RTTY si decide solo dopo qualche secondo
            strong = [k for k in ("PACTOR", "AMTOR", "DSC") if k in ev and ev[k] >= self.ev0[k]]
            b = None
            if strong:
                b = max(strong, key=lambda k: ev[k])
            elif "RTTY" in ev and ev["RTTY"] >= self.ev0["RTTY"] and (len(self.sub) == 1 or self.n >= 16000):
                b = "RTTY"
            if b is not None:
                self.sel = b
                out = self.pending[b]
                for k in list(self.sub):
                    if k != b:
                        del self.sub[k]
                self.pending = {}
        d = self.sub[self.sel] if self.sel else max(self.sub.values(), key=lambda x: x.stats.q)
        self.stats.q = d.stats.q
        self.stats.letters = d.stats.letters
        self.stats.rate = d.stats.rate
        return out
