"""NAVTEX = SITOR-B (AMTOR FEC, 100 baud, shift 170 Hz) su 518 kHz: riconoscimento e testo ZCZC...NNNN (segnale sintetico)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np

from digi_synth import fsk_bits_iq, amtor_fec_bits
from flexcw.bands import all_ranges, navtex_of
from flexcw.config import Config
from flexcw.dsp import SkimmerEngine
from flexcw.spots import SpotManager


def main():
    assert navtex_of(518_000.0) == 518.0 and navtex_of(4_209_500.0) == 4209.5 and navtex_of(7_030_000.0) is None
    cfg = Config()
    cfg.mode_auto = False
    for k in ("cw", "rtty", "psk31", "psk63", "pactor", "acars", "rds"):
        setattr(cfg, "mode_" + k, False)
    cfg.mode_amtor = True
    cfg.wide_band = "GEN HF"
    cfg.min_spot_snr = 3.0
    fs, center, secs = 192000, 518_000, 45
    eng = SkimmerEngine(fs, center, cfg, SpotManager(cfg, lambda s: None).on_word)
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(3)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    text = ("ZCZC FA01 GALE WARNING NR 12 ADRIATIC SEA SOUTHERLY WIND FORCE 8 NNNN ") * 6
    y = fsk_bits_iq(amtor_fec_bits(text), 100.0, fs, 0.0, 170.0)[:n]
    x[:len(y)] += y.astype(np.complex64)
    x = (x * 1e-4).astype(np.complex64)
    for i in range(0, len(x), 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
    snap = eng.snapshot()
    labs = [(c["mode"], c["freq"]) for c in snap["channels"]]
    print(labs)
    assert any(m == "NAVTEX" for m, _ in labs), labs
    raw = " ".join(c.get("raw", "") for c in snap["channels"])
    assert "ZCZC" in raw, raw[:200]
    print("OK")


def late_lock():
    """4209.5 kHz: 25 s di FSK 100 baud senza struttura SITOR-B (fase non agganciata), poi il messaggio:
    il canale non deve essere scartato come RTTY 'senza testo' prima dell'arrivo del messaggio."""
    cfg = Config()
    cfg.mode_auto = False
    for k in ("cw", "rtty", "psk31", "psk63", "pactor", "acars", "rds"):
        setattr(cfg, "mode_" + k, False)
    cfg.mode_rtty = True
    cfg.mode_amtor = True
    cfg.wide_band = "GEN HF"
    cfg.min_spot_snr = 3.0
    fs, center, secs = 192000, 4_209_500, 70
    info = []
    eng = SkimmerEngine(fs, center, cfg, SpotManager(cfg, lambda s: None).on_word)
    eng.on_info = info.append
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(5)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    junk = fsk_bits_iq([int(b) for b in rng.integers(0, 2, 2500)], 100.0, fs, 0.0, 170.0)
    x[:len(junk)] += junk.astype(np.complex64)
    text = ("ZCZC FA01 GALE WARNING NR 12 ADRIATIC SEA SOUTHERLY WIND FORCE 8 NNNN ") * 6
    y = fsk_bits_iq(amtor_fec_bits(text), 100.0, fs, 0.0, 170.0)
    o = int(fs * 30)
    m = min(len(y), n - o)
    x[o:o + m] += y[:m].astype(np.complex64)
    x = (x * 1e-4).astype(np.complex64)
    raws = ""
    for i in range(0, len(x), 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
        if (i // 4800) % 20 == 0:
            snap = eng.snapshot()
            if snap:
                raws += " ".join(c.get("raw", "") for c in snap["channels"])
    print([l for l in info if "Scartato" in l][:5])
    assert "ZCZC" in raws, raws[-200:]
    print("OK late_lock")


def fixed_channel():
    """Canale fisso (menu Marittimo): dial = frequenza assegnata - 1,7 kHz (come fa il preset); il canale si apre una sola
    volta anche se le zone valide vengono ricalcolate di continuo (come fa l'app ogni 2 s), decodifica con segnale a circa
    7 dB sul rumore e 12 Hz di errore di frequenza e scrive lo stato nel Log. Anche con il centro IQ esattamente sulla
    frequenza assegnata (toni sullo spike centrale) il canale resta aperto."""
    for center, tone in ((4_207_800, 1700.0), (4_209_500, 0.0)):
        cfg = Config()
        cfg.mode_auto = False
        for k in ("cw", "rtty", "psk31", "psk63", "pactor", "acars", "rds"):
            setattr(cfg, "mode_" + k, False)
        cfg.mode_rtty = True
        cfg.mode_amtor = True
        cfg.wide_band = "GEN HF"
        cfg.min_spot_snr = 3.0
        cfg.fixed_fsk = "NAVTEX:4209.5"
        fs, secs = 125000, 60
        info = []
        eng = SkimmerEngine(fs, center, cfg, SpotManager(cfg, lambda s: None).on_word)
        eng.on_info = info.append
        cw, dig, _ = all_ranges(cfg, center, fs)
        eng.set_center(center, cw, dig)
        rng = np.random.default_rng(8)
        n = int(fs * secs)
        x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
        text = ("ZCZC FA01 GALE WARNING NR 12 ADRIATIC SEA SOUTHERLY WIND FORCE 8 NNNN ") * 8
        y = fsk_bits_iq(amtor_fec_bits(text), 100.0, fs, tone + 12.0, 170.0)[:n]       # 12 Hz di errore di frequenza
        x[:len(y)] += 0.03 * y.astype(np.complex64)
        x = (x * 1e-4).astype(np.complex64)
        raws = ""
        for k, i in enumerate(range(0, len(x), 4800)):
            eng.feed(x[i:i + 4800])
            eng.process_pending()
            if k % 20 == 0:
                eng.set_ranges(cw, dig)                     # l'app ricalcola le zone valide di continuo
            if k % 20 == 0:
                snap = eng.snapshot()
                if snap:
                    raws += " ".join(c.get("raw", "") for c in snap["channels"])
        print([l for l in info if "fisso" in l][:3])
        assert sum(1 for l in info if "aperto" in l) == 1, [l for l in info if "aperto" in l][:5]
        assert any("Canale fisso NAVTEX 4209.5 kHz: segnale" in l for l in info), info
        assert "ZCZC" in raws, raws[-200:]
    print("OK fixed_channel")


def itu_bit_order():
    """Ordine dei bit secondo ITU-R M.476 (B=1, Y=0, il primo simbolo trasmesso e' a sinistra): pattern letti dalla
    raccomandazione, indipendenti dall'encoder dei test."""
    from flexcw.digital import _codes, CcirText
    itu = {"BBBYYYB": "A", "BBBBYYY": "\r", "YBYBBYB": "LTRS", "YBBYBBY": "FIGS", "BBYYBBY": "beta", "YBBYYBB": "RQ"}
    t = CcirText()
    for pat, name in itu.items():
        code = int(_codes([1 if ch == "B" else 0 for ch in pat], False)[0])
        print(pat, name, hex(code))
    assert int(_codes([1, 1, 1, 0, 0, 0, 1], False)[0]) == 0x47
    assert int(_codes([1, 1, 1, 1, 0, 0, 0], False)[0]) == 0x0F
    assert int(_codes([0, 1, 0, 1, 1, 0, 1], False)[0]) == 0x5A
    assert int(_codes([0, 1, 1, 0, 1, 1, 0], False)[0]) == 0x36
    assert int(_codes([1, 1, 0, 0, 1, 1, 0], False)[0]) == 0x33
    assert int(_codes([0, 1, 1, 0, 0, 1, 1], False)[0]) == 0x66
    assert t.feed(int(_codes([1, 1, 1, 0, 0, 0, 1], False)[0])) == "A"
    print("OK itu_bit_order")


if __name__ == "__main__":
    itu_bit_order()
    main()
    late_lock()
    fixed_channel()
