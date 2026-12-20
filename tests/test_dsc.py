"""Test DSC (GMDSS, ITU-R M.493): tabella a 10 bit, decoder a banda base e catena completa con il motore."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from flexcw.dsc import DscDecoder, encode_call, sym_bits
from digi_synth import fsk_bits_iq

FS = 2000.0


def run(dec, x, chunk=200):
    out = ""
    for i in range(0, len(x), chunk):
        out += dec.feed(x[i:i + chunk])
    return out


def test_symbols():
    assert "".join("Y" if b else "B" for b in sym_bits(125)) == "YBYYYYYBBY"      # DX di fasatura (M.493 Tab. 1)
    assert "".join("Y" if b else "B" for b in sym_bits(0)) == "BBBBBBBYYY"
    assert "".join("Y" if b else "B" for b in sym_bits(127)) == "YYYYYYYBBB"


def tx(bits, noise=0.1, seed=1, lead=300):
    rng = np.random.default_rng(seed)
    x = fsk_bits_iq(bits, 100.0, FS, 3.0, 170.0)
    return x + (noise * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))).astype(np.complex64)


def test_distress():
    b = encode_call(112, selfid="2471234560", nature=102, pos="0143570122450", utc="1432") if False else \
        encode_call(112, selfid="2471234560", nature=102, pos="0435801215", utc="1432")
    out = run(DscDecoder(FS), tx(b))
    print(out.strip())
    assert "SOCCORSO" in out and "247123456" in out and "COLLISIONE" in out, out
    assert "43 58'N 012 15'E" in out and "UTC 14:32" in out and "ECC OK" in out, out


def test_individual_and_errors():
    b = encode_call(120, addr="2111111110", cat=108, selfid="2472222220", tc=(100, 126), eos=117)
    out = run(DscDecoder(FS), tx(b, 0.12, 2))
    print(out.strip())
    assert "INDIVIDUALE" in out and "A 211111111" in out and "DA 247222222" in out and "SICUREZZA" in out and "RQ" in out and "ECC OK" in out, out
    # errori sparsi nei bit: la ripetizione RX copre i caratteri DX danneggiati
    bb = list(b)
    for k in range(300, len(bb) - 60, 97):
        bb[k] ^= 1
    out = run(DscDecoder(FS), tx(bb, 0.05, 3))
    print(out.strip())
    assert "INDIVIDUALE" in out and "DA 247222222" in out, out
    # polarita' invertita (USB/LSB scambiati)
    d = DscDecoder(FS, reverse=True)
    out = run(d, fsk_bits_iq([1 - v for v in b], 100.0, FS, 3.0, 170.0, reverse=True))
    assert "DA 247222222" in out, out


def test_no_ghost_on_noise():
    rng = np.random.default_rng(5)
    x = (rng.normal(size=int(FS * 120)) + 1j * rng.normal(size=int(FS * 120))).astype(np.complex64)
    assert run(DscDecoder(FS), x) == ""
    # AMTOR e RTTY non devono generare chiamate DSC
    from digi_synth import amtor_fec_bits
    y = fsk_bits_iq(amtor_fec_bits("CQ CQ DE IU4JNR " * 12), 100.0, FS, 3.0, 170.0)
    assert run(DscDecoder(FS), y) == ""


def test_engine():
    from flexcw.config import Config
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    from flexcw.bands import all_ranges
    cfg = Config()
    cfg.mode_auto = False
    for k in ("cw", "rtty", "psk31", "psk63", "amtor", "pactor", "acars", "rds", "hfpacket"):
        setattr(cfg, "mode_" + k, False)
    cfg.mode_dsc = True
    cfg.wide_band = "GEN HF"
    cfg.spot_to_radio = False
    fs, center, secs = 192000, 2_185_800, 40
    eng = SkimmerEngine(fs, center, cfg, SpotManager(cfg, lambda s: None).on_word)
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(8)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    b = encode_call(112, selfid="2471234560", nature=109, pos="1445201010", utc="0905")
    y = fsk_bits_iq(b, 100.0, fs, 1700.0, 170.0)[:n]
    x[:len(y)] += y.astype(np.complex64)
    x = (x * 1e-4).astype(np.complex64)
    labs, raws = [], {}
    for k, i in enumerate(range(0, len(x), 4800)):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
        if k % 10 == 0:
            for c in (eng.snapshot() or {"channels": []})["channels"]:
                labs.append((c["mode"], c["freq"]))
                raws[c["id"] if "id" in c else c["freq"]] = c.get("raw", "")
    print(labs[-3:])
    raw = " ".join(raws.values())
    print(raw[:300])
    assert any(m == "DSC" for m, _ in labs), labs
    assert "SOCCORSO" in raw and "PIRATERIA" in raw and "ECC OK" in raw, raw[:300]


def test_engine_fixed_channel():
    """Menu DSC: canale fisso sulla frequenza assegnata (2187,5 kHz), chiamata debole (~10 dB), 15 Hz di errore di frequenza,
    10 s di silenzio prima; il Log riceve lo stato del canale."""
    from flexcw.config import Config
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    from flexcw.bands import all_ranges
    cfg = Config()
    cfg.mode_auto = False
    for k in ("cw", "rtty", "psk31", "psk63", "amtor", "pactor", "acars", "rds", "hfpacket"):
        setattr(cfg, "mode_" + k, False)
    cfg.mode_dsc = True
    cfg.fixed_fsk = "DSC:2187.5"
    cfg.wide_band = "GEN HF"
    cfg.spot_to_radio = False
    fs, center, secs = 125000, 2_185_800, 50
    info = []
    eng = SkimmerEngine(fs, center, cfg, SpotManager(cfg, lambda s: None).on_word)
    eng.on_info = info.append
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(9)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    b = encode_call(120, addr="2111111110", cat=100, selfid="2472222220", tc=(118, 126), eos=127)
    y = fsk_bits_iq(b, 100.0, fs, 1700.0 + 15.0, 170.0)
    o = int(fs * 10)
    m = min(len(y), n - o)
    x[o:o + m] += 0.04 * y[:m].astype(np.complex64)
    x = (x * 1e-4).astype(np.complex64)
    raws = ""
    for k, i in enumerate(range(0, len(x), 4800)):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
        if k % 10 == 0:
            eng.set_ranges(cw, dig)                         # l'app ricalcola le zone valide di continuo
            for c in (eng.snapshot() or {"channels": []})["channels"]:
                raws += " " + c.get("raw", "")
    print([l for l in info if "fisso" in l][:3])
    assert sum(1 for l in info if "aperto" in l) == 1, info
    assert any("Canale fisso DSC" in l and "simboli validi" in l for l in info), info
    assert "INDIVIDUALE" in raws and "DA 247222222" in raws, raws[:300]


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print(n, "OK")
