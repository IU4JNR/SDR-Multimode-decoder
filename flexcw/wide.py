"""Decodificatori a larga banda: RDS (Wide FM, 87.5-108 MHz) e ACARS (VHF aeronautico, ~118-137 MHz).

Lavorano sul flusso IQ gia' decimato (~192 kHz) attorno alla frequenza centrale di SDRconnect, in un thread
a parte, e producono "voci" (dict) per la scheda ACARS/RDS:  kind, key, time, freq_khz, id, text, ok.
"""
import math
import queue
import threading
import time

import numpy as np

# ------------------------------------------------------------------------------------------ utilita'


def kaiser_lp(fc, fs, taps, beta=8.0):
    """FIR passa-basso a fase lineare (finestra di Kaiser), guadagno unitario in continua."""
    n = np.arange(taps) - (taps - 1) / 2.0
    h = np.sinc(2.0 * fc / fs * n) * np.kaiser(taps, beta)
    return (h / h.sum()).astype(np.float64)


class Decimating:
    """FIR + decimazione (calcola solo le uscite necessarie). Funziona su reali o complessi."""

    def __init__(self, h, d):
        self.h, self.d = np.asarray(h, np.float64), int(d)
        self.buf = np.zeros(0, np.complex128)

    def feed(self, x):
        buf = np.concatenate([self.buf, np.asarray(x, np.complex128)])
        n, d = len(self.h), self.d
        if len(buf) < n:
            self.buf = buf
            return np.zeros(0, np.complex128)
        count = (len(buf) - n) // d + 1
        w = np.lib.stride_tricks.sliding_window_view(buf, n)[::d][:count]
        y = w @ self.h[::-1]
        self.buf = buf[count * d:]
        return y


class Resampler:
    """Ricampionamento lineare a frequenza fissa (segnale gia' filtrato e sovracampionato)."""

    def __init__(self, fs_in, fs_out):
        self.step = fs_in / fs_out
        self.pos = 0.0
        self.skip = 0                      # campioni da scartare al prossimo blocco (rapporto > 2)
        self.buf = np.zeros(0, np.complex128)

    def feed(self, x):
        x = np.asarray(x, np.complex128)
        if self.skip:
            cut = min(self.skip, len(x))
            x = x[cut:]
            self.skip -= cut
        buf = np.concatenate([self.buf, x])
        if len(buf) < 2 or self.pos > len(buf) - 1:
            self.buf = buf
            return np.zeros(0, np.complex128)
        n_out = int(np.floor((len(buf) - 1 - self.pos) / self.step)) + 1
        idx = self.pos + self.step * np.arange(n_out)
        i0 = np.minimum(np.floor(idx).astype(int), len(buf) - 2)
        fr = idx - i0
        y = buf[i0] * (1.0 - fr) + buf[i0 + 1] * fr
        newpos = self.pos + self.step * n_out
        drop = int(np.floor(newpos))
        if drop > len(buf):
            self.skip = drop - len(buf)
            self.buf = buf[len(buf):]
        else:
            self.buf = buf[drop:]
        self.pos = newpos - drop
        return y


# ------------------------------------------------------------------------------------------ RDS
RDS_GEN = 0x5B9
RDS_OFFSETS = {"A": 0x0FC, "B": 0x198, "C": 0x168, "C'": 0x350, "D": 0x1B4}
RDS_NEXT = {"A": ("B",), "B": ("C", "C'"), "C": ("D",), "C'": ("D",), "D": ("A",)}
PTY_EU = ["Nessuno", "Notizie", "Attualita'", "Informazione", "Sport", "Educazione", "Drammi", "Cultura", "Scienza",
          "Varie", "Pop", "Rock", "Easy listening", "Classica leggera", "Classica", "Altra musica", "Meteo",
          "Economia", "Bambini", "Sociale", "Religione", "Phone-in", "Viaggi", "Tempo libero", "Jazz", "Country",
          "Musica nazionale", "Oldies", "Folk", "Documentari", "Test allarme", "Allarme"]


def rds_syndrome(word26):
    """Resto della divisione del blocco di 26 bit per g(x): vale l'offset word se il blocco e' valido."""
    r = word26
    for i in range(25, 9, -1):
        if (r >> i) & 1:
            r ^= RDS_GEN << (i - 10)
    return r


def rds_block(info16, offset):
    """Costruisce un blocco di 26 bit: informazione + checkword (resto di info*x^10 piu' offset)."""
    r = info16 << 10
    for i in range(25, 9, -1):
        if (r >> i) & 1:
            r ^= RDS_GEN << (i - 10)
    return (info16 << 10) | ((r & 0x3FF) ^ offset)


class RdsGroups:
    """Sincronizzazione di blocco/gruppo e decodifica dei gruppi RDS (0A/0B nome stazione, 2A/2B RadioText)."""

    def __init__(self, on_info):
        self.on_info = on_info
        self.reg = 0
        self.nbits = 0
        self.synced = False
        self.expect = None
        self.bad = 0
        self.pending = None          # (bit_count, tipo) primo blocco visto in ricerca
        self.count = 0
        self.blocks = []             # blocchi del gruppo in costruzione
        self.pi = None
        self.ps = [" "] * 8
        self.ps_seen = set()
        self.rt = [" "] * 64
        self.rt_ab = None
        self.rt_seen = set()
        self.pty = None
        self.groups = 0
        self.good_blocks = 0

    def reset(self):
        self.__init__(self.on_info)

    def push(self, bit):
        self.reg = ((self.reg << 1) | bit) & 0x3FFFFFF
        self.nbits += 1
        self.count += 1
        if self.nbits < 26:
            return
        if not self.synced:
            s = rds_syndrome(self.reg)
            typ = next((k for k, v in RDS_OFFSETS.items() if v == s), None)
            if typ is None:
                return
            if self.pending and self.count - self.pending[0] == 26 and typ in RDS_NEXT[self.pending[1]]:
                self.synced, self.bad, self.blocks = True, 0, []
                self.count = 0
                self._block(typ, self.reg)
            else:
                self.pending = (self.count, typ)
            return
        if self.count < 26:
            return
        self.count = 0
        s = rds_syndrome(self.reg)
        want = self.expect
        typ = next((k for k in want if RDS_OFFSETS[k] == s), None)
        if typ is None:
            self.bad += 1
            self.good_blocks = 0
            self.blocks = []
            self.expect = self._after_bad()
            if self.bad >= 6:
                self.synced, self.pending, self.nbits = False, None, 0
            return
        self.bad = 0
        self._block(typ, self.reg)

    def _after_bad(self):
        # senza informazione sul blocco perso si prosegue con il ciclo A,B,C,D
        order = ["A", "B", "C", "D"]
        cur = self.expect[0]
        cur = "C" if cur == "C'" else cur
        return RDS_NEXT[order[(order.index(cur) + 1) % 4]]

    def _block(self, typ, reg):
        info = reg >> 10
        self.expect = RDS_NEXT[typ]
        self.good_blocks += 1
        if typ == "A":
            self.blocks = [info]
            self.pi = info
        elif typ == "B" and len(self.blocks) == 1:
            self.blocks.append(info)
        elif typ in ("C", "C'") and len(self.blocks) == 2:
            self.blocks.append(info)
            self.c_prime = typ == "C'"
        elif typ == "D" and len(self.blocks) == 3:
            self.blocks.append(info)
            self._group(self.blocks)
            self.blocks = []
        else:
            self.blocks = []

    def _group(self, g):
        pi, b, c, d = g
        self.groups += 1
        gtype, ver = (b >> 12) & 0xF, (b >> 11) & 1
        self.pty = (b >> 5) & 0x1F
        changed = False
        if gtype == 0:
            seg = b & 3
            chars = [chr(d >> 8) if 0x20 <= (d >> 8) < 0x7F else " ", chr(d & 255) if 0x20 <= (d & 255) < 0x7F else " "]
            new = self.ps[2 * seg:2 * seg + 2]
            if new != chars:
                self.ps[2 * seg:2 * seg + 2] = chars
                changed = True
            self.ps_seen.add(seg)
        elif gtype == 2:
            ab = (b >> 4) & 1
            if self.rt_ab is not None and ab != self.rt_ab:
                self.rt, self.rt_seen = [" "] * 64, set()          # testo nuovo: azzera
            self.rt_ab = ab
            seg = b & 0xF
            if ver == 0:
                pairs = [c >> 8, c & 255, d >> 8, d & 255]
                pos = seg * 4
            else:
                pairs = [d >> 8, d & 255]
                pos = seg * 2
            for i, ch in enumerate(pairs):
                if pos + i < 64:
                    self.rt[pos + i] = "\r" if ch == 0x0D else (chr(ch) if 0x20 <= ch < 0x7F else " ")
            self.rt_seen.add(seg)
            changed = True
        if changed or self.groups % 20 == 1:
            self.on_info(self.snapshot())

    def snapshot(self):
        ps = "".join(self.ps)
        rt = "".join(self.rt)
        if "\r" in rt:
            rt = rt.split("\r")[0]
        return dict(pi=self.pi, ps=ps.strip() if len(self.ps_seen) >= 2 else "", ps_full=len(self.ps_seen) >= 4,
                    rt=rt.strip(), pty=self.pty, groups=self.groups)


class RdsDecoder:
    """Da IQ complesso centrato sulla stazione (frequenza fs) a gruppi RDS."""

    def __init__(self, fs, on_info):
        self.fs = float(fs)
        self.groups = RdsGroups(on_info)
        self.fm_lp = Decimating(kaiser_lp(min(78000.0, 0.46 * fs), fs, 33, 6.0), 1)
        self.prev = 0j
        self.phi = 0.0
        d1 = max(1, int(round(fs / 24000.0)))
        self.d1 = d1
        self.dec = Decimating(kaiser_lp(2800.0, fs, 4 * int(fs / 1500.0) | 1, 7.0), d1)
        self.rs = Resampler(fs / d1, 9500.0)
        self.theta, self.freq = 0.0, 0.0                    # Costas
        self.buf = np.zeros(0, np.float64)
        self.E = np.zeros(8)
        self.lastbit = 0
        self.n_bits = 0
        self.amp = 1e-9
        self.snr_pwr = 0.0

    def feed(self, x):
        x = self.fm_lp.feed(np.asarray(x, np.complex128))
        if len(x) < 2:
            return
        z = x * np.conj(np.concatenate([[self.prev], x[:-1]]))
        self.prev = x[-1]
        mpx = np.angle(z) * (self.fs / (2 * math.pi))               # frequenza istantanea (Hz)
        n = len(mpx)
        ph = self.phi + 2 * math.pi * 57000.0 / self.fs * np.arange(n)
        self.phi = (self.phi + 2 * math.pi * 57000.0 / self.fs * n) % (2 * math.pi)
        y = self.dec.feed(mpx * np.exp(-1j * ph))
        y = self.rs.feed(y) if len(y) else y
        if len(y):
            self._costas(y)

    def _costas(self, y):
        out = np.empty(len(y))
        th, fr = self.theta, self.freq
        a, b = 0.03, 0.03 * 0.03 / 4.0
        amp = self.amp
        for i, v in enumerate(y):
            s = v * complex(math.cos(-th), math.sin(-th))
            amp += 0.001 * (abs(s) - amp)
            err = s.real * s.imag / (amp * amp + 1e-12)
            err = max(-1.0, min(1.0, err))
            fr += b * err
            th += fr + a * err
            out[i] = s.real
        self.theta, self.freq, self.amp = th % (2 * math.pi), fr, amp
        self.buf = np.concatenate([self.buf, out])
        self._bits()

    def _bits(self):
        buf = self.buf
        pos = 0
        E = self.E
        while len(buf) - pos >= 24:
            seg = buf[pos:pos + 24]
            m = np.array([seg[p:p + 4].sum() - seg[p + 4:p + 8].sum() for p in range(8)])
            E *= 0.995
            E += np.abs(m)
            best = int(np.argmax(E))
            d = best if best <= 4 else best - 8
            if d != 0 and E[best] > 1.3 * E[0]:
                step = 1 if d > 0 else -1
                pos += step
                E[:] = np.roll(E, -step)
                continue
            bit = 1 if m[0] > 0 else 0
            self.groups.push(bit ^ self.lastbit)                   # decodifica differenziale
            self.lastbit = bit
            self.n_bits += 1
            pos += 8
        self.buf = buf[pos:]


# ------------------------------------------------------------------------------------------ ACARS
ACARS_SYNC = [0x16, 0x16, 0x01]


def acars_crc(data, crc=0):
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc & 0xFFFF


def parity_ok(b):
    return bin(b & 0xFF).count("1") & 1 == 1


def add_parity(c):
    c &= 0x7F
    return c | (0x80 if bin(c).count("1") % 2 == 0 else 0)


def acars_build(mode, addr, ack, label, bid, text):
    """Bit (0/1) del messaggio ACARS completo, byte trasmessi LSB per primo."""
    body = [ord(mode)] + [ord(ch) for ch in addr.ljust(7, ".")[:7]] + [ord(ack)] + [ord(ch) for ch in label[:2]] \
        + [ord(bid)]
    if text:
        body += [0x02] + [ord(ch) for ch in text[:220]] + [0x03]
    else:
        body += [0x03]
    chars = [add_parity(c) for c in body]
    crc = acars_crc(chars)
    raw = [0xFF] * 2 + [add_parity(0x2B), add_parity(0x2A), 0x16, 0x16, 0x01] + chars \
        + [crc & 0xFF, crc >> 8, 0x7F]
    bits = []
    for b in raw:
        bits += [(b >> i) & 1 for i in range(8)]
    return bits


class AcarsFramer:
    """Cerca SYN SYN SOH nel flusso di bit e interpreta il messaggio."""

    PATTERN = [(b >> i) & 1 for b in ACARS_SYNC for i in range(8)]
    MAX_BYTES = 270

    def __init__(self, on_msg):
        self.on_msg = on_msg
        self.win = []
        self.frame = None
        self.bytes = []
        self.n = 0

    def push(self, bit):
        if self.frame is not None:
            self.frame.append(bit)
            if len(self.frame) % 8:
                return
            v = 0
            for k in range(8):
                v |= self.frame[-8 + k] << k
            self.bytes.append(v)
            nb = len(self.bytes)
            if v == 0x7F and nb >= 16 and (self.bytes[-4] & 0x7F) in (0x03, 0x17):
                self._parse(self.bytes)
                self.frame = None
            elif nb >= self.MAX_BYTES:
                self.frame = None
            return
        self.win.append(bit)
        if len(self.win) > 24:
            del self.win[0]
        if self.win == self.PATTERN:
            self.frame, self.bytes, self.win = [], [], []

    def _parse(self, by):
        try:
            body, bcs = by[:-3], by[-3:-1]
            perr = sum(0 if parity_ok(c) else 1 for c in body)
            chars = [c & 0x7F for c in body]
            crc_ok = any(acars_crc(seq + bcs) == 0 for seq in (body, [0x01] + body, chars, [0x01] + chars))
            if not crc_ok and perr:
                return
            mode = chr(chars[0])
            addr = "".join(chr(c) for c in chars[1:8]).strip(".")
            label = "".join(chr(c) if 0x20 <= c < 0x7F else "?" for c in chars[9:11])
            bid = chr(chars[11]) if 0x20 <= chars[11] < 0x7F else "?"
            text = ""
            if chars[12] == 0x02:
                text = "".join(chr(c) if 0x20 <= c < 0x7F else " " for c in chars[13:-1])
            self.n += 1
            self.on_msg(dict(mode=mode, reg=addr, ack=chars[8], label=label, block=bid, text=text.strip(),
                             crc_ok=crc_ok, parity_errors=perr, final=(chars[-1] == 0x03)))
        except IndexError:
            return


class AcarsChannel:
    """Un canale AM: dal IQ complesso a banda base (fs) ai messaggi ACARS."""

    FA = 19200.0

    def __init__(self, fs, offset_hz, on_msg):
        self.fs, self.off = float(fs), float(offset_hz)
        self.phi = 0.0
        d1 = max(1, int(round(fs / 24000.0)))
        self.dec = Decimating(kaiser_lp(6000.0, fs, 4 * int(fs / 6000.0) | 1 if fs >= 96000 else 31, 6.0), d1)
        self.fs1 = fs / d1
        self.rs = Resampler(self.fs1, self.FA)
        self.hp = 0.0
        self.mix = 0.0
        self.lp = Decimating(kaiser_lp(1400.0, self.FA, 129, 6.0), 1)
        self.t = 0
        self.E = np.zeros(8)
        self.buf = np.zeros(0)
        self.lastsym = 0
        self.frm = [AcarsFramer(on_msg), AcarsFramer(on_msg)]      # NRZI "no cambio=1" e polarita' opposta
        self.carrier = 0.0

    def feed(self, x):
        n = len(x)
        ph = self.phi + 2 * math.pi * (-self.off) / self.fs * np.arange(n)
        self.phi = (self.phi + 2 * math.pi * (-self.off) / self.fs * n) % (2 * math.pi)
        y = self.dec.feed(np.asarray(x, np.complex128) * np.exp(1j * ph))
        if len(y) == 0:
            return
        env = np.abs(y)
        self.carrier = float(np.mean(env))
        env = env - np.mean(env)
        a = self.rs.feed(env.astype(np.complex128)).real
        if len(a) == 0:
            return
        tt = self.t + np.arange(len(a))
        self.t += len(a)
        z = a * np.exp(-1j * 2 * math.pi * 1800.0 / self.FA * tt)
        z = self.lp.feed(z)
        if len(z) < 2:
            return
        # il filtro ritarda: la fase dei bit viene ritrovata comunque dal tracciamento
        prev = getattr(self, "_zp", 0j)
        zz = z * np.conj(np.concatenate([[prev], z[:-1]]))
        self._zp = z[-1]
        f = np.angle(zz)
        self.buf = np.concatenate([self.buf, f])
        self._bits()

    def _bits(self):
        buf, pos, E = self.buf, 0, self.E
        while len(buf) - pos >= 24:
            seg = buf[pos:pos + 24]
            m = np.array([seg[p:p + 8].sum() for p in range(8)])
            E *= 0.99
            E += np.abs(m)
            best = int(np.argmax(E))
            d = best if best <= 4 else best - 8
            if d != 0 and E[best] > 1.25 * E[0]:
                step = 1 if d > 0 else -1
                pos += step
                E[:] = np.roll(E, -step)
                continue
            sym = 1 if m[0] > 0 else 0
            same = 1 if sym == self.lastsym else 0
            self.lastsym = sym
            self.frm[0].push(same)
            self.frm[1].push(1 - same)
            pos += 8
        self.buf = buf[pos:]


# ------------------------------------------------------------------------------------------ motore
FM_LO, FM_HI = 87_500_000.0, 108_000_000.0
AIR_LO, AIR_HI = 117_975_000.0, 137_000_000.0


class WideEngine:
    """Riceve il flusso IQ (tutti i campioni) e lo elabora in un thread: RDS e ACARS secondo la configurazione.

    tuning() -> (centro_Hz, vfo_Hz o None). on_item(dict) riceve le voci da mostrare."""

    def __init__(self, fs, cfg, tuning, on_item, log=lambda m: None):
        self.fs, self.cfg, self.tuning, self.on_item, self.log = float(fs), cfg, tuning, on_item, log
        self.q = queue.Queue(maxsize=200)           # 1.11: coda piu' ampia (picchi di carico del PC)
        self.dropped = 0             # blocchi IQ scartati perche' l'elaborazione era in ritardo
        self.hfdl_cz, self.hfdl_order = None, []
        self.running = False
        self.thread = None
        self.rds = None
        self.rds_station = None
        self.rds_center = None
        self.ac = {}                 # frequenza canale (Hz) -> AcarsChannel
        self.ac_center = None
        self.items = {}
        self.stats = dict(rds_bits=0, rds_groups=0, acars=0, blocks=0)
        self._warned = False
        self._scan_n = 0
        self.ch_power = {}
        self.vdl = None
        self.vdl_key = None
        self.pkt = None
        self.pkt_key = None
        self.wspr = None
        self.wspr_key = None
        self.hfp = None
        self.hfp_key = None
        self.hfdl = None
        self.hfdl_key = None
        self.hfdl_multi = {}
        self.hfdl_inv = {}
        self.hfdl_mkey = None
        self.ts = {}                 # segnali orari: nome -> (LfDownconverter, TimeSigDecoder, offset)
        self._ts_warn = {}

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass

    def feed(self, iq):
        if not (self.cfg.mode_rds or self.cfg.mode_acars or getattr(self.cfg, 'mode_vdl2', False)
                or getattr(self.cfg, 'mode_packet', False) or getattr(self.cfg, 'mode_wspr', False)
                or getattr(self.cfg, 'mode_hfpacket', False) or getattr(self.cfg, 'mode_hfdl', False)
                or getattr(self.cfg, 'mode_dcf77', False) or getattr(self.cfg, 'mode_msf', False)):
            return
        try:
            self.q.put_nowait(np.asarray(iq, np.complex64))
        except queue.Full:
            self.dropped += 1         # in ritardo: scarta (meglio perdere un blocco che bloccare il flusso)

    def _run(self):
        while self.running:
            try:
                x = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            if x is None:
                return
            try:
                self.process(x)
            except Exception as e:              # un errore di decodifica non deve fermare il programma
                self.log(f"Decodifica RDS/ACARS: {type(e).__name__}: {e}")
                self.rds, self.ac = None, {}

    # --------------------------------------------------------------- elaborazione
    def process(self, x):
        center, vfo = self.tuning()
        if center is None:
            return
        self.stats["blocks"] += 1
        if self.cfg.mode_rds:
            self._rds(x, center, vfo)
        else:
            self.rds = None
        if self.cfg.mode_acars:
            self._acars(x, center)
        else:
            self.ac = {}
        if getattr(self.cfg, "mode_vdl2", False):
            self._vdl2(x, center, vfo)
        else:
            self.vdl = None
        if getattr(self.cfg, "mode_packet", False):
            self._packet(x, center, vfo)
        else:
            self.pkt = None
        if getattr(self.cfg, "mode_hfpacket", False):
            self._hfpacket(x, center, vfo)
        else:
            self.hfp = None
        if getattr(self.cfg, "mode_hfdl", False):
            self._hfdl(x, center, vfo)
        else:
            self.hfdl = None
            self.hfdl_multi, self.hfdl_inv, self.hfdl_mkey = {}, {}, None
        if getattr(self.cfg, "mode_wspr", False):
            self._wspr(x, center, vfo)
        else:
            self.wspr = None
        for kind, flag in (("DCF77", "mode_dcf77"), ("MSF", "mode_msf")):
            if getattr(self.cfg, flag, False):
                self._timesig(kind, x, center)
            else:
                self.ts.pop(kind, None)

    def _timesig(self, kind, x, center):
        """DCF77 (77,5 kHz) e MSF (60 kHz): la portante deve stare dentro la banda IQ; si decodifica da qualunque centro."""
        from .timesig import STATIONS, LfDownconverter, TimeSigDecoder
        st = STATIONS[kind] * 1000.0
        off = st - center
        if abs(off) > self.fs / 2 - 4000.0:
            if self.ts.pop(kind, None) is not None or not self._ts_warn.get(kind):
                self._ts_warn[kind] = True
                self.log(f"{kind}: la portante ({st / 1e3:g} kHz) e' fuori dalla banda IQ (centro {center / 1e3:.1f} kHz)")
            return
        self._ts_warn[kind] = False
        cur = self.ts.get(kind)
        if cur is None:
            dc = LfDownconverter(self.fs, off)
            dec = TimeSigDecoder(kind, dc.fs_o, lambda d, k=kind: self._ts_event(k, d))
            cur = self.ts[kind] = [dc, dec, off]
        elif abs(cur[2] - off) > 1.0:                           # il centro si e' spostato: nuovo oscillatore, stesso decodificatore
            cur[0] = LfDownconverter(self.fs, off)
            cur[2] = off
        cur[1].feed(cur[0].feed(x), time.time())

    def _ts_event(self, kind, d):
        d["time"] = time.time()
        d["freq_khz"] = 0.0
        d["id"] = kind
        d["ok"] = True
        d["key"] = ("TIME", kind)
        d["text"] = d.get("state", "")
        self.on_item(d)

    def _rds(self, x, center, vfo):
        fs = self.fs
        ref = vfo if (vfo is not None and abs(vfo - center) < fs / 2) else center
        st = round(ref / 100000.0) * 100000.0                   # griglia FM di 100 kHz
        if not (FM_LO - 1 <= st <= FM_HI + 1) or abs(st - center) > fs / 2 - 62000.0:
            if self.rds is not None:
                self.rds = None
            if not self._warned and FM_LO <= ref <= FM_HI and fs < 140000:
                self._warned = True
                self.log(f"RDS: frequenza IQ troppo bassa ({fs / 1e3:.0f} kHz), servono almeno ~150 kHz")
            return
        if self.rds is None or self.rds_station != st or self.rds_center is None or abs(self.rds_center - center) > 1.0:
            self.rds_station, self.rds_center = st, center
            self.rds = RdsDecoder(fs, lambda info, st=st: self._rds_info(st, info))
            self.rds_phase = 0.0
        off = st - center
        n = len(x)
        t = np.arange(n)
        ph = self.rds_phase + 2 * math.pi * (-off) / fs * t
        self.rds_phase = (self.rds_phase + 2 * math.pi * (-off) / fs * n) % (2 * math.pi)
        self.rds.feed(x * np.exp(1j * ph))
        self.stats["rds_bits"] = self.rds.n_bits
        self.stats["rds_groups"] = self.rds.groups.groups

    def _rds_info(self, st, info):
        if info["pi"] is None:
            return
        ps = info["ps"]
        key = ("RDS", st)
        bits = [f"PI {info['pi']:04X}"]
        if ps:
            bits.append(f"PS \"{ps}\"")
        if info["pty"] is not None and info["pty"] < len(PTY_EU):
            bits.append(f"PTY {PTY_EU[info['pty']]}")
        if info["rt"]:
            bits.append(f"RT: {info['rt']}")
        text = "  ".join(bits)
        item = dict(kind="RDS", key=key, time=time.time(), freq_khz=st / 1000.0, id=ps or f"{info['pi']:04X}",
                    text=text, ok=True)
        self.items[key] = item
        self.on_item(item)

    def _acars(self, x, center):
        fs = self.fs
        lo, hi = center - fs / 2 + 7000.0, center + fs / 2 - 7000.0
        if self.ac_center is None or abs(self.ac_center - center) > 1.0:
            self.ac, self.ac_center = {}, center
            self._scan_n = 0
        self._scan_n += 1
        if self._scan_n % 8 == 1:                                # ogni tanto cerca i canali con una portante
            self._scan(x, center, lo, hi)
        for f, ch in list(self.ac.items()):
            ch.feed(x)
            self.stats["acars"] = sum(c.frm[0].n + c.frm[1].n for c in self.ac.values())

    def _scan(self, x, center, lo, hi):
        fs = self.fs
        n = min(len(x), 16384)
        if n < 2048:
            return
        w = np.hanning(n)
        sp = np.abs(np.fft.fftshift(np.fft.fft(x[-n:] * w))) ** 2
        fr = center + np.fft.fftshift(np.fft.fftfreq(n, 1.0 / fs))
        noise = float(np.median(sp)) + 1e-30
        wanted = set()
        f = math.ceil(max(lo, AIR_LO) / 25000.0) * 25000.0
        while f <= min(hi, AIR_HI):
            band = (fr > f - 2500) & (fr < f + 2500)
            if band.any() and float(sp[band].sum()) / (band.sum() * noise) > 12.0:       # portante AM presente
                wanted.add(f)
            f += 25000.0
        for f in list(self.ac):
            if f not in wanted:
                del self.ac[f]
        for f in wanted:
            if f not in self.ac:
                self.ac[f] = AcarsChannel(fs, f - center, lambda m, f=f: self._acars_msg(f, m))

    def _vdl2(self, x, center, vfo):
        """VDL Mode 2: un canale da 25 kHz, quello piu' vicino al VFO (griglia dei 25 kHz)."""
        from .vdl2 import Vdl2Channel
        fs = self.fs
        ref = vfo if (vfo is not None and abs(vfo - center) < fs / 2) else center
        ch = round(ref / 25000.0) * 25000.0
        if not (AIR_LO <= ch <= AIR_HI) or abs(ch - center) > fs / 2 - 14000.0 or fs < 60000.0:
            self.vdl = None
            return
        key = (ch, center)
        if self.vdl is None or self.vdl_key != key:
            self.vdl_key = key
            self.vdl = Vdl2Channel(fs, ch - center, lambda r, ch=ch: self._vdl2_msg(ch, r), self.log)
        self.vdl.feed(x)
        self.stats["vdl2"] = self.vdl.stats["frames"]

    def _packet(self, x, center, vfo):
        """Packet AX.25 / APRS 1200 baud sul VFO (solo da 30 MHz in su)."""
        from .packet import PacketChannel
        fs = self.fs
        if vfo is None or vfo < 30e6 or abs(vfo - center) > fs / 2 - 9000.0 or fs < 40000.0:
            self.pkt = None
            return
        key = (center, round(vfo / 50.0))
        if self.pkt is None or self.pkt_key != key:
            self.pkt_key = key
            self.pkt = PacketChannel(fs, vfo - center, lambda t, f=vfo: self._pkt_msg(f, t))
        self.pkt.feed(x)
        self.stats["packet"] = self.pkt.stats["good"]

    def _hfpacket(self, x, center, vfo):
        """Packet HF 300 baud: AFSK 1600/1800 Hz in USB sopra il VFO (sotto 30 MHz)."""
        from .packet import HfPacketChannel
        fs = self.fs
        if vfo is None or vfo >= 30e6 or abs(vfo + 1700.0 - center) > fs / 2 - 700.0 or fs < 8000.0:
            self.hfp = None
            return
        key = (center, round(vfo / 50.0))
        if self.hfp is None or self.hfp_key != key:
            self.hfp_key = key
            self.hfp = HfPacketChannel(fs, vfo - center, lambda t, f=vfo: self._pkt_msg(f, t, "PktHF"))
        self.hfp.feed(x)
        self.stats["hfpacket"] = self.hfp.stats["good"]

    def _hfdl(self, x, center, vfo):
        """HFDL: dial USB = VFO (frequenza assegnata); la portante sta 1440 Hz sopra, segnale di circa 3 kHz.
        Ogni canale ha un gemello che ascolta con gli I/Q invertiti (spettro speculare): decodifica solo quello giusto."""
        from .hfdl import HfdlChannel, HfdlChannelizer, CARRIER_OFFSET_HZ, parse_chans
        fs = self.fs
        chans = parse_chans(getattr(self.cfg, "hfdl_chans", ""))
        if chans:                                                   # piu' canali insieme nella stessa banda IQ
            self.hfdl = None
            if center is None or fs < 10800.0:
                self.hfdl_multi, self.hfdl_inv, self.hfdl_mirror = {}, {}, None
                return
            key = (center, fs, tuple(chans))
            if self.hfdl_mkey != key:
                self.hfdl_mkey = key
                half = fs / 2 - 4500.0                                  # il filtro del canalizzatore occupa +-4,3 kHz
                self.hfdl_multi, self.hfdl_inv, out = {}, {}, []
                order = []
                for k in chans:
                    hz = k * 1000.0
                    if abs(hz + CARRIER_OFFSET_HZ - center) <= half:
                        self.hfdl_multi[k] = HfdlChannel(fs, hz - center, lambda d, f=hz: self._hfdl_msg(f, d), self.log)
                        self.hfdl_inv[k] = HfdlChannel(fs, hz - center, lambda d, f=hz: self._hfdl_msg(f, d, True), self.log, invert=True)
                        order += [(k, False), (k, True)]
                    else:
                        out.append(k)
                # front end condiviso: una FFT per blocco per tutti i canali (e per i loro gemelli a I/Q invertiti)
                self.hfdl_cz = HfdlChannelizer(fs, [(k * 1000.0 - center, inv) for k, inv in order])
                self.hfdl_order = order
                self._hfdl_note = (time.time(), len(self.hfdl_multi), list(out), False)
                # canali "speculari": due canali con portanti simmetriche rispetto al centro IQ (es. 8825 e 8977 con centro
                # 8902,4): il gemello a I/Q invertiti dell'uno sente l'immagine dell'altro -> stesso messaggio su due frequenze
                car = {k: k * 1000.0 + CARRIER_OFFSET_HZ - center for k in self.hfdl_multi}
                self.hfdl_mirror = {k * 1000.0 for k, o in car.items()
                                    if any(k2 != k and abs(o + o2) < 1500.0 for k2, o2 in car.items())}
                self._hfdl_pol = [0, 0]                                 # decodifiche non ambigue: [normali, invertite]
            nt = getattr(self, "_hfdl_note", None)
            if nt is not None and not nt[3] and (nt[1] > 0 or time.time() - nt[0] > 12.0):
                # 1.11: con 0 canali si aspetta la ricentratura del pan prima di scrivere "fuori banda"
                self._hfdl_note = (nt[0], nt[1], nt[2], True)
                self.log(f"HFDL: {nt[1]} canali in ascolto contemporaneo"
                         + (f"; {len(nt[2])} fuori dalla banda IQ ({', '.join(f'{k:g}' for k in nt[2])} kHz)" if nt[2] else ""))
            for (k, inv), d, c in zip(self.hfdl_order, self.hfdl_cz.feed(x), self.hfdl_cz.cfg):
                (self.hfdl_inv if inv else self.hfdl_multi)[k].feed_bb(d, c["resid"])
            self._hfdl_diag(list(self.hfdl_multi.values()) + list(self.hfdl_inv.values()))
            self.stats["hfdl"] = sum(c.stats["good"] for c in list(self.hfdl_multi.values()) + list(self.hfdl_inv.values()))
            self._hfdl_record(x, fs, [(k * 1000.0 - center, k) for k in self.hfdl_multi])
            return
        if self.hfdl_multi:                                         # si arriva da una scelta a piu' canali
            self.hfdl_multi, self.hfdl_inv, self.hfdl_mkey, self.hfdl = {}, {}, None, None
            self.hfdl_mirror = None
        if vfo is None or vfo >= 30e6 or abs(vfo + CARRIER_OFFSET_HZ - center) > fs / 2 - 1600.0 or fs < 10800.0:
            self.hfdl, self.hfdl_inv = None, {}
            now = time.time()
            if now - getattr(self, "_hfdl_warn", 0.0) > 30.0:
                self._hfdl_warn = now
                why = ("manca la frequenza del VFO" if vfo is None else "il VFO e' sopra 30 MHz" if vfo >= 30e6 else
                       "banda IQ troppo stretta (servono almeno 10,8 kHz)" if fs < 10800.0 else
                       f"il segnale (VFO+1440 Hz = {(vfo + CARRIER_OFFSET_HZ) / 1e3:.1f} kHz) e' fuori dalla banda IQ "
                       f"centrata su {center / 1e3:.1f} kHz di +-{(fs / 2 - 1600.0) / 1e3:.1f} kHz")
                self.log("HFDL: nessun canale in ascolto: " + why)
            return
        key = (center, round(vfo / 50.0))
        if self.hfdl is None or self.hfdl_key != key:
            self.hfdl_key = key
            self.hfdl = HfdlChannel(fs, vfo - center, lambda d, f=vfo: self._hfdl_msg(f, d), self.log)
            self.hfdl_inv = {0: HfdlChannel(fs, vfo - center, lambda d, f=vfo: self._hfdl_msg(f, d, True), self.log, invert=True)}
            self.log(f"HFDL: in ascolto su {vfo / 1e3:.3f} kHz (USB), banda IQ {fs / 1e3:g} kS/s; "
                     "ogni 30 s il Log riassume i segnali rilevati")
        self.hfdl.feed(x)
        for ch in self.hfdl_inv.values():
            ch.feed(x)
        self._hfdl_diag([self.hfdl] + list(self.hfdl_inv.values()))
        self.stats["hfdl"] = self.hfdl.stats["good"] + sum(c.stats["good"] for c in self.hfdl_inv.values())
        self._hfdl_record(x, fs, [(vfo - center, vfo / 1000.0)])

    def request_hfdl_rec(self, seconds=60):
        """Chiede la registrazione di `seconds` secondi di segnale HFDL (per la diagnosi); il file e' in %APPDATA%."""
        self.hfdl_rec_req = float(seconds)

    def _hfdl_record(self, x, fs, chans):
        from .hfdl import IqRecorder
        from .config import config_dir
        rec = getattr(self, "hfdl_rec", None)
        if rec is None and getattr(self, "hfdl_rec_req", 0.0) > 0.0 and chans:
            off, khz = chans[0]
            if len(chans) > 1:                                         # piu' canali: quello con la correlazione piu' alta
                allch = {**{k: c for k, c in self.hfdl_multi.items()}}
                off, khz = max(chans, key=lambda t: allch[t[1]].stats["peak"] if t[1] in allch else 0.0)
            import os
            path = os.path.join(config_dir(), time.strftime(f"hfdl_{khz:.0f}kHz_%Y%m%d_%H%M%S.wav"))
            try:
                rec = self.hfdl_rec = IqRecorder(fs, off, self.hfdl_rec_req, path, khz)
                self.log(f"HFDL: registrazione di {self.hfdl_rec_req:g} s su {khz:.0f} kHz in corso: {path}")
            except OSError as e:
                self.log(f"HFDL: registrazione non possibile: {e}")
            self.hfdl_rec_req = 0.0
        if rec is not None:
            rec.feed(x)
            if rec.done:
                self.log(f"HFDL: registrazione salvata ({rec.n / rec.RATE:.0f} s, {rec.n * 8 / 1e6:.1f} MB): {rec.path}")
                self.hfdl_rec = None

    def _hfdl_msg(self, f, d, inv=False):
        mirror = getattr(self, "hfdl_mirror", None)
        if mirror is not None:
            pol = self._hfdl_pol
            if f in mirror:
                # canale con un "speculare" nella stessa finestra: la polarita' si ricava dai canali non ambigui;
                # senza prove si accetta la decodifica normale e si scarta quella a I/Q invertiti (duplicato dell'altro canale)
                if pol[1] >= 2 and pol[0] == 0:
                    if not inv:
                        return
                elif inv:
                    return
            else:
                pol[1 if inv else 0] += 1
                if inv and not (pol[1] >= 2 and pol[0] == 0):
                    return                                              # un'isolata a I/Q invertiti: prima si attende la conferma
        if inv and not getattr(self, "_hfdl_inv_noted", False):
            self._hfdl_inv_noted = True
            self.log("HFDL: segnale decodificato con I/Q INVERTITI (spettro speculare): il flusso IQ del ricevitore e' invertito")
        key = ("HFDL", f, d["time"], d["who"], d["text"][:40])
        extra = f"  [{d['bps']} bit/s{' 2 slot' if d.get('double') else ''}"
        if d.get("snr") is not None:
            extra += f", SNR {d['snr']:.0f} dB"
        extra += "]"
        from .hfdl import find_position
        it = dict(kind="HFDL", key=key, time=d["time"], freq_khz=f / 1000.0, id=d["who"],
                  text=f"{d['kind']}: {d['text']}{extra}", ok=True, gs=d.get("gs"))
        pos = find_position(d["text"])
        if pos:
            it["flight"], it["lat"], it["lon"] = pos
        self.on_item(it)

    def _hfdl_diag(self, chans):
        """Ogni 30 s nel Log: quanti segnali HFDL sono stati rilevati; aiuta a capire se manca il segnale o la decodifica."""
        now = time.time()
        if now - getattr(self, "_hfdl_t", 0.0) < 30.0:
            return
        first = getattr(self, "_hfdl_t", 0.0) == 0.0
        self._hfdl_t = now
        if first:
            return
        tot = dict(detect=0, good=0, bad=0)
        peak = 0.0
        if self.dropped:
            self.log(f"HFDL: elaborazione in ritardo, scartati {self.dropped} blocchi IQ in 30 s: i frame vengono rovinati "
                     "(riduci i canali o la banda IQ)")
            self.dropped = 0
        for c in chans:
            for k in tot:
                tot[k] += c.stats[k]
            peak = max(peak, c.stats["peak"])
            c.stats["peak"] = 0.0
        rates = {}
        for c in chans:
            for rt, v in c.stats.get("rates", {}).items():
                a = rates.setdefault(rt, [0, 0, 0.0])
                a[0] += v[0]; a[1] += v[1]; a[2] += v[2]
            c.stats["rates"] = {}
        if rates:
            self.log("HFDL: frame per velocita' (30 s): " + ", ".join(
                f"{rt} bit/s: {v[0]} ok / {v[1]} FCS errato" + (f" (SNR medio dei frame errati {v[2] / v[1]:.0f} dB)" if v[1] else "")
                for rt, v in sorted(rates.items())))
        fe = [c.stats["ferr"] for c in chans if c.stats.get("ferr")]
        fe_txt = f", scostamento portante {sum(fe) / len(fe):+.0f} Hz" if fe else ""
        if tot["detect"] == 0:
            self.log(f"HFDL: nessun segnale riconosciuto in {len(chans)} canale/i (correlazione massima {peak:.2f}, soglia 0.50). "
                     "Verifica: USB sulla frequenza assegnata, antenna HF, ora del giorno (di notte meglio le bande basse)")
        else:
            self.log(f"HFDL: rilevati {tot['detect']}, decodificati {tot['good']}, FCS errato {tot['bad']} (correlazione massima {peak:.2f}{fe_txt})")

    def _wspr(self, x, center, vfo):
        """WSPR: dial = VFO (USB); i segnali stanno 1400-1600 Hz sopra, centro audio a 1500 Hz."""
        from .wspr import WsprChannel
        fs = self.fs
        dial = vfo if vfo is not None else (getattr(self.cfg, "wspr_dial", 0.0) or None)
        if dial is None or abs(dial + 1500.0 - center) > fs / 2 - 400.0 or fs < 8000.0:
            self.wspr = None
            return
        key = (center, round(dial / 10.0))
        if self.wspr is None or self.wspr_key != key:
            self.wspr_key = key
            self.wspr = WsprChannel(fs, dial + 1500.0 - center, lambda r, d=dial: self._wspr_msg(d, r), self.log)
        self.wspr.feed(x)
        self.stats["wspr"] = self.wspr.stats["spots"]

    def _wspr_msg(self, dial, r):
        f = dial + r["freq_audio"]
        key = ("WSPR", r["utc"], r["call"], round(f / 100.0))
        self.on_item(dict(kind="WSPR", key=key, time=r["utc"], freq_khz=f / 1000.0, id=r["call"], ok=True,
                          snr=r["snr"], dt=r["dt"], grid=r["grid"], dbm=r["dbm"],
                          text=f"{r['call']} {r['grid']} {r['dbm']} dBm  SNR {r['snr']:+d} dB  dT {r['dt']:+.1f} s"))

    def _pkt_msg(self, f, txt, kind="Packet"):
        key = (kind, f, time.time())
        src = txt.split(">", 1)[0]
        self.on_item(dict(kind=kind, key=key, time=time.time(), freq_khz=f / 1000.0, id=src, text=txt, ok=True))

    def _vdl2_msg(self, f, r):
        from .vdl2 import describe_avlc
        key = ("VDL2", f, time.time())
        who, txt = describe_avlc(r["payload"])
        flag = "" if r["fcs_ok"] else " [FCS?]"
        rs = "" if r["rs_ok"] else " [RS?]"
        item = dict(kind="VDL2", key=key, time=time.time(), freq_khz=f / 1000.0, id=who,
                    text=f"{len(r['payload'])} byte{flag}{rs}  {txt}", ok=r["fcs_ok"])
        self.on_item(item)

    def _acars_msg(self, f, m):
        key = ("ACARS", f, time.time())
        flag = "" if m["crc_ok"] else " [BCS?]"
        txt = f"{m['label']} blk {m['block']}  {m['text']}{flag}"
        item = dict(kind="ACARS", key=key, time=time.time(), freq_khz=f / 1000.0, id=m["reg"] or "-", text=txt,
                    ok=m["crc_ok"])
        self.on_item(item)
