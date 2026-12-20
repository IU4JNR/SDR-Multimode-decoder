"""Generatori di segnali RTTY e PSK per i test."""
import numpy as np
from flexcw.digital import LTRS, FIGS, VARI_ENCODE

ENC_L = {c: i for i, c in enumerate(LTRS) if c not in ("\0", "\x01", "\x02")}
ENC_F = {c: i for i, c in enumerate(FIGS) if c not in ("\0", "\x01", "\x02", "'", "\r", "\n")}


def baudot_codes(text):
    out, figs = [], False
    for c in text:
        if c in ENC_L and c != "\r":
            if figs:
                out.append(31); figs = False
            out.append(ENC_L[c])
            if c == " ":
                pass
        elif c in ENC_F:
            if not figs:
                out.append(27); figs = True
            out.append(ENC_F[c])
    return out


def rtty_bits(text, lead_idle=8, tail_idle=8):
    bits = [1] * lead_idle
    for code in [31] + baudot_codes(text):
        bits += [0] + [(code >> k) & 1 for k in range(5)] + [1, 1]   # 1.5 stop ~ 2 simbolizzati sotto
    bits += [1] * tail_idle
    return bits


def rtty_iq(text, baud, fs, f_center, shift=170.0, rng=None, snr_db=None, reverse=False, stop=1.5, lead=8):
    """FSK a fase continua. mark = tono basso (convenzione LSB) salvo reverse."""
    Tb = fs / baud
    seq = []
    for code in [31] + baudot_codes(text):
        seq.append((0, 1.0))
        for k in range(5):
            seq.append(((code >> k) & 1, 1.0))
        seq.append((1, stop))
    sig = [(1, float(lead))] + seq + [(1, 8.0)]
    n = int(sum(d for _, d in sig) * Tb) + 1
    f = np.zeros(n)
    pos = 0.0
    for b, d in sig:
        a, e = int(round(pos)), int(round(pos + d * Tb))
        lo, hi = -shift / 2, shift / 2
        mark, space = (hi, lo) if reverse else (lo, hi)
        f[a:e] = mark if b else space
        pos += d * Tb
    f[int(round(pos)):] = (hi if reverse else lo)
    ph = 2 * np.pi * np.cumsum(f_center + f) / fs
    x = np.exp(1j * ph)
    return _noise(x, rng, snr_db)


def _noise(x, rng, snr_db):
    if rng is None or snr_db is None:
        return x.astype(np.complex64)
    p = 10 ** (-snr_db / 20)
    return (x + p * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x))) / np.sqrt(2)).astype(np.complex64)


def psk_iq(text, baud, fs, f_center, rng=None, snr_db=None, lead=40, tail=40):
    bits = [0] * lead
    for ch in text:
        bits += [int(b) for b in VARI_ENCODE[ch]] + [0, 0]
    bits += [0] * tail
    sps = fs / baud
    n = int(len(bits) * sps) + 1
    t = np.arange(n)
    k = np.minimum((t / sps).astype(int), len(bits) - 1)
    tau = (t / sps) - k
    sym = np.zeros(len(bits))
    ph = 1.0
    for i, b in enumerate(bits):
        if b == 0:
            ph = -ph
        sym[i] = ph
    prev = np.concatenate([[sym[0]], sym[:-1]])
    c = 0.5 * (1 + np.cos(np.pi * tau))
    v = prev[k] * c + sym[k] * (1 - c)
    x = v * np.exp(2j * np.pi * f_center * t / fs)
    return _noise(x, rng, snr_db)


# ---------------------------------------------------------------- AMTOR / SITOR / PACTOR
from flexcw.digital import (CCIR_ENCODE_L, CCIR_ENCODE_F, CCIR_LTRS, CCIR_FIGS, CCIR_ALPHA, CCIR_BETA,
                            _crc16)


def fsk_bits_iq(bits, baud, fs, f_center, shift, reverse=False, lead=40, tail=40):
    """FSK a fase continua da una lista di bit (1 = mark = tono basso salvo reverse)."""
    allb = [1] * lead + list(bits) + [1] * tail
    n = int(len(allb) * fs / baud) + 1
    k = np.minimum((np.arange(n) * baud / fs).astype(int), len(allb) - 1)
    b = np.array(allb)[k]
    lo, hi = -shift / 2, shift / 2
    f = np.where(b == 1, hi if reverse else lo, lo if reverse else hi)
    return np.exp(2j * np.pi * np.cumsum(f_center + f) / fs).astype(np.complex64)


def ccir_codes(text):
    out, figs = [], False
    for c in text:
        if c in CCIR_ENCODE_L and c != "\r":
            if figs:
                out.append(CCIR_LTRS); figs = False
            out.append(CCIR_ENCODE_L[c])
        elif c in CCIR_ENCODE_F:
            if not figs:
                out.append(CCIR_FIGS); figs = True
            out.append(CCIR_ENCODE_F[c])
    return out


def code_bits(code):
    return [(code >> k) & 1 for k in range(7)]          # LSB per primo (ITU-R M.476)


def amtor_fec_bits(text, idle=12):
    c = [CCIR_BETA] * idle + ccir_codes(text) + [CCIR_BETA] * 12
    n = len(c)
    slots = []
    for k in range(2 * n + 12):
        if k % 2 == 0:
            slots.append(c[k // 2] if k // 2 < n else CCIR_BETA)
        else:
            m = (k - 1) // 2 - 2
            slots.append(c[m] if 0 <= m < n else CCIR_ALPHA)
    return [b for s in slots for b in code_bits(s)]


def amtor_arq_bits(text, rng, idle=6):
    c = [CCIR_BETA] * (3 * idle) + ccir_codes(text)
    while len(c) % 3:
        c.append(CCIR_BETA)
    bits = []
    for i in range(0, len(c), 3):
        for x in c[i:i + 3]:
            bits += code_bits(x)
        bits += list(rng.integers(0, 2, 24))          # pausa: risposta dell'altra stazione / rumore
    return bits


def pactor_frames_bits(text, baud, rng, var=(True, 0xFFFF, 0xFFFF, 0, True, True), repeat_first=True):
    refl, init, xo, order, lsb, with_status = var
    nd = 8 if baud < 150 else 20
    gap = 29 if nd == 8 else 58
    data = [ord(c) for c in text]
    while len(data) % nd:
        data.append(32)
    bits = []
    for i in range(0, len(data), nd):
        d = data[i:i + nd]
        st = (i // nd) % 4
        crc = _crc16(bytes(d + ([st] if with_status else [])), refl, init, xo)
        c1, c2 = (crc & 255, crc >> 8) if order == 0 else (crc >> 8, crc & 255)
        for byte in d + [st, c1, c2]:
            bits += [(byte >> k) & 1 if lsb else (byte >> (7 - k)) & 1 for k in range(8)]
        bits = bits[:len(bits) - 8 * (nd + 3)] + [0, 1, 0, 1, 0, 1, 0, 1] + bits[len(bits) - 8 * (nd + 3):]
        bits += list(rng.integers(0, 2, gap))
    return bits
