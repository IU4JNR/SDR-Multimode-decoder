"""Motore skimmer: banco di filtri FFT -> rilevamento segnali -> decodifica CW multicanale."""
import threading
from collections import deque
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from .morse import KeyDecoder
from .lexicon import split_word
from .digital import Ddc, RttyDecoder, PskMulti, FskMulti, plausible, RTTY_SHIFTS

SPUR_S = 3.0              # portante CW sempre accesa per piu' di cosi' = segnale spurio
AFC_GAIN = 0.35          # guadagno del filtro AFC per ogni stima valida (100 ms)
FRAME_RATE = 200.0       # frame/s per l'inviluppo (5 ms)
BLOCK_FRAMES = 20        # frame per blocco (100 ms)
MAX_DIG = 16             # canali digitali (RTTY/PSK) contemporanei
RTTY_SEP_HZ = 170.0


class Channel:
    _next = 1

    @property
    def freq(self):
        return self._freq

    @freq.setter
    def freq(self, v):
        self._freq = v
        if self.freq0 is None and v:
            self.freq0 = v

    def __init__(self, b, t):
        self.id = Channel._next
        Channel._next += 1
        self.bin = b
        self.freq0 = None        # frequenza alla prima rilevazione (per mostrare la deriva seguita dall'AFC)
        self._freq = 0.0
        self.hi = 0.0
        self.noise = 1.0
        self.snr = 0.0
        self.created = t
        self.last_seen = t
        self.dec = None
        self.text = ""
        self.word = ""
        self.words = []
        self.afc = None          # stima di frequenza (bin frazionario) seguita dall'AFC
        self.raw = ""            # testo grezzo (anche '?'), per le finestre di decodifica
        self.rawn = 0            # caratteri grezzi emessi in totale
        self.votes = {}
        self.call = ""
        self.mode = "CW"         # CW / RTTY / PSK
        self.ddc = None          # convertitore in banda base (solo digitali)
        self.dig = None          # decoder digitale
        self.bin2 = None         # seconda riga (RTTY)
        self.pl = 1.0            # frazione (EMA) di caratteri plausibili
        self.nch = 0             # caratteri plausibili decodificati
        self.since = t
        self.call_hits = {}      # nominativi decodificati su questo canale -> quante volte
        self.shift = RTTY_SEP_HZ  # shift RTTY (Hz)
        self.dfreq = None        # frequenza del DDC (RTTY con AFC fine); la frequenza mostrata e' dfreq + scostamento misurato
        self.pinned = False      # canale aperto a mano (finestra di decodifica): non scade e non viene scartato
        self.duty = 0.5          # frazione (EMA) di frame con il tasto 'giu'' (PSK: quasi sempre)
        self.duty_n = 0
        self.on_since = None     # da quando la portante e' sempre accesa (spur senza manipolazione)

    @property
    def mode_label(self):
        if self.mode == "RTTY":
            lab = (self.dig.label() if self.dig else "") or "RTTY"
            if lab == "AMTOR-FEC":                      # SITOR-B sulle frequenze NAVTEX
                from .bands import navtex_of
                if navtex_of(self.freq) is not None:
                    return "NAVTEX"
            return lab
        if self.mode == "PSK":
            return (self.dig.baud_label() if self.dig else "") or "PSK"
        return "CW"

    @property
    def wpm(self):
        return self.dec.wpm if self.dec else 0.0


class SkimmerEngine:
    def __init__(self, fs, center_hz, cfg, on_word=None):
        self.fs = int(fs)
        self.center = float(center_hz)
        self.cfg = cfg
        self.on_word = on_word
        self.on_info = None
        self.iq_tap = None              # funzione(iq, centro_Hz) chiamata per ogni blocco IQ (registrazione audio MW)
        n = int(2 ** round(np.log2(self.fs / 46.875)))
        self.N = n
        self.df = self.fs / n
        self.hop = int(round(self.fs / FRAME_RATE))
        self.dt = self.hop / self.fs
        self.F = BLOCK_FRAMES
        self.need = n + (self.F - 1) * self.hop
        self.step = self.F * self.hop
        self.win = np.hanning(n).astype(np.float32)
        self.norm = float(self.win.sum() ** 2)
        self.lock = threading.RLock()
        self.ranges = None              # [(da_Hz, a_Hz)] finestre CW; None = tutto
        self.ranges_dig = []            # finestre dei modi digitali (RTTY/PSK)
        self.rows = deque(maxlen=200)   # righe di spettro (dB) per il waterfall
        self.valid = np.zeros(n, bool)
        self.valid_cw = np.zeros(n, bool)
        self.valid_dig = np.zeros(n, bool)
        self.channels = {}
        self._rebuild_valid()
        self._plock = threading.Lock()
        self._pending = []
        self._pending_n = 0
        self._evt = threading.Event()
        self._buf = np.zeros(0, np.complex64)
        self._run = False
        self._thr = None
        self.reset()

    # ---------------------------------------------------------------- stato
    def reset(self):
        with self.lock:
            self.channels = {}
            self.ignored = {}       # bin -> istante fino a cui e' ignorato (rumore)
            self.dead = set()
            self.avg = None
            self.nf = None
            self.blk = 0
            self.clock = 0.0
            self.cand_seen = {}     # (tipo, bin) -> [primo istante, ultimo istante, conteggio]: conferma dei segnali
            self.med_ref = None     # riferimento della potenza mediana per frame (antidisturbo impulsivo)
            self.n_blank = 0
            self.n_bad_frames = 0       # frame scartati come disturbo impulsivo (statistica)

    def _mask(self, ranges):
        n = self.N
        f = self.center + (np.arange(n) - n // 2) * self.df
        if ranges is None:
            v = np.ones(n, bool)
        else:
            v = np.zeros(n, bool)
            for lo, hi in ranges:
                v |= (f >= lo) & (f <= hi)
        v[:int(0.04 * n)] = False
        v[int(0.96 * n):] = False
        v[n // 2 - 1:n // 2 + 2] = False         # spike DC
        return v

    def _rebuild_valid(self):
        """Bin in cui si puo' decodificare: dentro le finestre, lontano da bordi e spike DC."""
        vc, vd = self._mask(self.ranges), self._mask(self.ranges_dig)
        with self.lock:
            self.valid_cw, self.valid_dig = vc, vd
            self.valid = vc | vd
            for cid in [i for i, c in self.channels.items()
                        if not (vd if c.mode != "CW" else vc)[c.bin] and not getattr(c, "fixed", False)]:
                self.channels.pop(cid)           # fuori dalle finestre: via

    def set_ranges(self, ranges, dig="keep"):
        self.ranges = None if ranges is None else [(float(a), float(b)) for a, b in ranges]
        if dig != "keep":
            self.ranges_dig = [(float(a), float(b)) for a, b in (dig or [])]
        self._rebuild_valid()

    def flush(self):
        """Scarta campioni in coda e stato (es. cambio di rate del flusso)."""
        with self._plock:
            self._pending, self._pending_n = [], 0
        self._buf = np.zeros(0, np.complex64)
        self.reset()

    def _recenter(self, hz):
        """Il centro del flusso IQ e' cambiato (es. SmartSDR ricentra il panadapter quando si clicca su una
        frequenza): i canali gia' rilevati e i loro nominativi restano, ricollocati sui nuovi bin in base alla
        frequenza assoluta; quelli fuori dalla nuova finestra (cambio banda) vengono scartati.
        Si azzera solo cio' che dipende dai bin (rumore medio, ignorati, conferme dei candidati)."""
        with self.lock:
            shift = (self.center - hz) / self.df            # spostamento dei bin (frazionario)
            n = self.N
            kept = {}
            for cid, c in self.channels.items():
                nb = int(round(c.bin + shift))
                nb2 = None if c.bin2 is None else int(round(c.bin2 + shift))
                if not (0 <= nb < n) or (nb2 is not None and not (0 <= nb2 < n)):
                    continue
                c.bin, c.bin2 = nb, nb2
                if c.afc is not None:
                    c.afc += shift
                kept[cid] = c
            self.channels = kept
            self.center = hz
            self.ignored = {}
            self.dead = set()
            self.cand_seen = {}
            self.med_ref = None
            # lo spettro medio e il rumore restano disponibili (spostati di `shift` bin): il panadapter non si svuota
            k = int(round(shift))
            for name in ("avg", "nf"):
                arr = getattr(self, name)
                if arr is None or abs(k) >= n:
                    setattr(self, name, None)
                    continue
                arr = np.roll(arr, k)
                fill = float(np.median(arr))
                if k > 0:
                    arr[:k] = fill
                elif k < 0:
                    arr[k:] = fill
                setattr(self, name, arr)

    def set_center(self, hz, ranges="keep", dig="keep"):
        changed = abs(hz - self.center) > 1.0
        if changed:
            self._recenter(float(hz))
            self.rows.clear()
        if ranges != "keep":
            self.ranges = None if ranges is None else [(float(a), float(b)) for a, b in ranges]
        if dig != "keep":
            self.ranges_dig = [(float(a), float(b)) for a, b in (dig or [])]
        if changed or ranges != "keep" or dig != "keep":
            self._rebuild_valid()

    def drain_rows(self):
        """Righe di spettro (dB, piena risoluzione) accumulate dall'ultima chiamata."""
        out = []
        while True:
            try:
                out.append(self.rows.popleft())
            except IndexError:
                return out

    # ---------------------------------------------------------------- input
    def feed(self, iq):
        tap = self.iq_tap
        if tap is not None:
            try:
                tap(iq, self.center)
            except Exception:
                self.iq_tap = None
        with self._plock:
            self._pending.append(iq)
            self._pending_n += len(iq)
            while self._pending_n > self.fs * 2 and len(self._pending) > 1:   # overrun
                self._pending_n -= len(self._pending.pop(0))
        self._evt.set()

    def start(self):
        self._run = True
        self._thr = threading.Thread(target=self._worker, daemon=True)
        self._thr.start()

    def stop(self):
        self._run = False
        self._evt.set()

    def _worker(self):
        while self._run:
            self._evt.wait(0.2)
            self._evt.clear()
            try:
                self.process_pending()
            except Exception:      # non fermare mai il thread
                import traceback
                traceback.print_exc()

    def process_pending(self):
        with self._plock:
            chunks, self._pending, self._pending_n = self._pending, [], 0
        if chunks:
            self._buf = np.concatenate([self._buf] + chunks)
        buf = self._buf
        pos = 0
        while len(buf) - pos >= self.need:
            self._block(buf[pos:pos + self.need])
            pos += self.step
        self._buf = buf[pos:].copy()

    # ------------------------------------------------------------------ DSP
    def _block(self, x):
        if self.cfg.invert_iq:
            x = np.conj(x)
        fr = sliding_window_view(x, self.N)[::self.hop] * self.win
        X = np.fft.fft(fr, axis=1)
        P = (X.real ** 2 + X.imag ** 2).astype(np.float32)
        P = np.fft.fftshift(P, axes=1)
        with self.lock:
            self.clock += self.step / self.fs
            self._update(P)
            self._feed_dig(x[:self.step])

    def _noise_floor(self, a):
        w = 129
        pad = np.pad(a, w // 2, mode="edge")
        win = sliding_window_view(pad, w)
        k = int(0.4 * w)
        return np.partition(win, k, axis=1)[:, k]

    IMPULSE_K = 4.0                 # un frame con la mediana dei bin > 4x il riferimento (6 dB) e' un disturbo a larga banda

    def _blank_impulses(self, P):
        """Fulmini e disturbi impulsivi alzano tutti i bin insieme: si riconoscono dalla mediana per frame
        (un segnale stretto, anche fortissimo, non la sposta). I frame disturbati si sostituiscono col rumore stimato.
        Ritorna (P pulito, True se tutto il blocco e' disturbato)."""
        med = np.median(P, axis=1)
        if self.med_ref is None:
            self.med_ref = float(np.median(med))
        bad = med > self.IMPULSE_K * self.med_ref
        self.n_bad_frames += int(bad.sum())
        if bad.all():
            self.n_blank += 1
            if self.n_blank > 12:                        # innalzamento duraturo (non impulsivo): si adegua il riferimento
                self.med_ref, self.n_blank = float(np.median(med)), 0
            return P, True
        self.n_blank = 0
        self.med_ref = 0.97 * self.med_ref + 0.03 * float(np.median(med[~bad]))
        if bad.any():
            P = P.copy()
            P[bad] = self.nf if self.nf is not None else np.median(P[~bad], axis=0)
        return P, False

    def _confirm(self, kind, b):
        """Un nuovo canale nasce solo se il picco e' presente in modo continuo per almeno confirm_s secondi."""
        t = self.clock
        key = None
        for k in self.cand_seen:
            if k[0] == kind and abs(k[1] - b) <= 2:
                key = k
                break
        if key is None:
            key = (kind, int(b))
        e = self.cand_seen.get(key)
        if e is None or t - e[1] > 0.8:
            e = [t, t, 1]
        else:
            e[1] = t
            e[2] += 1
        self.cand_seen[key] = e
        return t - e[0] >= getattr(self.cfg, "confirm_s", 0.6) and e[2] >= 3

    def _update(self, P):
        P, blanked = self._blank_impulses(P)
        self._Pcur = P
        if blanked:
            return                                       # blocco travolto da un disturbo: niente rilevamento ne' decodifica
        avgp = P.mean(axis=0)
        self.avg = avgp.copy() if self.avg is None else 0.75 * self.avg + 0.25 * avgp
        self.blk += 1
        if self.blk % 2 == 0:
            self.rows.append((10 * np.log10(self.avg / self.norm + 1e-20)).astype(np.float32))
        if self.nf is None or self.blk % 5 == 0:
            nf = self._noise_floor(self.avg)
            if self.nf is None:
                self.nf = nf
            else:
                # sale lentamente, ma se la stima e' molto troppo alta (transitorio) scende subito
                self.nf = np.where(self.nf > 4.0 * nf, nf, 0.8 * self.nf + 0.2 * nf)
        if self.blk < 8:
            return
        self._detect()                       # a ogni blocco (100 ms): l'AFC segue piu' in fretta
        self._decode(P)

    def _detect(self):
        a, nf, N, t = self.avg, np.maximum(self.nf, 1e-20), self.N, self.clock
        thr = 10 ** (self.cfg.detect_db / 10)
        mx = np.maximum.reduce([np.roll(a, k) for k in (-2, -1, 1, 2)])
        cand = np.where((a / nf > thr) & (a >= mx) & self.valid_cw)[0]
        cand = [b for b in cand if self._narrow(a, int(b))]      # rumori e disturbi a larga banda: non si decodificano
        for k in [k for k, v in self.ignored.items() if v < t]:
            del self.ignored[k]
        for k in [k for k, v in self.cand_seen.items() if t - v[1] > 2.0]:
            del self.cand_seen[k]
        for cid in self.dead:
            c = self.channels.get(cid)
            if c is not None and not c.pinned:
                self.channels.pop(cid, None)
        self.dead = set()
        self._detect_dig(a, nf, mx, thr)
        for b in cand:
            if any(abs(b - k) <= 2 for k in self.ignored):
                continue
            if any(c.mode != "CW" and c.bin - 2 <= b <= (c.bin2 if c.bin2 is not None else c.bin) + 2
                   for c in self.channels.values()):
                continue                                   # zona occupata da un canale digitale
            ch = None
            for c in self.channels.values():
                if c.mode == "CW" and abs(c.bin - b) <= 2:
                    ch = c
                    break
            if ch is None:
                if len(self.channels) >= self.cfg.max_channels or not self._confirm("cw", b):
                    continue
                ch = Channel(int(b), t)
                ch.dec = KeyDecoder(self.dt)
                ch.hi = float(np.sqrt(2.0 * a[b - 1:b + 2].sum()))
                self.channels[ch.id] = ch
            elif not self.cfg.afc and ch.afc is not None:
                pass                                       # AFC spento: il canale resta dov'e'
            elif b != ch.bin and a[b] > 1.2 * a[ch.bin]:
                ch.bin = int(b)
            ch.last_seen = t
            if self.cfg.afc or ch.afc is None:
                self._afc_update(ch, a)
            ch.freq = self.center + (ch.afc - N // 2) * self.df
        self._ensure_fixed(t)
        self._check_dig(t)
        for cid in [i for i, c in self.channels.items()
                    if t - c.last_seen > self.cfg.channel_timeout and not c.pinned]:
            c = self.channels.pop(cid)
            if c.word and self.on_word:
                self._finish_word(c)

    def _ensure_fixed(self, t):
        """Canale FSK fisso (menu Marittimo / DSC): la frequenza e i parametri sono noti, quindi il canale esiste sempre,
        senza dipendere dal rilevamento della coppia di toni, e non viene scartato. Ogni 15 s scrive nel Log lo stato."""
        spec = str(getattr(self.cfg, "fixed_fsk", "") or "")
        if ":" not in spec or self.avg is None:
            return
        kind, _, kh = spec.partition(":")
        try:
            f = float(kh) * 1000.0
        except ValueError:
            return
        N = self.N
        ab = N // 2 + (f - self.center) / self.df
        if not (8 <= ab < N - 8):
            return
        ch = next((c for c in self.channels.values() if c.mode == "RTTY" and getattr(c, "fixed", False)), None)
        if ch is not None and abs(ch.freq - f) > 400.0:
            self.channels.pop(ch.id, None)
            ch = None
        if ch is None:
            half = 85.0 / self.df
            for cid in [i for i, c in self.channels.items() if c.mode != "CW" and abs(c.freq - f) < 400.0]:
                self.channels.pop(cid)                  # un eventuale canale trovato dal rilevamento sulla stessa frequenza
            ch = Channel(int(round(ab - half)), t)
            ch.mode, ch.bin2 = "RTTY", int(round(ab + half))
            ch.shift = RTTY_SEP_HZ
            ch.afc = ab
            ch.freq = f
            ch.dfreq = f
            ch.ddc = Ddc(self.fs)
            ch.pinned = True
            ch.fixed = True
            ch.fixed_diag = t
            rev = bool(getattr(self.cfg, "rtty_reverse", False))
            ch.dig = FskMulti(self.ddc_rate(ch.ddc), "auto", rev, rtty=False, amtor=(kind == "NAVTEX"), pactor=False, dsc=(kind == "DSC"))
            ch.dec = ch.dig.stats
            self.channels[ch.id] = ch
            if self.on_info:
                self.on_info(f"Canale fisso {kind} a {f / 1000:.1f} kHz aperto (toni a {f / 1000 - 0.085:.3f} e {f / 1000 + 0.085:.3f} kHz)")
        ch.last_seen = t
        if t - getattr(ch, "fixed_diag", 0.0) >= 15.0:
            ch.fixed_diag = t
            sub = ", ".join(f"{k}: {d.diag()}" for k, d in getattr(ch.dig, "sub", {}).items() if hasattr(d, "diag"))
            if self.on_info:
                self.on_info(f"Canale fisso {kind} {f / 1000:.1f} kHz: segnale {ch.snr:+.0f} dB sul rumore; {sub}")

    def filter_half(self):
        """Semi-larghezza (in bin) del filtro di decodifica CW: larghezza = (2h+1) bin da ~47 Hz."""
        bw = float(getattr(self.cfg, "cw_bw", 150.0))
        return int(np.clip(round((bw / self.df - 1.0) / 2.0), 0, 6))

    def add_manual(self, freq_hz):
        """Apre (o aggancia) un canale CW alla frequenza data anche se non c'e' ancora un segnale:
        resta attivo finche' la finestra di decodifica e' aperta. Restituisce (id, freq) o None."""
        with self.lock:
            if self.avg is None:
                return None
            N = self.N
            b = int(round((freq_hz - self.center) / self.df)) + N // 2
            if not 3 <= b < N - 3:
                return None
            for c in self.channels.values():
                if c.mode == "CW" and abs(c.bin - b) <= 2:
                    c.pinned = True
                    return c.id, c.freq
            ch = Channel(b, self.clock)
            ch.dec = KeyDecoder(self.dt)
            ch.pinned = True
            ch.afc = float(b)
            ch.freq = self.center + (b - N // 2) * self.df
            ch.hi = float(np.sqrt(2.0 * self.avg[b - 1:b + 2].sum()))
            self.channels[ch.id] = ch
            return ch.id, ch.freq

    def pin(self, cid):
        """Tiene vivo un canale (di qualunque modo) finche' c'e' una finestra di decodifica aperta."""
        with self.lock:
            c = self.channels.get(cid)
            if c is not None:
                c.pinned = True
                return c.id, c.freq
        return None

    def unpin(self, cid):
        with self.lock:
            c = self.channels.get(cid)
            if c is not None:
                c.pinned = False
                c.last_seen = self.clock

    def _narrow(self, a, b):
        """Un tono CW e' stretto: a 3-4 bin (140-190 Hz) di distanza lo spettro e' molto piu' basso del picco.
        Rumore, disturbi e fruscio a larga banda sollevano anche i bin vicini e vengono scartati."""
        N = len(a)
        if b < 5 or b > N - 6:
            return True
        side = max(float(a[b - 4:b - 2].mean()), float(a[b + 3:b + 5].mean()))
        return a[b] >= 2.0 * side

    def _afc_update(self, ch, a):
        """AFC: stima fine della frequenza (interpolazione parabolica) filtrata, cosi' il canale
        segue la deriva senza saltare tra i bin quando il segnale e' a riposo.
        Con il tasto alzato (pausa fra i punti) lo spettro e' solo rumore: la stima viene ignorata."""
        b = ch.bin
        nf = self.nf
        if ch.afc is not None and nf is not None:
            thr = 10 ** (self.cfg.detect_db / 10)
            if a[b] < 0.5 * thr * nf[b]:
                return
        y0, y1, y2 = np.log(a[b - 1:b + 2] + 1e-30)
        den = y0 - 2 * y1 + y2
        d = 0.0 if den == 0 else float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
        est = b + d
        if ch.afc is None or abs(est - ch.afc) > 2.5:
            ch.afc = est
        else:
            ch.afc += AFC_GAIN * (est - ch.afc)
        # il bin del canale segue la stima (con isteresi) quando la deriva supera mezzo bin
        nb = int(round(ch.afc))
        if nb != b and 2 <= nb < len(a) - 2 and a[nb] >= 0.6 * a[b]:
            ch.bin = nb

    def _decode(self, P):
        nf = self.nf
        h = self.filter_half()
        for ch in list(self.channels.values()):
            if ch.mode != "CW":
                continue
            b = ch.bin
            lo, hi = max(b - h, 0), min(b + h + 1, P.shape[1])      # filtro di decodifica: 2h+1 bin
            a = np.sqrt(P[:, lo:hi].sum(axis=1))
            top = float(np.partition(a, -3)[-3])
            ch.hi = 0.4 * ch.hi + 0.6 * top if top > ch.hi else 0.985 * ch.hi + 0.015 * top
            n = float(np.sqrt(nf[lo:hi].sum()))
            ch.noise = n
            ch.snr = 20 * np.log10(max(ch.hi, 1e-12) / max(n, 1e-12))
            if ch.hi < 2.0 * n:
                continue
            thi = n + 0.5 * (ch.hi - n)
            tlo = n + 0.35 * (ch.hi - n)
            if float(a.min()) > tlo:                      # tutto il blocco e' "acceso": portante senza manipolazione
                if ch.on_since is None:
                    ch.on_since = self.clock
                elif self.clock - ch.on_since > SPUR_S and not ch.pinned:     # segnale spurio / battimento: non e' CW
                    self._maybe_psk(ch)
                    self.ignored[ch.bin] = self.clock + 120.0
                    self.dead.add(ch.id)
                    continue
            else:
                ch.on_since = None
            # PSK31/63: portante stretta quasi sempre accesa (le inversioni di fase abbassano appena l'inviluppo)
            ch.duty = 0.95 * ch.duty + 0.05 * float((a > tlo).mean())
            ch.duty_n = ch.duty_n + 1 if ch.duty > 0.92 else 0
            if ch.duty_n >= 40 and not ch.pinned:                     # ~4 s di fila
                self._maybe_psk(ch)
                if any(c.mode == "PSK" and abs(c.bin - ch.bin) <= 2 for c in self.channels.values()):
                    self.dead.add(ch.id)
                    continue
                ch.duty_n = 0
            txt = ch.dec.feed(a.tolist(), thi, tlo)
            if txt:
                self._text(ch, txt)

    def _text(self, ch, txt):
        # caratteri spuri: se il canale sembra rumore (qualita' bassa) il testo non viene mostrato
        # ne' usato per gli spot; i contatori continuano ad aggiornarsi
        ch.raw = (ch.raw + txt)[-4000:]
        ch.rawn += len(txt)
        qmin = getattr(self.cfg, "min_quality", 0.0)
        if ch.dec.letters >= 10 and ch.dec.quality < 0.6 * qmin and not ch.pinned:
            self.ignored[ch.bin] = self.clock + 30.0       # blocca il rumore per 30 s
            self.dead.add(ch.id)
        if ch.dec.letters >= 6 and ch.dec.quality < qmin:
            ch.word = ""
            return
        txt = txt.replace("?", "") if ch.dec.valid < 0.8 else txt
        for c in txt:
            ch.text += c
            if c == " ":
                if ch.word:
                    self._finish_word(ch, True)
            else:
                ch.word += c
        ch.text = ch.text[-600:]

    def _finish_word(self, ch, in_text=False):
        """Chiude la parola in corso: se e' un'unione di parole note (CQDX, QRZDE...) la separa."""
        w = ch.word
        ch.word = ""
        pieces = split_word(w) if getattr(self.cfg, "split_words", True) else [w]
        if in_text and len(pieces) > 1 and ch.text.endswith(w + " "):
            ch.text = ch.text[:-(len(w) + 1)] + " ".join(pieces) + " "
        for p in pieces:
            ch.words = (ch.words + [p])[-12:]
            if self.on_word:
                self.on_word(ch, p)

    # ------------------------------------------------------------ modi digitali
    def _dig_modes(self):
        from .bands import mode_on
        c = self.cfg
        return tuple(mode_on(c, k) for k in ("rtty", "psk31", "psk63", "amtor", "pactor"))

    def _frac(self, a, b):
        y0, y1, y2 = np.log(a[b - 1:b + 2] + 1e-30)
        den = y0 - 2 * y1 + y2
        return b + (0.0 if den == 0 else float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5)))

    def _eibi_block(self, f_hz):
        """True se f_hz cade (entro 1 kHz) su un'emissione broadcast EiBi in onda ora: li' PSK/RTTY sono portanti fantasma."""
        if not getattr(self.cfg, "eibi_filter", False):
            return False
        try:
            from .eibi import DB
            return len(DB) > 0 and DB.active_near(f_hz / 1000.0, 1.0)
        except Exception:
            return False

    def _detect_dig(self, a, nf, mx, thr):
        rtty, p31, p63, amtor, pactor = self._dig_modes()
        dsc = bool(getattr(self.cfg, "mode_dsc", False))
        fsk = rtty or amtor or pactor or dsc
        if not (fsk or p31 or p63) or not self.valid_dig.any():
            return
        t, N = self.clock, self.N
        sep = RTTY_SEP_HZ / self.df
        cand = np.where((a / nf > thr) & (a >= mx) & self.valid_dig)[0]
        dig = [c for c in self.channels.values() if c.mode != "CW"]
        used = set()
        # canali digitali esistenti: restano vivi finche' le loro righe sono presenti
        for c in dig:
            lo = c.bin
            hi = c.bin2 if c.bin2 is not None else c.bin
            if getattr(c, "fixed", False):                 # canale fisso: frequenza nota, niente AFC sui bin
                c.last_seen = t
                for b in cand:
                    if lo - 2 <= b <= hi + 2:
                        used.add(int(b))
                continue
            tracked = (c.mode == "RTTY" and self.cfg.afc and getattr(c.dig, "fine_offset", lambda: None)() is not None)
            tol = 3 if (c.mode == "RTTY" and self.cfg.afc) else 1          # RTTY con AFC: il segnale puo' aver saltato di qualche bin
            ok = tracked or any(abs(int(b) - lo) <= tol for b in cand) or any(abs(int(b) - hi) <= tol for b in cand)
            if ok:
                c.last_seen = t
                if tracked:
                    self._rtty_fine(c)
                elif c.mode == "RTTY":
                    if self.cfg.afc:                         # AFC: i due toni seguono la deriva
                        for key in ("bin", "bin2"):
                            bb = getattr(c, key)
                            w = a[bb - 1:bb + 2]
                            nb = bb + int(np.argmax(w)) - 1
                            if nb != bb and a[nb] > 1.1 * a[bb] and 3 <= nb < N - 3:
                                setattr(c, key, nb)
                        fl, fh = self._frac(a, c.bin), self._frac(a, c.bin2)
                        pl, ph = float(a[c.bin]), float(a[c.bin2])
                        sepb = getattr(c, "sepb", None) or (fh - fl)
                        if pl > 5.0 * ph:                    # solo il tono basso (riposo): il centro e' mezza distanza sopra
                            c.afc = fl + 0.5 * sepb
                        elif ph > 5.0 * pl:
                            c.afc = fh - 0.5 * sepb
                        else:
                            c.afc = 0.5 * (fl + fh)
                            c.sepb = fh - fl
                        self._rtty_fine(c)
                    else:
                        c.freq = self.center + (c.afc - N // 2) * self.df
                else:
                    if self.cfg.afc:
                        self._afc_update(c, a)
                    c.freq = self.center + (c.afc - N // 2) * self.df
            for b in cand:
                if lo - 2 <= b <= hi + 2:
                    used.add(int(b))
        if len(dig) >= MAX_DIG:
            return
        for b in cand:
            b = int(b)
            if b in used or any(abs(b - k) <= 2 for k in self.ignored):
                continue
            if self._eibi_block(self.center + (b - N // 2) * self.df):
                continue                               # portante di un'emittente broadcast in onda (EiBi)
            if any(c.mode != "CW" and c.bin - 2 <= b <= (c.bin2 if c.bin2 is not None else c.bin) + 2
                   for c in self.channels.values()):
                continue
            pair = None
            shift = RTTY_SEP_HZ
            if fsk:
                for S in RTTY_SHIFTS:
                    if S != RTTY_SEP_HZ and not rtty:
                        continue                       # AMTOR e PACTOR solo a 170 Hz
                    for k in (int(np.floor(S / self.df)), int(np.ceil(S / self.df))):
                        q = b + k
                        if q + 2 >= N or not self.valid_dig[q]:
                            continue
                        r = a[q] / max(a[b], 1e-30)
                        if (a[q] / nf[q] > 0.5 * thr and 0.2 < r < 5.0 and a[q] >= a[q - 1] and a[q] >= a[q + 1]
                                and a[b + 1:q].min() < 0.8 * min(a[b], a[q])):
                            pair = q
                            shift = S
                            break
                    if pair is not None:
                        f1, f2 = self._frac(a, b), self._frac(a, pair)
                        sep = (f2 - f1) * self.df
                        shift = min(RTTY_SHIFTS, key=lambda x: abs(x - sep))
                        if abs(sep - shift) > (40.0 if shift == RTTY_SEP_HZ else 30.0):
                            pair = None
                            continue
                        break
            if pair is not None and shift >= 300.0 and not self._anticorrelated(b, pair, t):
                continue                               # shift largo: due CW vicini non sono RTTY, i toni FSK si alternano
            if pair is not None:
                if not self._confirm("rtty", b):
                    continue
                ch = Channel(b, t)
                ch.mode, ch.bin2 = "RTTY", pair
                ch.shift = shift
                ch.afc = 0.5 * (f1 + f2)
                ch.freq = self.center + (ch.afc - N // 2) * self.df
                ch.dfreq = ch.freq
                ch.ddc = Ddc(self.fs)
                baud = "auto" if getattr(self.cfg, "mode_auto", False) else getattr(self.cfg, "rtty_baud", "auto")
                rev = bool(getattr(self.cfg, "rtty_reverse", False))
                if (amtor or pactor or dsc) and shift == RTTY_SEP_HZ:
                    ch.dig = FskMulti(self.ddc_rate(ch.ddc), baud, rev, rtty, amtor, pactor, dsc=dsc)
                else:
                    ch.dig = RttyDecoder(self.ddc_rate(ch.ddc), baud, rev, shift)
                ch.dec = ch.dig.stats
                self.channels[ch.id] = ch
                for cid in [i for i, c in self.channels.items() if c.mode == "CW" and b - 3 <= c.bin <= pair + 3]:
                    self.channels.pop(cid)
                continue
            if p31 or p63:
                if self.valid_cw[b] and getattr(self.cfg, "mode_cw", True):
                    continue
                if not self._confirm("psk", b):
                    continue
                self._new_psk(b, a, t)

    def _maybe_psk(self, ch):
        """Una portante stretta sempre accesa dentro la zona digitale puo' essere un PSK31/PSK63 (non manipolato come il CW):
        invece di scartarla, la si passa al decoder PSK."""
        _, p31, p63, _, _ = self._dig_modes()
        b = ch.bin
        if not (p31 or p63) or self.avg is None or not (0 <= b < len(self.valid_dig)) or not self.valid_dig[b]:
            return
        if sum(1 for c in self.channels.values() if c.mode != "CW") >= MAX_DIG:
            return
        if any(c.mode != "CW" and c.bin - 2 <= b <= (c.bin2 if c.bin2 is not None else c.bin) + 2
               for c in self.channels.values()):
            return
        self._new_psk(b, self.avg, self.clock)

    def _new_psk(self, b, a, t):
        """Apre un canale PSK31/PSK63 sul bin b (spettro mediato a)."""
        _, p31, p63, _, _ = self._dig_modes()
        bauds = tuple(x for x, on in ((31.25, p31), (62.5, p63)) if on)
        if not bauds:
            return None
        ch = Channel(b, t)
        ch.mode = "PSK"
        ch.afc = self._frac(a, b)
        ch.freq = self.center + (ch.afc - self.N // 2) * self.df
        ch.ddc = Ddc(self.fs)
        ch.dig = PskMulti(self.ddc_rate(ch.ddc), bauds)
        ch.dec = ch.dig.stats
        self.channels[ch.id] = ch
        return ch

    def _anticorrelated(self, b1, b2, t):
        """True se le potenze dei due toni (frame da 5 ms dell'ultimo blocco) si alternano come in una FSK."""
        P = getattr(self, "_Pcur", None)
        if P is None or P.shape[0] < 8:
            return False
        x = P[:, b1 - 1:b1 + 2].sum(axis=1)
        y = P[:, b2 - 1:b2 + 2].sum(axis=1)
        if x.std() < 1e-30 or y.std() < 1e-30:
            return False
        m = np.maximum(x / max(float(np.percentile(x, 90)), 1e-30), y / max(float(np.percentile(y, 90)), 1e-30))
        low = float((m < 0.2).mean())                  # frame in cui NESSUN tono e' acceso: in una FSK non ce ne sono
        x = x - x.mean()
        y = y - y.mean()
        cur = np.array([float(x @ x), float(y @ y), float(x @ y), low]) / np.array([len(x), len(x), len(x), 1.0])
        d = self.__dict__.setdefault("_pcorr", {})
        for k in [k for k, v in d.items() if t - v[1] > 3.0]:
            del d[k]
        key = next((k for k in d if abs(k[0] - b1) <= 1 and abs(k[1] - b2) <= 1), (b1, b2))
        e = d.get(key)
        acc = cur if e is None else 0.85 * e[0] + 0.15 * cur          # covarianze mediate su ~1,5 s
        n = 1 if e is None else e[2] + 1
        d[key] = (acc, t, n)
        r = acc[2] / max(float(np.sqrt(acc[0] * acc[1])), 1e-30)
        return r < -0.6 and acc[3] < 0.05 and n >= 10

    def _rtty_fine(self, c):
        """AFC fine dell'RTTY: il decoder misura i due toni in banda base (~1 Hz) e il DDC li segue; lo spettro
        a 47 Hz per bin serve solo a trovare il segnale e a non perderlo. Quando i toni sono misurati la loro
        frequenza comanda: i bin del canale vengono riallineati ad essa."""
        N = self.N
        fo = getattr(c.dig, "fine_offset", lambda: None)()
        if fo is None:                                   # toni non ancora misurati: si usa la stima a bin
            coarse = self.center + (c.afc - N // 2) * self.df
            if c.dfreq is None or abs(coarse - c.dfreq) > 8.0:
                getattr(c.dig, "fine_shift", lambda d: None)(coarse - (c.dfreq if c.dfreq is not None else coarse))
                c.dfreq = coarse
            c.freq = c.dfreq
            return
        if abs(fo) > 25.0:                               # ricentra il DDC sui toni
            c.dig.fine_shift(fo)
            c.dfreq += fo
            fo = c.dig.fine_offset() or 0.0
        c.freq = c.dfreq + fo
        c.shift = getattr(c.dig, "shift", c.shift)       # lo shift puo' essere stato corretto dal decoder
        half = 0.5 * c.shift / self.df
        mid = (c.freq - self.center) / self.df + N // 2   # bin frazionario del centro
        c.afc = mid
        c.bin, c.bin2 = int(round(mid - half)), int(round(mid + half))

    @staticmethod
    def ddc_rate(ddc):
        return ddc.fs2

    @staticmethod
    def _periodic(txt, n=60):
        """True se il testo recente e' (quasi) periodico con periodo <= 6 caratteri (RRRR, RYRY...): tipico dei falsi
        agganci AMTOR/SITOR sulle code di un segnale forte o su un tono fisso; un testo vero ha molti caratteri diversi."""
        s = txt[-n:]
        if len(s) < n:
            return False
        if len(set(s)) <= 3:
            return True
        return any(sum(1 for i in range(p, len(s)) if s[i] == s[i - p]) >= 0.93 * (len(s) - p) for p in range(1, 7))

    def _drop_info(self, c, why):
        """Scrive nel Log perche' un canale digitale (AMTOR/NAVTEX/RTTY...) e' stato scartato."""
        if self.on_info:
            self.on_info(f"Scartato {c.mode_label} a {c.freq / 1000:.2f} kHz: {why}; testo: {c.raw[-40:]!r}")

    def _ghost(self, c):
        """Canale AMTOR/SITOR/NAVTEX 'fantasma': testo periodico o troppo poche lettere plausibili dopo il tempo di prova."""
        lab = c.mode_label
        if not (lab.startswith("AMTOR") or lab == "NAVTEX"):
            return False
        return self._periodic(c.raw) or (c.rawn >= 60 and c.pl < 0.7)

    def _check_dig(self, t):
        """Scarta i canali digitali che non producono testo plausibile (rumore, portanti, CW)."""
        for cid, c in list(self.channels.items()):
            if c.mode == "CW" or c.pinned:
                continue
            age = t - c.since
            locked = getattr(c.dig, "is_locked", lambda: False)()
            if c.mode_label == "DSC":                       # chiamate rare: il canale vive finche' ci sono i toni
                continue
            nav = c.mode_label == "NAVTEX"                  # frequenza NAVTEX scelta dall'utente: piu' tolleranza
            if not nav and c.mode == "RTTY" and getattr(self.cfg, "mode_amtor", False):
                from .bands import navtex_of
                # su una frequenza NAVTEX il canale resta in prova anche prima dell'aggancio di fase SITOR-B
                nav = navtex_of(c.freq, 0.7) is not None
            if not nav and self._ghost(c):
                for k in range(-6, 7):                      # i falsi agganci nascono a grappoli attorno a un segnale forte
                    self.ignored[c.bin + k] = t + 60.0
                self._drop_info(c, "testo periodico o poche lettere plausibili")
                self.channels.pop(cid)
                continue
            lim = 120.0 if nav else 20.0 if locked and c.mode_label.startswith("AMTOR") else 60.0 if locked else 12.0
            if c.nch < 4 and age > lim:
                self.ignored[c.bin] = t + 30.0
                self._drop_info(c, f"nessun testo in {age:.0f} s")
                self.channels.pop(cid)
            elif c.nch >= 4 and c.rawn >= 12 and c.pl < (0.35 if nav else 0.55):
                self.ignored[c.bin] = t + 30.0
                self._drop_info(c, "troppi caratteri non plausibili")
                self.channels.pop(cid)

    def _feed_dig(self, seg):
        for c in [c for c in self.channels.values() if c.mode != "CW"]:
            try:
                bb = c.ddc.feed(seg, (c.dfreq if c.dfreq is not None else c.freq) - self.center)
                txt = c.dig.feed(bb)
            except Exception:
                import traceback
                traceback.print_exc()
                continue
            b0, b1 = c.bin, (c.bin2 if c.bin2 is not None else c.bin)
            pw = float(self.avg[b0 - 1:b1 + 2].sum()) if self.avg is not None else 0.0
            nz = float(self.nf[b0 - 1:b1 + 2].sum()) if self.nf is not None else 1.0
            c.snr = 10 * np.log10(max(pw / max(nz, 1e-30) - 1.0, 1e-3))
            c.noise = nz
            c.hi = pw
            if txt:
                self._text_dig(c, txt)
            lab = c.mode_label
            if lab != getattr(c, "last_label", None) and lab not in ("RTTY", "PSK") and c.nch >= 8 and not self._ghost(c):
                c.last_label = lab
                if self.on_info:
                    self.on_info(f"Riconosciuto {lab} a {c.freq / 1000:.2f} kHz")
            c.dec.q = max(0.0, min(1.0, c.dec.q * (0.3 + 0.7 * c.pl)))

    def _text_dig(self, ch, txt):
        txt = txt.upper()
        for c in txt:
            ch.pl = 0.97 * ch.pl + 0.03 * (1.0 if plausible(c) else 0.0)
            if plausible(c) and c != " ":
                ch.nch += 1
        ch.raw = (ch.raw + txt)[-4000:]
        ch.rawn += len(txt)
        ch.text = (ch.text + txt)[-600:]
        for c in txt:
            if c == " ":
                if ch.word:
                    ch.words = (ch.words + [ch.word])[-12:]
                    if self.on_word:
                        self.on_word(ch, ch.word)
                    ch.word = ""
            elif plausible(c):
                ch.word += c

    def debug(self):
        with self.lock:
            if self.avg is None or self.nf is None:
                return dict(blocks=self.blk, channels=0, peak_db=None)
            r = (self.avg / np.maximum(self.nf, 1e-20))[self.valid]
            return dict(blocks=self.blk, channels=len(self.channels),
                        peak_db=float(10 * np.log10(max(float(r.max()), 1e-12))))

    # ------------------------------------------------------------- snapshot
    def snapshot(self):
        with self.lock:
            if self.avg is None:
                return None
            spec = (10 * np.log10(self.avg / self.norm + 1e-20)).astype(np.float32)
            chans = [dict(id=c.id, freq=c.freq, snr=c.snr, wpm=c.wpm, text=c.text[-600:],
                          call=c.call, calls=dict(sorted(c.call_hits.items(), key=lambda kv: -kv[1])[:4]), good=c.dec.quality if c.dec else 0.0,
                          raw=c.raw[-1500:], rawn=c.rawn, mode=c.mode_label,
                          drift=c.freq - (c.freq0 if c.freq0 is not None else c.freq),
                          ndb=getattr(c, "ndb_carrier", None),
                          scope=(c.dig.scope() if c.mode == "RTTY" and c.dig is not None and hasattr(c.dig, "scope") else None))
                     for c in self.channels.values()]
            if self.ranges is None:
                ranges = None
            else:
                ranges = sorted(list(self.ranges) + list(self.ranges_dig))
        return dict(spec=spec, center=self.center, fs=self.fs, N=self.N, df=self.df,
                    ranges=ranges, channels=chans)
