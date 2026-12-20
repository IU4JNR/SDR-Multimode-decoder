"""Test dei decoder RTTY e PSK (livello banda base e catena completa con il motore)."""
import os, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from flexcw.digital import Ddc, RttyDecoder, PskDecoder, VARI_DECODE, VARI_ENCODE, BaudotDecoder
from digi_synth import (rtty_iq, psk_iq, baudot_codes, fsk_bits_iq, amtor_fec_bits, amtor_arq_bits,
                        pactor_frames_bits)

TEXT = "CQ CQ DE IU4JNR IU4JNR K"
FS = 2000.0


def run(dec, x, chunk=200):
    out = ""
    for i in range(0, len(x), chunk):
        out += dec.feed(x[i:i + chunk])
    return out


def norm(s):
    return " ".join(s.upper().split())


def test_varicode_roundtrip():
    for i in range(128):
        assert VARI_DECODE[VARI_ENCODE[chr(i)]] == chr(i)
    b = BaudotDecoder()
    s = "".join(b.feed(c) for c in baudot_codes("CQ DE W1AW 599 K"))
    assert s == "CQ DE W1AW 599 K", s


def test_rtty_manual_each_baud():
    rng = np.random.default_rng(1)
    for baud, name in ((45.45, "45.45"), (50.0, "50"), (75.0, "75"), (100.0, "100")):
        x = rtty_iq(TEXT, baud, FS, 3.0, rng=rng, snr_db=14)
        got = norm(run(RttyDecoder(FS, name), x))
        print(f"RTTY {name}: {got!r}")
        assert "IU4JNR IU4JNR K" in got, (name, got)


def test_rtty_auto_selects_baud():
    rng = np.random.default_rng(2)
    text = TEXT + " " + TEXT + " " + TEXT
    for baud, name in ((45.45, "45.45"), (50.0, "50"), (75.0, "75"), (100.0, "100")):
        x = rtty_iq(text, baud, FS, -4.0, rng=rng, snr_db=14)
        d = RttyDecoder(FS, "auto")
        got = norm(run(d, x))
        print(f"auto {name}: locked={d.locked} {got[-40:]!r}")
        assert d.locked == name, (name, d.locked)
        assert "IU4JNR IU4JNR K" in got, got


def test_rtty_reverse():
    # polarita' automatica: mark alto (USB/LSB invertono i toni) o basso, stesso risultato
    for rev in (False, True):
        x = rtty_iq(TEXT, 45.45, FS, 0.0, reverse=rev)
        for baud in ("45.45", "auto"):
            assert "IU4JNR IU4JNR K" in norm(run(RttyDecoder(FS, baud), x)), (rev, baud)
    # polarita' forzata invertita: decodifica solo il segnale invertito
    assert "IU4JNR IU4JNR K" in norm(run(RttyDecoder(FS, "45.45", reverse=True), rtty_iq(TEXT, 45.45, FS, 0.0, reverse=True)))
    assert "IU4JNR IU4JNR K" not in norm(run(RttyDecoder(FS, "45.45", reverse=True), rtty_iq(TEXT, 45.45, FS, 0.0)))


def test_engine_rtty_reversed_polarity_7mhz():
    """RTTY 45.45 con mark sul tono alto (come in LSB) a 7 MHz, dal flusso IQ a 192 kHz fino allo spot."""
    import test_digital as T
    orig = T.rtty_iq
    T.rtty_iq = lambda t, b, fs, o, **k: orig(t, b, fs, o, reverse=True)
    try:
        cfg = _cfg(mode_rtty=True, mode_cw=True)
        eng, spots = _engine_run([("rtty", -3000, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0)], cfg, secs=40, center=7_038_300)
    finally:
        T.rtty_iq = orig
    got = {s["call"]: s for s in spots}
    assert "IU4JNR" in got and got["IU4JNR"]["mode"] == "RTTY 45.45", spots
    assert abs(got["IU4JNR"]["freq_khz"] - 7035.3) < 0.2, got["IU4JNR"]
    snap = eng.snapshot()
    rt = [c for c in snap["channels"] if c["mode"].startswith("RTTY")]
    assert rt and rt[0]["scope"] is not None and len(rt[0]["scope"]["m"]) > 100, [(c["mode"], c["scope"] is not None) for c in snap["channels"]]
    assert abs(rt[0]["scope"]["shift"] - 170.0) < 30.0


def test_psk_baseband():
    rng = np.random.default_rng(3)
    text = TEXT + " " + TEXT
    for baud, off in ((31.25, 0.0), (31.25, 9.0), (31.25, -17.0), (62.5, 5.0), (62.5, -22.0)):
        x = psk_iq(text, baud, FS, off, rng=rng, snr_db=12)
        d = PskDecoder(FS, baud)
        got = norm(run(d, x))
        print(f"PSK {baud} off {off}: {got!r} q={d.stats.quality:.2f}")
        assert "IU4JNR IU4JNR K" in got, (baud, off, got)


def test_psk_wrong_baud_is_garbage():
    x = psk_iq(TEXT + " " + TEXT, 62.5, FS, 3.0)
    d = PskDecoder(FS, 31.25)
    got = norm(run(d, x))
    assert "IU4JNR" not in got


def test_ddc_chain_192k():
    """Dal flusso IQ a 192 kHz fino al testo: RTTY e PSK a offset diversi dal centro."""
    fs = 192000.0
    n = int(fs * 14)
    rng = np.random.default_rng(4)
    for kind, args, f0, expect in (("rtty", (45.45,), 23456.0, "IU4JNR IU4JNR K"),
                                    ("psk", (31.25,), -31234.0, "IU4JNR IU4JNR K")):
        if kind == "rtty":
            x = rtty_iq(TEXT + " " + TEXT, args[0], fs, 0.0, rng=None)
            dec = RttyDecoder(2000.0, "45.45")
        else:
            x = psk_iq(TEXT + " " + TEXT, args[0], fs, 0.0)
            dec = PskDecoder(2000.0, args[0])
        t = np.arange(len(x))
        x = x * np.exp(2j * np.pi * f0 * t / fs) * 0.3
        x = x + 0.05 * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
        ddc = Ddc(fs)
        out = ""
        for i in range(0, len(x), 19200):
            out += dec.feed(ddc.feed(x[i:i + 19200].astype(np.complex64), f0 + 3.0))   # canale a +3 Hz dal vero
        got = norm(out)
        print(kind, repr(got))
        assert expect in got, (kind, got)


def _engine_run(stations, cfg, secs=40, fs=192000, center=14_085_000, scale=1e-4, noise=0.3, seed=5):
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    from flexcw.bands import all_ranges
    spots = []
    sm = SpotManager(cfg, spots.append)
    eng = SkimmerEngine(fs, center, cfg, sm.on_word)
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(seed)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (noise / np.sqrt(2))
    for kind, off, baud, text, amp in stations:
        reps = text + " "
        if kind == "rtty":
            y = rtty_iq(reps * 12, baud, fs, off)
        else:
            y = psk_iq(reps * 6, baud, fs, off)
        y = y[:n]
        x[:len(y)] += (amp * y).astype(np.complex64)
    x = (x * scale).astype(np.complex64)
    for i in range(0, len(x), 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
    return eng, spots


def _cfg(**kw):
    from flexcw.config import Config
    c = Config()
    c.min_spot_snr = 3.0
    c.spot_to_radio = False
    c.mode_auto = False                               # i test scelgono i modi (dalla 1.9 l'auto e' attivo di default)
    for k in ("cw", "rtty", "psk31", "psk63", "amtor", "pactor", "acars", "rds"):
        setattr(c, "mode_" + k, False)               # i test scelgono i modi (di default sono tutti attivi)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def test_engine_rtty_and_psk_spots():
    cfg = _cfg(mode_rtty=True, mode_psk31=True, mode_psk63=True)
    st = [("rtty", -5000, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0),
          ("rtty", -9000, 75.0, "CQ CQ DE DL1XYZ DL1XYZ K", 0.9),
          ("psk", 5000, 31.25, "CQ CQ DE JA1QRS JA1QRS K", 1.0),
          ("psk", 9000, 62.5, "CQ CQ DE I3ABC I3ABC K", 1.0)]
    eng, spots = _engine_run(st, cfg, secs=45)
    got = {s["call"]: s for s in spots}
    print({k: (v["mode"], v["freq_khz"], v["snr"]) for k, v in got.items()})
    exp = {"IU4JNR": ("RTTY 45.45", 14080.0), "DL1XYZ": ("RTTY 75", 14076.0),
           "JA1QRS": ("PSK31", 14090.0), "I3ABC": ("PSK63", 14094.0)}
    for c, (m, f) in exp.items():
        assert c in got, (c, list(got))
        assert got[c]["mode"] == m, (c, got[c]["mode"])
        assert abs(got[c]["freq_khz"] - f) < 0.2, (c, got[c]["freq_khz"])


def test_engine_modes_off_and_plan_limits():
    # solo CW attivo: RTTY/PSK non vengono decodificati
    cfg = _cfg(mode_cw=True)
    st = [("rtty", -5000, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0), ("psk", 5000, 31.25, "CQ CQ DE JA1QRS JA1QRS K", 1.0)]
    eng, spots = _engine_run(st, cfg, secs=30)
    assert not spots and not [c for c in eng.channels.values() if c.mode != "CW"], spots
    # RTTY acceso ma segnale fuori dal bandplan digitale (14110): ignorato
    cfg = _cfg(mode_rtty=True)
    st = [("rtty", 25000, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0)]
    eng, spots = _engine_run(st, cfg, secs=30)
    assert not spots and not eng.channels, spots
    # RTTY manuale con baud sbagliato non produce spot
    cfg = _cfg(mode_rtty=True, rtty_baud="100")
    st = [("rtty", -5000, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0)]
    eng, spots = _engine_run(st, cfg, secs=30)
    assert not spots, spots


def test_engine_noise_gives_no_digital_channels():
    cfg = _cfg(mode_rtty=True, mode_psk31=True, mode_psk63=True)
    eng, spots = _engine_run([], cfg, secs=30, noise=1.0)
    assert not spots and len(eng.channels) <= 1, (spots, len(eng.channels))


def test_config_and_ranges_and_adif():
    import tempfile
    from flexcw.config import Config
    from flexcw.bands import all_ranges, active_plan, DEFAULT_DIGITAL_PLAN
    from flexcw.logbook import export_adif
    c = Config()
    assert all(getattr(c, "mode_" + k) for k in ("cw", "rtty", "psk31", "psk63", "amtor", "pactor"))
    for k in ("rtty", "psk31", "psk63", "amtor", "pactor", "acars", "rds", "vdl2", "packet"):      # dalla 1.2.1 sono tutti attivi
        setattr(c, "mode_" + k, False)
    assert c.mode_auto, "dalla 1.9 il riconoscimento automatico e' attivo di default"
    c.mode_auto = False
    assert c.mode_cw and not c.mode_rtty and c.bandplan_dig["20m"] == [14070.0, 14099.0]
    cw, dig, _ = all_ranges(c, 14_050_000, 192000)
    assert cw and not dig                       # solo CW di default
    c.mode_rtty = True
    cw, dig, _ = all_ranges(c, 14_085_000, 192000)
    assert dig == [(14_070_000.0, 14_099_000.0)], dig          # mai oltre il bandplan digitale
    assert all(hi <= 14_070_000.0 for lo, hi in cw)
    c.mode_cw = False
    assert active_plan(c) is c.bandplan_dig
    c.mode_rtty = False
    c.mode_hfpacket = c.mode_wspr = False
    c.sanitize()
    assert c.mode_cw                                           # almeno un modo resta attivo
    c.bandplan_dig = {"20m": [14100, 14090]}
    c.sanitize()
    assert c.bandplan_dig["20m"] == DEFAULT_DIGITAL_PLAN["20m"]
    with tempfile.TemporaryDirectory() as d:
        f = d + "/a.adi"
        export_adif([dict(call="IU4JNR", time=0, freq_khz=14080.0, snr=20, wpm=45, mode="RTTY 45.45", band="20m"),
                     dict(call="I3ABC", time=0, freq_khz=14090.0, snr=20, wpm=31, mode="PSK31", band="20m"),
                     dict(call="DL1XYZ", time=0, freq_khz=14030.0, snr=20, wpm=20, band="20m")], f)
        t = open(f).read()
    assert "<MODE:4>RTTY" in t and "<MODE:3>PSK<SUBMODE:5>PSK31" in t.replace("<BAND", "<BAND") or "<MODE:3>PSK" in t
    assert "<MODE:2>CW" in t


def test_cq_flag_on_spots():
    from flexcw.config import Config
    from flexcw.spots import SpotManager

    class Ch:
        def __init__(self):
            self.words, self.votes, self.snr, self.freq, self.text, self.call = [], {}, 30.0, 14_030_000.0, "", ""
            self.mode, self.mode_label, self.wpm = "CW", "CW", 20.0
            class D: quality, wpm = 0.9, 20
            self.dec = D()
    c = Config(); c.min_votes = 1; c.verify_similar = False
    out = []
    sm = SpotManager(c, out.append)
    a = Ch(); a.words = ["CQ", "DE", "IU4JNR", "IU4JNR"]
    sm.on_word(a, "IU4JNR")
    b = Ch(); b.freq = 14_040_000.0; b.words = ["QSL", "TNX", "I3ABC", "73"]
    sm.on_word(b, "I3ABC")
    d = {s["call"]: s["cq"] for s in out}
    assert d == {"IU4JNR": True, "I3ABC": False}, d


def test_amtor_fec_and_arq_baseband():
    from flexcw.digital import AmtorDecoder
    rng = np.random.default_rng(11)
    text = "CQ CQ CQ DE IU4JNR IU4JNR PSE K " * 3
    for kind, bits in (("FEC", amtor_fec_bits(text)), ("ARQ", amtor_arq_bits(text, rng))):
        for rev in (False, True):
            x = fsk_bits_iq(bits, 100.0, FS, 7.0, 170.0, reverse=rev)
            x = x + (0.08 * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))).astype(np.complex64)
            d = AmtorDecoder(FS)
            got = norm(run(d, x))
            print(kind, "inv" if rev else "norm", d.kind, repr(got[:60]))
            assert d.kind == kind, (kind, rev, d.kind)
            assert "IU4JNR IU4JNR PSE K" in got, (kind, rev, got)


def test_pactor_baseband_and_crc_autodetect():
    from flexcw.digital import PactorDecoder
    rng = np.random.default_rng(12)
    text = "CQ CQ CQ DE IU4JNR IU4JNR PACTOR K " * 4
    for baud in (100.0, 200.0):
        for var in ((True, 0xFFFF, 0xFFFF, 0, True, True), (False, 0, 0, 1, False, False)):
            bits = pactor_frames_bits(text, baud, rng, var)
            x = fsk_bits_iq(bits, baud, FS, -5.0, 200.0)
            x = x + (0.08 * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))).astype(np.complex64)
            d = PactorDecoder(FS)
            got = norm(run(d, x))
            print("PACTOR", baud, d.label(), repr(got[:50]))
            assert d.sel == baud, (baud, var, d.sel)
            assert "IU4JNR IU4JNR PACTOR K" in got, (baud, var, got)


def test_fskmulti_recognises_each_mode():
    from flexcw.digital import FskMulti
    rng = np.random.default_rng(13)
    t = "CQ CQ CQ DE IU4JNR IU4JNR PSE K " * 4
    cases = [("RTTY 45.45", rtty_iq(t, 45.45, FS, 3.0)),
             ("RTTY 75", rtty_iq(t, 75.0, FS, 3.0)),
             ("AMTOR-FEC", fsk_bits_iq(amtor_fec_bits(t), 100.0, FS, 3.0, 170.0)),
             ("AMTOR-ARQ", fsk_bits_iq(amtor_arq_bits(t, rng), 100.0, FS, 3.0, 170.0)),
             ("PACTOR 100", fsk_bits_iq(pactor_frames_bits(t, 100.0, rng), 100.0, FS, 3.0, 200.0)),
             ("PACTOR 200", fsk_bits_iq(pactor_frames_bits(t, 200.0, rng), 200.0, FS, 3.0, 200.0))]
    for exp, x in cases:
        x = x + (0.08 * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))).astype(np.complex64)
        d = FskMulti(FS, "auto")
        got = norm(run(d, x))
        print(exp, "->", d.label(), repr(got[:40]))
        assert d.label() == exp, (exp, d.label())
        assert "IU4JNR IU4JNR PSE K" in got, (exp, got)


def test_engine_auto_recognition():
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    from flexcw.bands import all_ranges
    cfg = _cfg(mode_auto=True, mode_cw=False)
    fs, center, secs = 192000, 14_085_000, 45
    spots, info = [], []
    sm = SpotManager(cfg, spots.append)
    eng = SkimmerEngine(fs, center, cfg, sm.on_word)
    eng.on_info = info.append
    cw, dig, _ = all_ranges(cfg, center, fs)
    eng.set_center(center, cw, dig)
    rng = np.random.default_rng(21)
    n = int(fs * secs)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    def put(y, amp=1.0):
        y = y[:n]
        x[:len(y)] += (amp * y).astype(np.complex64)
    t = lambda call: ("CQ CQ DE %s %s K " % (call, call)) * 8
    put(rtty_iq(t("IU4JNR"), 45.45, fs, -9000.0))
    put(fsk_bits_iq(amtor_fec_bits(t("DL1XYZ")), 100.0, fs, -3000.0, 170.0))
    put(fsk_bits_iq(pactor_frames_bits(t("JA1QRS"), 100.0, rng), 100.0, fs, 3000.0, 200.0))
    put(psk_iq(t("I3ABC"), 31.25, fs, 9000.0))
    x = (x * 1e-4).astype(np.complex64)
    for i in range(0, len(x), 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
    got = {s["call"]: s["mode"] for s in spots}
    print(got, info)
    exp = {"IU4JNR": "RTTY 45.45", "DL1XYZ": "AMTOR-FEC", "JA1QRS": "PACTOR 100", "I3ABC": "PSK31"}
    for c, m in exp.items():
        assert got.get(c) == m, (c, got)
    assert any("Riconosciuto AMTOR-FEC" in i for i in info), info


def test_lexicon_splitting():
    from flexcw.lexicon import split_word, resegment_text
    exp = {"CQDX": "CQ DX", "CQDE": "CQ DE", "QRZDE": "QRZ DE", "TNXFBQSO": "TNX FB QSO",
           "CQCQDEIU4JNRK": "CQ CQ DE IU4JNR K", "DEI3ABC": "DE I3ABC", "GRAZIEMILLE": "GRAZIE MILLE",
           "BUONASERAOM": "BUONASERA OM", "MYNAMEIS": "MY NAME IS", "UR599": "UR 599",
           "IU4JNR": "IU4JNR", "IU4JNK": "IU4JNK", "DL1XYZ": "DL1XYZ", "HELLO": "HELLO", "XQZTV": "XQZTV",
           "A?B": "A?B", "ANTENNA": "ANTENNA"}
    for w, e in exp.items():
        assert " ".join(split_word(w)) == e, (w, split_word(w))
    assert resegment_text("CQDX CQDX DEIU4JNR") == "CQ DX CQ DX DEIU4JNR"   # l'ultima parola (in corso) non si tocca
    assert resegment_text("CQDX DEIU4JNR K") == "CQ DX DE IU4JNR K"


def test_engine_splits_glued_cw():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_dsp import synth
    from flexcw.config import Config
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    cfg = Config(); cfg.min_spot_snr = 3.0; cfg.spot_to_radio = False
    spots, words = [], []
    sm = SpotManager(cfg, spots.append)
    eng = SkimmerEngine(192000, 14_050_000, cfg, lambda ch, w: (words.append(w), sm.on_word(ch, w)))
    x = synth(192000, 50, [(-20000, 20, "CQCQDEIU4JNRIU4JNRK CQCQDEIU4JNRIU4JNRK ", 1.0)])
    for i in range(0, len(x), 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
    print(words[:14], [s["call"] for s in spots])
    assert "CQ" in words and "DE" in words and "IU4JNR" in words, words[:20]
    assert any(s["call"] == "IU4JNR" for s in spots)
    assert not any(len(w) > 12 for w in words), words


def test_engine_rtty_fine_afc_and_window_pin():
    """L'AFC fine misura i toni al decimo di Hz (anche fuori centro dei bin) e aprire la finestra di decodifica
    su un canale RTTY non crea canali CW fantasma."""
    for off in (-3000.0, -2987.0, -3023.0):
        cfg = _cfg(mode_rtty=True, mode_cw=True)
        eng, spots = _engine_run([("rtty", off, 45.45, "CQ CQ DE IU4JNR IU4JNR K", 1.0)], cfg, secs=30, center=7_038_300)
        ch = [c for c in eng.channels.values() if c.mode != "CW"]
        assert len(ch) == 1 and abs(ch[0].freq - (7_038_300 + off)) < 8.0, (off, [c.freq for c in ch])
        assert "IU4JNR" in ch[0].raw, ch[0].raw[-60:]
        assert eng.pin(ch[0].id) and ch[0].pinned
        assert [c.mode for c in eng.channels.values()] == ["RTTY"], [c.mode for c in eng.channels.values()]
        eng.unpin(ch[0].id)


def test_engine_rtty_wide_shift_ddk9():
    """DDK9 (10100,8 kHz, 50 baud, shift 450 Hz) e altri shift (850 Hz), nei due versi dei toni."""
    import test_digital as T
    orig = T.rtty_iq
    try:
        for shift, rev in ((450.0, False), (450.0, True), (850.0, False)):
            T.rtty_iq = lambda t, b, fs, o, shift=shift, rev=rev, **k: orig(t, b, fs, o, shift=shift, reverse=rev)
            cfg = _cfg(mode_rtty=True, mode_cw=True)
            eng, spots = _engine_run([("rtty", -24200.0, 50.0, "WETTER DWD OFFENBACH 1018 HPA NNW 5 BFT 12 GRAD", 1.0)],
                                     cfg, secs=40, center=10_125_000)
            ch = [c for c in eng.channels.values() if c.mode != "CW"]
            assert len(ch) == 1, (shift, rev, [c.mode for c in eng.channels.values()])
            assert "OFFENBACH 1018 HPA" in " ".join(ch[0].raw.split()), (shift, rev, ch[0].raw[-80:])
            assert abs(ch[0].freq - 10_100_800) < 10.0, ch[0].freq
            assert ch[0].mode_label == "RTTY 50", ch[0].mode_label
    finally:
        T.rtty_iq = orig


def test_two_cw_stations_450hz_apart_are_not_rtty():
    from test_dsp import keying
    cfg = _cfg(mode_rtty=True, mode_cw=True)
    cfg.bandplan_dig["30m"] = [10100.0, 10150.0]
    fs, secs = 192000, 30
    n = fs * secs
    rng = np.random.default_rng(2)
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * (0.3 / np.sqrt(2))
    t = np.arange(n) / fs
    for off, txt, wpm in ((-24200.0, "CQ CQ DE I3ABC I3ABC K ", 20), (-23750.0, "TEST DE DL1XYZ DL1XYZ 599 ", 17)):
        y = keying(txt * 40, wpm, fs)[:n]
        x[:len(y)] += (y * np.exp(2j * np.pi * off * t[:len(y)])).astype(np.complex64)
    from flexcw.dsp import SkimmerEngine
    from flexcw.spots import SpotManager
    from flexcw.bands import all_ranges
    spots = []
    sm = SpotManager(cfg, spots.append)
    eng = SkimmerEngine(fs, 10_125_000, cfg, sm.on_word)
    cw, dig, _ = all_ranges(cfg, 10_125_000, fs)
    eng.set_center(10_125_000, cw, dig)
    x = (x * 1e-4).astype(np.complex64)
    seen_rtty = False
    for i in range(0, n, 4800):
        eng.feed(x[i:i + 4800])
        eng.process_pending()
        seen_rtty = seen_rtty or any(c.mode == "RTTY" for c in eng.channels.values())
    assert not seen_rtty, "due stazioni CW a 450 Hz sono state scambiate per RTTY"
    assert {s["call"] for s in spots} >= {"I3ABC", "DL1XYZ"}, [s["call"] for s in spots]


def test_config_migrates_30m_digital_plan():
    from flexcw.config import Config
    c = Config()
    assert c.bandplan_dig["30m"] == [10100.0, 10150.0]


def test_shift_is_chosen_automatically_and_gen_hf_has_no_digital_plan():
    for shift in (425.0, 450.0):
        d = RttyDecoder(FS, "auto", shift=450.0 if shift == 425.0 else 425.0)       # partenza con lo shift sbagliato
        x = rtty_iq(TEXT * 3, 50.0, FS, 0.0, shift=shift)
        run(d, x)
        assert d.shift == shift and d.shift_fixed, (shift, d.shift)
    from flexcw.config import Config
    from flexcw.bands import all_ranges
    c = Config()
    c.wide_band = "GEN HF"
    c.bandplan_dig["30m"] = [10130.0, 10150.0]               # piano digitale delle bande: in GEN HF non conta
    cw, dig, _ = all_ranges(c, 10_125_000, 192000)
    assert dig and dig[0][0] <= 10_029_000 and dig[-1][1] >= 10_221_000, dig
    assert cw and cw[0][0] <= 10_029_000 and cw[-1][1] >= 10_221_000, cw


def test_psk31_inside_cw_zone_is_decoded():
    """40 m: CW (7000-7070) e digitale (7035-7060) si sovrappongono; col riconoscimento automatico il PSK31 va decodificato."""
    for auto in (True, False):
        cfg = _cfg(mode_cw=True, mode_psk31=True, mode_psk63=True, mode_rtty=True, mode_auto=auto)
        eng, spots = _engine_run([("psk", -3000, 31.25, "CQ CQ DE JA1QRS JA1QRS K", 1.0)], cfg, secs=45, center=7_038_300)
        got = {s["call"]: s for s in spots}
        assert "JA1QRS" in got and got["JA1QRS"]["mode"] == "PSK31", (auto, spots, [(c.mode, c.freq) for c in eng.channels.values()])
        assert abs(got["JA1QRS"]["freq_khz"] - 7035.3) < 0.2, got["JA1QRS"]


def test_rtty_scope():
    """L'oscilloscopio: inviluppi mark/space alternati (croce XY), toni a 170 Hz, scostamento piccolo se accordato."""
    d = RttyDecoder(FS, "45.45")
    x = rtty_iq(TEXT * 3, 45.45, FS, 0.0)
    run(d, x)
    sc = d.scope()
    assert sc is not None and len(sc["m"]) > 200 and len(sc["m"]) == len(sc["s"])
    assert abs((sc["fhi"] - sc["flo"]) - 170.0) < 15.0, sc["shift"]
    m, s = sc["m"] / max(sc["m"].max(), 1e-9), sc["s"] / max(sc["s"].max(), 1e-9)
    # croce: quando uno dei due e' alto l'altro e' basso (correlazione negativa)
    assert float(np.corrcoef(m, s)[0, 1]) < -0.5, float(np.corrcoef(m, s)[0, 1])
    assert sc["off"] is not None and abs(sc["off"]) < 15.0, sc["off"]
    assert sc["spec"] is not None and len(sc["spec"]["db"]) > 100
    # con un segnale spostato di 25 Hz l'indicatore lo vede (AFC lo insegue, ma lo scostamento e' misurato)
    d2 = RttyDecoder(FS, "45.45")
    run(d2, rtty_iq(TEXT * 3, 45.45, FS, 25.0))
    assert abs(d2.scope()["flo"] + d2.scope()["fhi"]) / 2 > 10.0
    # tramite FskMulti (come nei canali del motore)
    from flexcw.digital import FskMulti
    f = FskMulti(FS)
    run(f, x)
    assert f.scope() is not None


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
if __name__ == "__main__":
    for t in TESTS:
        t0 = time.time()
        t()
        print(f"ok  {t.__name__} ({time.time() - t0:.1f}s)")
    print("OK")
