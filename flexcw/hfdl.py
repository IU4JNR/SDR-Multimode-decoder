"""HFDL (High Frequency Data Link, ACARS aeronautico in HF) - un canale alla volta.

Il canale e' un segnale USB di circa 3 kHz: PSK a 1800 simboli/s (BPSK 300/600, QPSK 1200, 8PSK 1800 bit/s) con
portante a 1440 Hz sopra la frequenza assegnata. Struttura e parametri (preamboli A/M1, sequenza T, scrambler,
interleaver, codice convoluzionale K=7 1/2 con polinomi 0x6D/0x4F, FCS CRC-16) seguono il progetto libero
dumphfdl di Tomasz Lemiech (GPL); il ricevitore e' stato riscritto in Python/numpy.

VERIFICA: solo con segnali sintetici costruiti con il trasmettitore di prova (tests/hfdl_synth.py), non con segnali reali.
"""
import math
import time
import re
import numpy as np

SYMBOL_RATE = 1800
SPS = 3
CARRIER_OFFSET_HZ = 1440.0
A_LEN, M1_LEN, M2_LEN, T_LEN = 127, 127, 15, 15
PREKEY_LEN = 448
DATA_LEN = 30
SEG_SINGLE, SEG_DOUBLE = 72, 168

# --- sequenze note ------------------------------------------------------------------------------------------
A_OCTETS = [0b01011011, 0b10111100, 0b01110100, 0b01010111, 0b00000011, 0b11011001, 0b10001001, 0b00111001,
            0b11110010, 0b00001000, 0b11010101, 0b00110110, 0b10010100, 0b00101100, 0b00110010, 0b11111110]
A_BITS = np.array([(A_OCTETS[i // 8] >> (7 - i % 8)) & 1 for i in range(A_LEN)], np.int8)
M1_BITS = np.array([
    0, 1, 1, 1, 0, 1, 1, 0, 1, 1, 1, 1, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0,
    1, 0, 1, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 1, 1,
    0, 0, 0, 1, 1, 1, 0, 0, 1, 1, 1, 0, 1, 0, 1, 1, 1, 0, 0, 0, 0, 1, 0, 0, 1, 1,
    0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 1,
    1, 1, 1, 0, 0, 1, 0, 0, 0, 1, 1, 0, 1, 0, 1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1], np.int8)
M_SHIFTS = (72, 82, 113, 123, 61, 103, 93, 9)
M1_TEMPLATES = np.array([[M1_BITS[(s + j) % M1_LEN] for j in range(M1_LEN)] for s in M_SHIFTS], np.int8)
T_WORD = 0x9AF
T_BITS = np.array([(T_WORD >> (T_LEN - 1 - i)) & 1 for i in range(T_LEN)], np.int8)   # primo simbolo = bit piu' alto
T_SYM = 1.0 - 2.0 * T_BITS                                                              # bit 0 -> +1, bit 1 -> -1
A_SYM = 1.0 - 2.0 * A_BITS

# frequenze assegnate (kHz) per banda, dalla tabella di sistema (hfdl_systable.py)
from .hfdl_systable import SYSTABLE, SYSTABLE_VERSION
_BAND_LOW = ((0, "3 MHz"), (3500, "4 MHz"), (5000, "5 MHz"), (6000, "6 MHz"), (8000, "8 MHz"), (10000, "10 MHz"),
             (11000, "11 MHz"), (13000, "13 MHz"), (15000, "15 MHz"), (17000, "17 MHz"), (21000, "21 MHz"))
HFDL_FREQS = {name: [] for _, name in _BAND_LOW}
for _f in sorted({f for v in SYSTABLE.values() for f in v[3]}):
    _n = [name for lo, name in _BAND_LOW if _f >= lo][-1]
    HFDL_FREQS[_n].append(_f)
HFDL_FREQS = {k: v for k, v in HFDL_FREQS.items() if v}


HFDL_CENTER_SHIFT_HZ = 3000.0                            # spostamento del centro IQ verso l'alto nelle finestre multicanale


def hfdl_windows(band, rate):
    """Raggruppa i canali di una banda in finestre che stanno nella banda IQ `rate` (S/s, usabile ~85% meno i bordi).
    Ritorna [(centro_Hz, [kHz, ...]), ...]; il centro e' quello delle portanti (dial + 1440 Hz)."""
    span = max(10.0, (0.85 * float(rate) - 6400.0) / 1000.0)           # kHz tra primo e ultimo dial
    fr = sorted(HFDL_FREQS.get(band, []))
    out, i = [], 0
    while i < len(fr):
        j = i
        while j + 1 < len(fr) and fr[j + 1] - fr[i] <= span:
            j += 1
        grp = fr[i:j + 1]
        mid = (grp[0] + grp[-1]) / 2.0 * 1000.0 + CARRIER_OFFSET_HZ
        shift = 0.0
        if len(grp) > 1:                                    # centro un po' piu' in alto: il canale superiore (es. 8977) entra bene
            half = (grp[-1] - grp[0]) * 500.0
            shift = min(HFDL_CENTER_SHIFT_HZ, max(0.0, float(rate) / 2.0 - 7500.0 - half))
        out.append((int(round(mid + shift)), grp))
        i = j + 1
    return out


def parse_chans(text):
    """'8825,8834' -> [8825.0, 8834.0] (kHz); stringa vuota -> []."""
    out = []
    for t in str(text or "").split(","):
        try:
            out.append(float(t))
        except ValueError:
            pass
    return out


MATCHED = np.array([
    -0.0170974647427123, 0.01148231492068473, 0.03138375667422348, 0.009454398851680437,
    -0.04161644170893816, -0.06451564801420356, -0.005495792933327306, 0.1316404671361545,
    0.2759693160697777, 0.3375901874933208, 0.2759693160697777, 0.1316404671361545,
    -0.005495792933327306, -0.06451564801420356, -0.04161644170893816, 0.009454398851680437,
    0.03138375667422348, 0.01148231492068473, -0.0170974647427123])

# schema M1 -> (bit per simbolo, segmenti dati, rapporto di codice (1/n), spostamento colonne del deinterleaver)
FRAME_PARAMS = [(1, SEG_SINGLE, 4, 17), (1, SEG_SINGLE, 2, 17), (2, SEG_SINGLE, 2, 17), (3, SEG_SINGLE, 2, 17),
                (1, SEG_DOUBLE, 4, 23), (1, SEG_DOUBLE, 2, 23), (2, SEG_DOUBLE, 2, 23), (3, SEG_DOUBLE, 2, 23)]
BIT_RATES = (300, 600, 1200, 1800)

# --- scrambler (LFSR a 15 bit, g=0x4001, stato iniziale 0x4D4B, ciclo di 120 simboli) --------------------------------
def _scrambler():
    st, out = 0x4D4B, []
    for _ in range(120):
        b = bin(st & 0x4001).count("1") & 1
        st = ((st << 1) | b) & 0x7FFF
        out.append(b)
    return np.array(out, np.int8)


SCRAMBLER = _scrambler()


def scrambler_bits(n):
    return np.tile(SCRAMBLER, n // 120 + 1)[:n]


# --- interleaver --------------------------------------------------------------------------------------------
_PERM = {}
ROWS, POP_SHIFT = 40, 9


def interleaver_perm(m1):
    """perm[j] = indice (nell'ordine di arrivo) del bit che il deinterleaver restituisce alla j-esima lettura."""
    if m1 in _PERM:
        return _PERM[m1]
    bps, seg, _, shift = FRAME_PARAMS[m1]
    n = seg * DATA_LEN * bps
    cols = n // ROWS
    row = col = 0
    push = np.empty(n, np.int64)
    for i in range(n):
        push[i] = row * cols + col
        row += 1
        if row == ROWS:
            row = 0
            col += 1
        col -= shift
        if col < 0:
            col += cols
    where = np.full(n, -1, np.int64)
    where[push] = np.arange(n)
    if (where < 0).any():
        raise ValueError("interleaver non biunivoco")
    row = col = 0
    perm = np.empty(n, np.int64)
    for j in range(n):
        perm[j] = where[row * cols + col]
        row = (row + POP_SHIFT) % ROWS
        if row == 0:
            col += 1
    _PERM[m1] = perm
    return perm


# --- codice convoluzionale K=7, 1/2 (polinomi libfec 0x6D e 0x4F) ---------------------------------------------
POLY_A, POLY_B = 0x6D, 0x4F
_PAR = np.array([bin(i).count("1") & 1 for i in range(128)], np.uint8)


def conv_encode(bits):
    """bits (0/1) -> coppie di bit codificati; stato iniziale zero. La coda di zeri la mette il chiamante."""
    reg, out = 0, []
    for b in bits:
        reg = ((reg << 1) | int(b)) & 0x7F
        out.append(int(_PAR[reg & POLY_A]))
        out.append(int(_PAR[reg & POLY_B]))
    return np.array(out, np.uint8)


# uscite attese per ogni (stato precedente a 6 bit, bit in ingresso)
_ST = np.arange(64)
_NEXT = np.zeros((64, 2), np.int64)
_EXP = np.zeros((64, 2, 2), np.int64)
for _s in range(64):
    for _b in range(2):
        _w = ((_s << 1) | _b) & 0x7F
        _NEXT[_s, _b] = _w & 63
        _EXP[_s, _b, 0] = _PAR[_w & POLY_A]
        _EXP[_s, _b, 1] = _PAR[_w & POLY_B]
_PRED = [[(s, b) for s in range(64) for b in range(2) if _NEXT[s, b] == t] for t in range(64)]
_PS = np.array([[p[0][0], p[1][0]] for p in _PRED])                  # i due stati precedenti di ogni stato
_PB = np.array([[p[0][1], p[1][1]] for p in _PRED])
_PE0 = np.array([[_EXP[p[0][0], p[0][1], 0], _EXP[p[1][0], p[1][1], 0]] for p in _PRED])
_PE1 = np.array([[_EXP[p[0][0], p[0][1], 1], _EXP[p[1][0], p[1][1], 1]] for p in _PRED])


def viterbi_decode(soft, nbits):
    """soft: valori 0..255 (255 = bit 1) a coppie; restituisce nbits bit decodificati (chiusura nello stato 0)."""
    s = np.asarray(soft, np.int64)[:2 * nbits].reshape(nbits, 2)
    m = np.full(64, 1 << 30, np.int64)
    m[0] = 0
    dec = np.zeros((nbits, 64), np.int8)
    for n in range(nbits):
        s0, s1 = s[n]
        c0 = np.where(_PE0 == 1, 255 - s0, s0)           # distanza dal bit atteso: |atteso*255 - s|
        c1 = np.where(_PE1 == 1, 255 - s1, s1)
        cand = m[_PS] + c0 + c1                           # (64, 2)
        k = (cand[:, 1] < cand[:, 0]).astype(np.int8)
        dec[n] = k
        m = np.where(k == 1, cand[:, 1], cand[:, 0])
        m -= m.min()
    state, out = 0, np.zeros(nbits, np.uint8)
    for n in range(nbits - 1, -1, -1):
        k = dec[n, state]
        out[n] = _PB[state, k]
        state = _PS[state, k]
    return out


# --- costellazioni e bit morbidi (come liquid-dsp) ---------------------------------------------------------------
def _gray(x):
    return x ^ (x >> 1)


def _inv_gray(x):
    r = 0
    while x:
        r ^= x
        x >>= 1
    return r


def constellation(bps, variant="gray"):
    """punti del simbolo s (s = bit in ordine MSB..LSB); variant 'gray' come liquid, 'nat' per prova."""
    M = 1 << bps
    if bps == 1:
        return np.array([1.0, -1.0], np.complex128)
    pts = np.empty(M, np.complex128)
    for s in range(M):
        p = _inv_gray(s) if variant == "gray" else s
        pts[s] = np.exp(2j * math.pi * p / M)
    return pts


def soft_bits(sym, bps, variant="gray", lsb_first=False):
    """sym: simboli complessi equalizzati -> array (n*bps) di bit morbidi 0..255 nell'ordine di invio."""
    sym = np.asarray(sym, np.complex128)
    if bps == 1:
        return np.clip((-8.0 * sym.real) * 16 + 127, 0, 255).astype(np.uint8)
    M = 1 << bps
    C = constellation(bps, variant)
    d = np.abs(sym[:, None] - C[None, :]) ** 2                       # (n, M)
    s_hard = d.argmin(axis=1)
    nb = np.argsort(np.abs(C[:, None] - C[None, :]) + 9 * np.eye(M), axis=1)[:, :2]   # 2 vicini piu' prossimi
    gamma = 1.2 * M
    n = len(sym)
    out = np.zeros((n, bps), np.float64)
    idx = np.arange(n)
    for k in range(bps):
        bit_of = ((np.arange(M) >> (bps - 1 - k)) & 1)
        d0 = np.full(n, 8.0)
        d1 = np.full(n, 8.0)
        dh = d[idx, s_hard]
        hb = bit_of[s_hard]
        d1 = np.where(hb == 1, dh, d1)
        d0 = np.where(hb == 0, dh, d0)
        for j in range(2):
            sj = nb[s_hard, j]
            dj = d[idx, sj]
            bj = bit_of[sj]
            d1 = np.where((bj == 1) & (dj < d1), dj, d1)
            d0 = np.where((bj == 0) & (dj < d0), dj, d0)
        out[:, k] = np.clip(((d0 - d1) * gamma) * 16 + 127, 0, 255)
    if lsb_first:
        out = out[:, ::-1]
    return out.reshape(-1).astype(np.uint8)


# --- CRC / PDU --------------------------------------------------------------------------------------------
def crc16_fcs(data):
    """CRC-16/X.25 (CCITT riflesso, init 0xFFFF, xor finale 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def fcs_ok(buf, hdr_len):
    if len(buf) < hdr_len + 2:
        return False
    return (buf[hdr_len] | (buf[hdr_len + 1] << 8)) == crc16_fcs(bytes(buf[:hdr_len]))


def add_fcs(data):
    c = crc16_fcs(bytes(data))
    return bytes(data) + bytes([c & 0xFF, c >> 8])


def _rev8(b):
    return int(f"{b:08b}"[::-1], 2)


GS_NAMES = {i: v[0] for i, v in SYSTABLE.items()}


_POS_RE = re.compile(r"(?:Performance|Frequency) data (.*?) ?(-?\d+\.\d+),(-?\d+\.\d+)")


def find_position(text):
    """(volo, lat, lon) dai dati prestazionali / di frequenza dell'HFNPDU, se presenti e plausibili; altrimenti None."""
    m = _POS_RE.search(text or "")
    if not m:
        return None
    lat, lon = float(m.group(2)), float(m.group(3))
    if abs(lat) > 90.0 or abs(lon) > 180.0 or (lat == 0.0 and lon == 0.0):
        return None
    return m.group(1).strip(), lat, lon


def gs_name(i):
    return f"{i} {GS_NAMES[i]}" if i in GS_NAMES else str(i)


def _coord(c):
    c &= 0xFFFFF
    if c & 0x80000:
        c -= 0x100000
    return c * 180.0 / 0x7FFFF


def _icao(b3):
    return "%06X" % ((_rev8(b3[0]) << 16) | (_rev8(b3[1]) << 8) | _rev8(b3[2]))


def _printable(b):
    return "".join(chr(c & 0x7F) if 32 <= (c & 0x7F) < 127 else ("\n" if (c & 0x7F) in (10, 13) else ".") for c in b)


def parse_acars(buf):
    """buf: dopo SOH. Formato: modo, registrazione (7), ack, label (2), block id, [STX testo] ETX/ETB, BCS."""
    if len(buf) < 12:
        return None
    b = [c & 0x7F for c in buf]
    mode = chr(b[0])
    reg = "".join(chr(c) for c in b[1:8]).strip(".")
    ack = chr(b[8]) if 32 <= b[8] < 127 else "NAK" if b[8] == 21 else "?"
    label = "".join(chr(c) if 32 <= c < 127 else "?" for c in b[9:11])
    if label == "_\x7f":
        label = "_d"
    blk = chr(b[11]) if 32 <= b[11] < 127 else "?"
    text = ""
    if len(b) > 12 and b[12] == 2:                                   # STX
        end = len(b)
        for i in range(13, len(b)):
            if b[i] in (3, 23):                                      # ETX / ETB
                end = i
                break
        text = _printable(b[13:end])
    return dict(mode=mode, reg=reg, ack=ack, label=label, block=blk, text=text)


def describe_pdu(pdu, freq_khz=0.0, ac_cache=None):
    """Ritorna dict(ok, kind, who, text) per un PDU HFDL (MPDU, SPDU) dopo la Viterbi; ok = FCS valido."""
    ac_cache = {} if ac_cache is None else ac_cache
    buf = bytes(pdu)
    if not buf:
        return dict(ok=False, kind="?", who="", text="PDU vuoto")
    if buf[0] & 1:                                                    # MPDU
        if buf[0] & 2:
            down = True
            lpdu_cnt = (buf[0] >> 2) & 0xF
            hdr = 6 + lpdu_cnt
            ac_n = 0
        else:
            down = False
            ac_n = ((buf[0] & 0x70) >> 4) + 1
            hdr = 2
            for _ in range(ac_n):
                if len(buf) < hdr + 2:
                    return dict(ok=False, kind="MPDU", who="", text="troppo corto")
                hdr += 2 + (buf[hdr + 1] >> 4)
        if not fcs_ok(buf, hdr):
            return dict(ok=False, kind="MPDU", who="", text="FCS errato")
        data = hdr + 2
        parts = []
        lp = []
        if down:
            src, dst = buf[2], buf[1] & 0x7F
            who = f"AC {_acname(ac_cache, freq_khz, src)} -> GS {gs_name(dst)}"
            sizes = [buf[6 + i] + 1 for i in range(lpdu_cnt)]
            for sz in sizes:
                if data + sz > len(buf):
                    parts.append("[LPDU troncato]")
                    break
                parts.append(_lpdu(buf[data:data + sz], ac_cache, freq_khz, True))
                data += sz
        else:
            gs = buf[1] & 0x7F
            pos, who_l = 2, []
            for _ in range(ac_n):
                ac, cnt = buf[pos], buf[pos + 1] >> 4
                sizes = [buf[pos + 2 + i] + 1 for i in range(cnt)]
                pos += 2 + cnt
                who_l.append(_acname(ac_cache, freq_khz, ac))
                for sz in sizes:
                    if data + sz > len(buf):
                        parts.append("[LPDU troncato]")
                        break
                    parts.append(_lpdu(buf[data:data + sz], ac_cache, freq_khz, False))
                    data += sz
            who = f"GS {gs_name(gs)} -> AC {','.join(who_l)}"
        return dict(ok=True, kind="MPDU", who=who, gs=(dst if down else gs), text=" | ".join(p for p in parts if p) or "(nessun LPDU)")
    # SPDU
    if len(buf) < 66 or not fcs_ok(buf, 64):
        return dict(ok=False, kind="SPDU", who="", text="FCS errato" if len(buf) >= 66 else "troppo corto")
    gs = buf[1] & 0x7F
    idx = buf[2] | ((buf[3] & 0xF) << 8)
    chg = ("nessuna", "canale giu'", "cambio frequenza imminente", "stazione giu'")[(buf[0] & 0xC0) >> 6]
    st = buf[53] | ((buf[54] & 0xF) << 8)
    return dict(ok=True, kind="SPDU", who=f"GS {gs_name(gs)}", gs=gs,
                text=f"Squitter, frame {idx}, tabella di sistema v{st}, cambio: {chg}")


def _acname(cache, f, ac):
    ic = cache.get((round(f), ac))
    return f"{ac} ({ic})" if ic else str(ac)


_LTYPES = {0x0D: "Dati non numerati", 0x1D: "Dati non numerati con ack", 0x2F: "Logon negato", 0x3F: "Logoff",
           0x4F: "Logon resume", 0x5F: "Logon resume confirm", 0x8F: "Logon request", 0x9F: "Logon confirm",
           0xBF: "Logon request (DLS)"}


def _lpdu(b, cache, f, down):
    if len(b) < 3:
        return "LPDU corto"
    if not fcs_ok(b, len(b) - 2):
        return "LPDU: FCS errato"
    t = b[0]
    body = b[:-2]
    name = _LTYPES.get(t, f"tipo 0x{t:02X}")
    if t in (0x9F, 0x5F) and len(body) >= 5:
        icao = _icao(body[1:4])
        cache[(round(f), body[4])] = icao
        return f"{name}: ICAO {icao}, AC {body[4]}"
    if t in (0x8F, 0x4F, 0xBF, 0x2F, 0x3F) and len(body) >= 4:
        return f"{name}: ICAO {_icao(body[1:4])}"
    if t in (0x0D, 0x1D):
        return f"{name}: " + _hfnpdu(body[1:])
    return name


def _hfnpdu(b):
    if not b:
        return ""
    if b[0] != 0xFF:
        return f"dati {len(b)} byte"
    if len(b) < 2:
        return ""
    t = b[1]
    if t == 0xFF:
        m = parse_acars(b[3:]) if len(b) > 3 and b[2] == 1 else None
        if m:
            txt = m["text"].strip().replace("\n", " / ")
            return f"ACARS {m['reg'] or '-'} label {m['label']} blk {m['block']}: {txt}"
        return "dati incapsulati"
    if t == 0xD1 and len(b) >= 47:
        fid = "".join(chr(c) if 32 <= c < 127 else " " for c in b[2:8]).strip()
        lat = _coord(b[8] | b[9] << 8 | (b[10] & 0xF) << 16)
        lon = _coord((b[10] & 0xF0) >> 4 | b[11] << 4 | b[12] << 12)
        return f"Performance data {fid} {lat:.2f},{lon:.2f}"
    if t == 0xD5 and len(b) >= 15:
        fid = "".join(chr(c) if 32 <= c < 127 else " " for c in b[2:8]).strip()
        lat = _coord(b[8] | b[9] << 8 | (b[10] & 0xF) << 16)
        lon = _coord((b[10] & 0xF0) >> 4 | b[11] << 4 | b[12] << 12)
        return f"Frequency data {fid} {lat:.2f},{lon:.2f}"
    return {0xD0: "System table", 0xD2: "System table request", 0xDE: "Delayed echo"}.get(t, f"HFNPDU 0x{t:02X}")


# --- ricevitore -------------------------------------------------------------------------------------------
def _interp(z, pos):
    """interpolazione cubica di Lagrange di z alle posizioni frazionarie pos."""
    i = np.floor(pos).astype(np.int64)
    f = pos - i
    i = np.clip(i, 1, len(z) - 3)
    ym, y0, y1, y2 = z[i - 1], z[i], z[i + 1], z[i + 2]
    return (ym * (-f * (f - 1) * (f - 2) / 6.0) + y0 * ((f + 1) * (f - 1) * (f - 2) / 2.0)
            + y1 * (-(f + 1) * f * (f - 2) / 2.0) + y2 * ((f + 1) * f * (f - 1) / 6.0))


_A_PAIR = A_SYM[1:] * A_SYM[:-1]                                      # 126 prodotti a_k * a_(k-1)
EQ_LEN = 15


class IqRecorder:
    """Registra `seconds` secondi di segnale attorno alla dial (dial a 0 Hz, +-4 kHz, 10800 S/s complessi) in un WAV stereo
    float32 (I a sinistra, Q a destra): serve per analizzare segnali HFDL reali (si apre anche con altri programmi)."""
    RATE = 10800

    def __init__(self, fs, off_hz, seconds, path, dial_khz=0.0):
        from .wide import Decimating, Resampler, kaiser_lp
        self.fs, self.off, self.path = float(fs), float(off_hz), path
        self.dial_khz = dial_khz
        self.need = int(seconds * self.RATE)
        self.n = 0
        self.phase = 0.0
        d1 = max(1, int(self.fs // (2 * self.RATE)))
        fa = self.fs / d1
        self.dec = Decimating(kaiser_lp(4500.0, self.fs, int(min(1201, max(63, 4.0 * self.fs / 3000.0))) | 1, 7.0), d1) if d1 > 1 else None
        self.rs = Resampler(fa, self.RATE)
        self.f = open(path, "wb")
        self.f.write(b"\0" * 44)
        self.done = False

    def feed(self, x):
        if self.done:
            return
        n = len(x)
        w = -2 * math.pi * self.off / self.fs
        y = np.asarray(x, np.complex128) * np.exp(1j * (self.phase + w * np.arange(n)))
        self.phase = (self.phase + w * n) % (2 * math.pi)
        if self.dec is not None:
            y = self.dec.feed(y)
        u = self.rs.feed(y)[: self.need - self.n]
        if len(u):
            a = np.empty(2 * len(u), "<f4")
            a[0::2], a[1::2] = u.real, u.imag
            self.f.write(a.tobytes())
            self.n += len(u)
        if self.n >= self.need:
            self.finish()

    def finish(self):
        if self.done:
            return
        self.done = True
        import struct
        data = self.n * 8
        self.f.seek(0)
        self.f.write(b"RIFF" + struct.pack("<I", 36 + data) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 2, self.RATE, self.RATE * 8, 8, 32)
                     + b"data" + struct.pack("<I", data))
        self.f.close()


class HfdlChannelizer:
    """Front end condiviso per molti canali HFDL nella stessa banda IQ: una FFT per blocco (overlap-save) e, per ogni canale,
    selezione dei suoi bin con filtro a coseno rialzato e IFFT piccola. Costa circa 30 volte meno di un filtro per canale.
    Ogni canale e' (off_hz, invert): invert = ascolto con spettro speculare (I/Q invertiti)."""

    NC = 1024                                  # campioni per blocco a fs/D
    OC = 256                                   # campioni di sovrapposizione (scartati)

    def __init__(self, fs, chans):
        self.fs = float(fs)
        self.D = max(1, int(self.fs // 16200))
        self.fa = self.fs / self.D
        self.N = self.D * self.NC
        self.hop = self.D * (self.NC - self.OC)
        self.df = self.fs / self.N
        self.buf = np.zeros(0, np.complex64)
        self.n0 = 0                             # indice assoluto del primo campione del blocco corrente
        j = np.arange(self.NC) - self.NC // 2
        f = np.abs(j) * self.df
        f1, f2 = 2300.0, 4300.0                 # banda passante e inizio della banda oscura (segnale di circa +-1,5 kHz)
        tp = np.where(f <= f1, 1.0, np.where(f >= f2, 0.0, 0.5 * (1 + np.cos(np.pi * (f - f1) / (f2 - f1)))))
        self.taper = np.fft.ifftshift(tp)       # DC all'indice 0
        self.j = j
        self.cfg = []
        for off, inv in chans:
            fc = -(off + CARRIER_OFFSET_HZ) if inv else (off + CARRIER_OFFSET_HZ)
            kc = int(round(fc / self.df))
            self.cfg.append(dict(kc=kc, resid=(-(fc - kc * self.df) if inv else (fc - kc * self.df)), inv=bool(inv), idx=(kc + j) % self.N))

    def feed(self, x):
        """Ritorna, per ogni canale, l'array dei campioni a fs/D (continui tra una chiamata e l'altra)."""
        self.buf = np.concatenate([self.buf, np.asarray(x, np.complex64)])
        outs = [[] for _ in self.cfg]
        while len(self.buf) >= self.N:
            X = np.fft.fft(self.buf[:self.N])
            for i, c in enumerate(self.cfg):
                y = np.fft.ifft(np.fft.ifftshift(X[c["idx"]]) * self.taper) / self.D
                y = y[self.OC:]
                ph = -2.0 * math.pi * ((c["kc"] * self.n0) % self.N) / self.N
                y = y * np.exp(1j * ph)
                outs[i].append(np.conj(y) if c["inv"] else y)
            self.buf = self.buf[self.hop:]
            self.n0 += self.hop
        return [np.concatenate(o) if o else np.zeros(0, np.complex128) for o in outs]


class HfdlChannel:
    """Un canale HFDL: off_hz = frequenza assegnata (la dial USB) rispetto al centro del flusso IQ.
    on_msg(dict) viene chiamata per ogni PDU con FCS corretto."""

    DETECT = 0.5
    EQ_RIDGE = 0.02                    # regolarizzazione dei minimi quadrati dell'equalizzatore
    EQ_FORGET = 0.97                   # peso della storia a ogni sequenza T
    ALPHA = 0.1                        # anello di fase (Costas)
    BETAK = 0.047

    def __init__(self, fs, off_hz, on_msg, log=None, invert=False):
        from .wide import Decimating, Resampler, kaiser_lp
        self.fs, self.off = float(fs), float(off_hz)
        self.invert = bool(invert)                                     # flusso I/Q con spettro speculare
        self.on_msg = on_msg
        self.log = log or (lambda m: None)
        d1 = max(1, int(self.fs // 16200))
        fa = self.fs / d1
        t1 = int(min(1201, max(63, 4.0 * self.fs / 1500.0))) | 1
        self.s1 = Decimating(kaiser_lp(1700.0, self.fs, t1, 7.0), d1) if d1 > 1 else None
        self.rs = Resampler(fa, SYMBOL_RATE * SPS)
        self.phase = 0.0
        self.mf_tail = np.zeros(len(MATCHED) - 1, np.complex128)
        self.z = np.zeros(0, np.complex128)                           # uscita del filtro adattato a 3 campioni/simbolo
        self.base = 0                                                  # indice assoluto di z[0]
        self.search_from = 0
        self.pending = None
        self.ac_cache = {}
        self.stats = dict(frames=0, good=0, bad=0, detect=0, spdu=0, mpdu=0, last_snr=0.0, last_rate=0, peak=0.0, ferr=0.0)
        self.t0 = time.time()

    # ---- ingresso ----
    def feed(self, x):
        n = len(x)
        w = -2 * math.pi * (self.off + CARRIER_OFFSET_HZ) / self.fs
        y = np.conj(x) if self.invert else x
        y = np.asarray(y, np.complex128) * np.exp(1j * (self.phase + w * np.arange(n)))
        self.phase = (self.phase + w * n) % (2 * math.pi)
        if self.s1 is not None:
            y = self.s1.feed(y)
        self._post(self.rs.feed(y))

    def feed_bb(self, d, resid_hz):
        """Ingresso gia' filtrato e decimato dal canalizzatore (a fs/D, segnale a resid_hz dallo zero)."""
        n = len(d)
        if n == 0:
            return
        fa = self.fs / self.D
        w = -2 * math.pi * resid_hz / fa
        ph = getattr(self, "_ph_bb", 0.0)
        y = d * np.exp(1j * (ph + w * np.arange(n)))
        self._ph_bb = (ph + w * n) % (2 * math.pi)
        self._post(self.rs.feed(y))

    @property
    def D(self):
        return max(1, int(self.fs // 16200))

    def _post(self, u):
        if len(u) == 0:
            return
        a = np.concatenate([self.mf_tail, u])
        self.mf_tail = a[-(len(MATCHED) - 1):]
        out = np.convolve(a, MATCHED, mode="valid")
        self.z = np.concatenate([self.z, out])
        self._work()

    # ---- ricerca e decodifica ----
    def _work(self):
        for _ in range(8):
            if self.pending is not None:
                if not self._decode_pending():
                    break
                continue
            if len(self.z) - (self.search_from - self.base) <= SPS * (2 * A_LEN + 80):
                break
            cand = self._search()
            if cand is None:
                keep = SPS * (2 * A_LEN + 40)                          # coda: potrebbe contenere l'inizio di A1
                self.search_from = max(self.search_from, self.base + len(self.z) - keep)
                break
            self.pending = cand
            self.stats["detect"] += 1
        self._trim()

    def _trim(self):
        keep_from = self.search_from - SPS * (A_LEN + 20)
        if self.pending is not None:
            keep_from = min(keep_from, int(self.pending["n"]) - SPS * (2 * A_LEN + 10))
        drop = int(keep_from - self.base)
        if drop > 8192:
            self.z = self.z[drop:]
            self.base += drop

    def _search(self):
        z = self.z
        lo = max(0, int(self.search_from - self.base) - SPS * (A_LEN + 4))
        zz = z[lo:]
        if len(zz) < SPS * (2 * A_LEN + 10):
            return None
        d = zz[SPS:] * np.conj(zz[:-SPS])                              # d[n] <- coppia che finisce a n+SPS
        ad = np.abs(d) ** 2
        eps = 1e-9 * float(ad.mean()) + 1e-300                       # relativa: i flussi IQ normalizzati (es. TCI, RMS ~5e-4) hanno energia ~ampiezza^4
        R = np.zeros(len(d), np.float64)
        t = _A_PAIR.astype(np.complex128)
        for ph in range(SPS):
            s = d[ph::SPS]
            if len(s) < len(t) + 1:
                continue
            c = np.abs(np.correlate(s, t, "valid"))
            sa = np.concatenate([[0.0], np.cumsum(ad[ph::SPS])])
            e = sa[len(t):len(t) + len(c)] - sa[:len(c)] + eps
            R[ph + SPS * (np.arange(len(c)) + len(t) - 1)] = c / np.sqrt(len(t) * e)   # norma L2: respinge i bordi del segnale
        step2 = SPS * A_LEN
        if len(R) <= step2 + 2:
            return None
        J = np.minimum(R[: len(R) - step2], R[step2:])               # A1 e A2 devono essere entrambe presenti
        jmax = float(J.max())
        self.stats["peak"] = max(self.stats["peak"], jmax)
        if jmax < self.DETECT:
            return None
        # primo picco locale vicino al massimo (evita i falsi picchi del rumore)
        best = None
        for k in np.where(J > max(self.DETECT, 0.6 * jmax))[0]:
            a, b = max(0, k - SPS * 2), min(len(J), k + SPS * 2 + 1)
            if J[k] >= J[a:b].max():
                best = int(k)
                break
        if best is None:
            return None
        if 0 < best < len(J) - 1:
            y0, y1, y2 = J[best - 1], J[best], J[best + 1]
            den = y0 - 2 * y1 + y2
            frac = 0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0
        else:
            frac = 0.0
        n_local = best + step2 + SPS                                   # ultimo simbolo di A2 (indice in zz)
        return dict(n=float(lo + n_local + self.base), frac=float(np.clip(frac, -1, 1)), score=float(J[best]))

    def _decode_pending(self):
        p = self.pending
        a2_end = p["n"] + p["frac"]                                    # posizione (assoluta, frazionaria) ultimo simbolo A2
        m_a2_end = 2 * A_LEN - 1                                       # indice del simbolo
        pos0 = a2_end - SPS * m_a2_end                                 # tempo del simbolo 0 (inizio A1)
        have = self.base + len(self.z)
        if have < pos0 + SPS * (531 + 12):
            return False
        res = self._demod(pos0, max_m=531)
        if res is None:
            self.pending = None
            self.search_from = int(a2_end) + 1
            return True
        m1 = res["m1"]
        bps, seg, rate, _ = FRAME_PARAMS[m1]
        total = 531 + seg * (DATA_LEN + T_LEN)
        if have < pos0 + SPS * (total + 8):
            return False
        res = self._demod(pos0, max_m=total, m1=m1)
        self.pending = None
        self.search_from = int(pos0 + SPS * total) + 1
        if res is not None and res.get("data") is not None:
            self._finish(res, m1)
        return True

    # ---- demodulazione di un frame ----
    def _demod(self, pos0, max_m, m1=None):
        z = self.z
        lo_idx = pos0 - self.base - 6.0 * SPS
        if lo_idx < 2:
            return None
        # campioni a mezzo simbolo: h = 0.. 2*max_m
        H = 2 * max_m + 1 + 16
        hpos = (pos0 - self.base) + (SPS / 2.0) * (np.arange(H) - 8)
        if hpos[-1] > len(z) - 4 or hpos[0] < 1:
            return None
        pos_a = (pos0 - self.base) + SPS * np.arange(2 * A_LEN)
        aref = np.concatenate([A_SYM, A_SYM])
        sgn = 1.0

        def _score(dl, w_est):
            v = _interp(z, pos_a + dl) * aref
            v = np.concatenate([v[:A_LEN], sgn * v[A_LEN:]]) * np.exp(-1j * w_est * np.arange(2 * A_LEN))
            return abs(np.sum(v))

        v0 = _interp(z, pos_a[:A_LEN]) * A_SYM
        w_est = np.angle(np.sum(v0[1:] * np.conj(v0[:-1])))
        v2 = _interp(z, pos_a[A_LEN:]) * A_SYM * np.exp(-1j * w_est * np.arange(A_LEN, 2 * A_LEN))
        sgn = 1.0 if np.real(np.sum(v2 * np.conj(np.sum(v0 * np.exp(-1j * w_est * np.arange(A_LEN)))))) >= 0 else -1.0
        grid = np.arange(-2.0, 2.01, 0.25)
        sc = [_score(dl, w_est) for dl in grid]
        k0 = int(np.argmax(sc))
        fine = np.arange(grid[k0] - 0.25, grid[k0] + 0.26, 0.05)
        sc2 = [_score(dl, w_est) for dl in fine]
        dl = float(fine[int(np.argmax(sc2))])
        pos0 = pos0 + dl
        hpos = (pos0 - self.base) + (SPS / 2.0) * (np.arange(H) - 8)
        g = _interp(z, hpos)
        sym_idx = 8 + 2 * np.arange(max_m)                             # posizione di ogni simbolo nel vettore g
        x = g[sym_idx]
        # stima di frequenza, fase e ampiezza dalle sequenze A (A1 e A2)
        u1 = x[:A_LEN] * A_SYM
        w = np.angle(np.sum(u1[1:] * np.conj(u1[:-1])))
        th = np.angle(np.sum(u1 * np.exp(-1j * w * np.arange(A_LEN))))
        v2 = x[A_LEN:2 * A_LEN] * A_SYM * np.exp(-1j * (th + w * (A_LEN + np.arange(A_LEN))))
        s2 = 1.0 if np.sum(v2.real) >= 0 else -1.0
        u = np.concatenate([x[:A_LEN] * A_SYM, s2 * x[A_LEN:2 * A_LEN] * A_SYM])
        ang = np.unwrap(np.angle(u * np.exp(-1j * (th + w * np.arange(2 * A_LEN)))))
        k = np.polyfit(np.arange(2 * A_LEN), ang, 1)
        w += k[0]
        th += k[1]
        self.stats["ferr"] = float(w) / (2 * math.pi) * SYMBOL_RATE            # scostamento della portante (Hz) misurato sul frame
        amp = np.mean(np.abs(u))
        if amp < 1e-9:
            return None
        gm = np.arange(H) - 8
        g = g * np.exp(-1j * (th + w * gm / 2.0)) / amp                # derotazione globale e normalizzazione
        # equalizzatore a 15 taps, NLMS; correzione di fase residua dall'anello Costas
        w0 = np.zeros(EQ_LEN, np.complex128)
        w0[EQ_LEN // 2] = 1.0
        wt = w0.copy()
        Rm = np.zeros((EQ_LEN, EQ_LEN), np.complex128)
        pv = np.zeros(EQ_LEN, np.complex128)
        phi, dphi = 0.0, 0.0
        alpha, beta = self.ALPHA, self.ALPHA * self.ALPHA * self.BETAK
        half = EQ_LEN // 2
        xs = g[sym_idx]                                                  # equalizzatore a passo di simbolo (stabile)
        gp = np.concatenate([np.zeros(half, np.complex128), xs, np.zeros(half, np.complex128)])
        win = np.lib.stride_tricks.sliding_window_view(gp, EQ_LEN)       # win[m] = simboli m-half..m+half
        y_out = np.zeros(max_m, np.complex128)
        # schema di addestramento
        target = np.full(max_m, np.nan + 0j)
        target[:A_LEN] = A_SYM
        target[A_LEN:2 * A_LEN] = s2 * A_SYM
        for i in range(9):
            a = 2 * A_LEN + A_LEN + M2_LEN + i * T_LEN
            target[a:a + T_LEN] = T_SYM
        bps = FRAME_PARAMS[m1][0] if m1 is not None else 1
        seg = FRAME_PARAMS[m1][1] if m1 is not None else 0
        for sgi in range(seg):
            a = 531 + sgi * (DATA_LEN + T_LEN) + DATA_LEN
            if a + T_LEN <= max_m:
                target[a:a + T_LEN] = T_SYM
        scr = scrambler_bits(max(1, seg * DATA_LEN))
        cons = constellation(bps) if m1 is not None else None
        err_train = []
        data_syms = np.zeros(seg * DATA_LEN, np.complex128) if m1 is not None else None
        di = 0
        for m in range(max_m):
            xv = win[m]
            yraw = np.dot(wt, xv)
            y = yraw * np.exp(-1j * phi)
            tg = target[m]
            in_data = m1 is not None and m >= 531 and ((m - 531) % (DATA_LEN + T_LEN)) < DATA_LEN
            if not np.isnan(tg.real):
                dtar = tg * np.exp(1j * phi)
                Rm += np.outer(np.conj(xv), xv)
                pv += np.conj(xv) * dtar
                err_train.append(abs(tg - y) ** 2)
                ref = tg
                # fine di un blocco di addestramento: ricalcolo dei coefficienti (minimi quadrati con regolarizzazione)
                last = (m + 1 >= max_m) or np.isnan(target[m + 1].real)
                if last:
                    eps = self.EQ_RIDGE * (np.real(np.trace(Rm)) / EQ_LEN + 1e-9)
                    try:
                        wt = np.linalg.solve(Rm + eps * np.eye(EQ_LEN), pv + eps * w0)
                    except np.linalg.LinAlgError:
                        pass
                    if m >= 531:
                        Rm *= self.EQ_FORGET
                        pv *= self.EQ_FORGET
            elif in_data:
                yy = y * (1.0 - 2.0 * scr[di])
                hard = cons[np.argmin(np.abs(yy - cons))]
                ref = hard * (1.0 - 2.0 * scr[di])
                data_syms[di] = y
                di += 1
            else:
                ref = 1.0 if y.real > 0 else -1.0                        # M1 / M2: decisione binaria
            er = float(np.clip(np.angle(y * np.conj(ref)), -1.0, 1.0))
            phi += alpha * er
            dphi += beta * er
            phi += dphi
            y_out[m] = y
        # M1: 8 sequenze possibili
        mb = (y_out[2 * A_LEN:2 * A_LEN + M1_LEN].real < 0).astype(np.int8)
        match = (M1_TEMPLATES == mb[None, :]).sum(axis=1)
        cor = np.abs(2.0 * match / M1_LEN - 1.0)
        best = int(np.argmax(cor))
        if cor[best] < 0.3:
            return None
        snr = None
        if err_train:
            mse = float(np.mean(err_train[-60:])) if len(err_train) > 60 else float(np.mean(err_train))
            snr = 10 * math.log10(1.0 / max(mse, 1e-6))
        return dict(m1=best, data=data_syms if (m1 is not None and di == seg * DATA_LEN) else None,
                    snr=snr, freq_err=w * SYMBOL_RATE / (2 * math.pi), corr=float(cor[best]))

    def _finish(self, res, m1):
        bps, seg, rate, _ = FRAME_PARAMS[m1]
        self.stats["frames"] += 1
        sy = res["data"] * (1.0 - 2.0 * scrambler_bits(len(res["data"])))
        variants = [("gray", False)]
        if bps > 1:
            variants += [("gray", True), ("nat", False), ("nat", True)]
        pdu = None
        for var, lsbf in variants:
            sb = soft_bits(sy, bps, var, lsbf)
            pdu = decode_user_data(sb, m1)
            d = describe_pdu(pdu, self.fs and 0.0, self.ac_cache)
            if d["ok"]:
                break
        else:
            d = None
        rt = self.stats.setdefault("rates", {})                   # frame per velocita': [buoni, errati, somma SNR dei frame errati]
        r = rt.setdefault(BIT_RATES[m1 & 3], [0, 0, 0.0])
        if d is None or not d["ok"]:
            self.stats["bad"] += 1
            r[1] += 1
            r[2] += float(res["snr"] or 0.0)
            return
        r[0] += 1
        self.stats["good"] += 1
        self.stats["mpdu" if d["kind"] == "MPDU" else "spdu"] += 1
        self.stats["last_snr"] = res["snr"] or 0.0
        self.stats["last_rate"] = BIT_RATES[(m1 & 3)]
        d.update(snr=res["snr"], freq_err=res["freq_err"], bps=BIT_RATES[m1 & 3], double=bool(m1 >= 4), m1=m1,
                 time=time.time())
        self.on_msg(d)


def decode_user_data(soft, m1):
    """bit morbidi in ordine di arrivo -> byte del PDU (deinterleaver + Viterbi)."""
    bps, seg, rate, _ = FRAME_PARAMS[m1]
    perm = interleaver_perm(m1)
    vin = np.asarray(soft, np.int64)[perm]
    if rate == 4:
        a, b = vin[0::2], vin[1::2]
        vin = (a & b) + ((a ^ b) >> 1)
    nbits = len(vin) // 2
    bits = viterbi_decode(vin, nbits)
    nbytes = (nbits + 7) // 8
    out = bytearray(nbytes)
    for i in range(nbits):
        if bits[i]:
            out[i >> 3] |= 1 << (i & 7)
    return bytes(out)


def encode_user_data(pdu, m1):
    """Inverso di decode_user_data (per il trasmettitore di prova): byte -> bit codificati in ordine di invio."""
    bps, seg, rate, _ = FRAME_PARAMS[m1]
    n = seg * DATA_LEN * bps
    vit_in = n // 2 if rate == 4 else n
    nbits = vit_in // 2
    bits = np.zeros(nbits, np.uint8)
    for i in range(min(len(pdu) * 8, nbits - 6)):
        bits[i] = (pdu[i >> 3] >> (i & 7)) & 1
    coded = conv_encode(bits)
    if rate == 4:
        coded = np.repeat(coded, 2)
    perm = interleaver_perm(m1)
    tx = np.zeros(n, np.uint8)
    tx[perm] = coded
    return tx


def max_pdu_bytes(m1):
    bps, seg, rate, _ = FRAME_PARAMS[m1]
    n = seg * DATA_LEN * bps
    vit_in = n // 2 if rate == 4 else n
    return (vit_in // 2 - 6) // 8
