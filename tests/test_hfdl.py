"""Test HFDL con segnali SINTETICI (trasmettitore di prova): nessun segnale reale."""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
from flexcw import hfdl as H
import hfdl_synth as S


def test_interleaver_bijective():
    for m in range(8):
        p = H.interleaver_perm(m)
        assert len(set(p.tolist())) == len(p), m


def test_fec_roundtrip():
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block())])
    for m1 in range(8):
        tx = H.encode_user_data(pdu, m1)
        soft = np.where(tx == 1, 255, 0).astype(np.uint8)
        out = H.decode_user_data(soft, m1)
        assert out[:len(pdu)] == pdu, m1
        rng = np.random.default_rng(m1)                               # bit morbidi con errori
        noisy = np.clip(soft.astype(int) + rng.integers(-110, 110, len(soft)), 0, 255)
        flip = rng.random(len(soft)) < 0.02
        noisy[flip] = 255 - noisy[flip]
        out = H.decode_user_data(noisy.astype(np.uint8), m1)
        assert out[:len(pdu)] == pdu, ("rumore", m1)
    print("  FEC+interleaver 8 modi OK")


def test_pdu_parse():
    ac = S.acars_block(text="HELLO HFDL")
    d = H.describe_pdu(S.mpdu_down([S.lpdu_data(ac)]), 8942.0, {})
    assert d["ok"] and "ACARS N123AB label H1" in d["text"] and "HELLO HFDL" in d["text"] and "Shannon" in d["who"], d
    bad = bytearray(S.mpdu_down([S.lpdu_data(ac)]))
    bad[1] ^= 1
    assert not H.describe_pdu(bytes(bad), 0, {})["ok"]
    d = H.describe_pdu(S.spdu(), 0, {})
    assert d["ok"] and d["kind"] == "SPDU" and "1234" in d["text"], d
    assert H.crc16_fcs(b"123456789") == 0x906E                         # CRC-16/X.25
    print("  parse OK")


def run_ota(m1, snr, **kw):
    got = []
    ch = H.HfdlChannel(54000.0, kw.pop("off", -3000.0), got.append)
    rng = np.random.default_rng(5)
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text=f"TEST M1={m1}"))])
    iq = S.to_iq(S.frame_symbols(pdu, m1, rng), 54000.0, off_hz=ch.off, snr_db=snr, **kw)
    for i in range(0, len(iq), 4096):
        ch.feed(iq[i:i + 4096])
    return got, ch


def test_ota():
    cases = [(0, 12, dict(f_err=20.0)), (1, 12, dict(f_err=-35.0)), (2, 15, dict(f_err=10.0)),
             (3, 22, dict(f_err=-15.0)), (4, 12, dict(f_err=25.0)), (7, 24, dict(f_err=5.0))]
    for m1, snr, kw in cases:
        t = time.time()
        got, ch = run_ota(m1, snr, **kw)
        ok = [g for g in got if g["ok"] and f"M1={m1}" in g["text"]]
        print(f"  m1={m1} {H.BIT_RATES[m1 & 3]} bps SNR {snr} dB: {len(ok)} frame ok, stats {ch.stats} ({time.time() - t:.1f}s)")
        assert ok, (m1, ch.stats)
        assert ok[0]["bps"] == H.BIT_RATES[m1 & 3] and ok[0]["double"] == (m1 >= 4)


def test_impairments():
    got, ch = run_ota(1, 14, f_err=30.0, shift=7, delay_sym=0.8, echo=0.25)
    assert any(g["ok"] for g in got), ch.stats
    got, ch = run_ota(2, 18, f_err=-20.0, delay_sym=1.0, echo=0.2, seed=3)
    assert any(g["ok"] for g in got), ch.stats
    print("  canale con eco OK")


def test_noise_only():
    ch = H.HfdlChannel(54000.0, -3000.0, lambda d: (_ for _ in ()).throw(AssertionError("falso allarme")))
    rng = np.random.default_rng(9)
    for _ in range(40):
        n = (rng.standard_normal(54000) + 1j * rng.standard_normal(54000)).astype(np.complex64)
        ch.feed(n)
    print("  solo rumore: rilevamenti", ch.stats["detect"], "frame", ch.stats["frames"])
    assert ch.stats["good"] == 0


def test_two_frames():
    got = []
    ch = H.HfdlChannel(54000.0, -3000.0, got.append)
    rng = np.random.default_rng(2)
    p1 = S.mpdu_down([S.lpdu_data(S.acars_block(text="FIRST"))])
    p2 = S.spdu()
    a = S.frame_symbols(p1, 1, rng)
    b = S.frame_symbols(p2, 1, rng)
    iq = S.to_iq(np.concatenate([a, np.zeros(2000, complex), b]), 54000.0, off_hz=ch.off, snr_db=14, f_err=12.0)
    for i in range(0, len(iq), 3000):
        ch.feed(iq[i:i + 3000])
    kinds = [g["kind"] for g in got if g["ok"]]
    assert kinds.count("MPDU") == 1 and kinds.count("SPDU") == 1, (kinds, ch.stats)
    print("  due frame consecutivi OK")


def test_wide_engine():
    """HFDL attraverso il motore dei decoder larghi (come nel programma): mode_hfdl + VFO sulla frequenza assegnata."""
    from flexcw.wide import WideEngine
    from flexcw.config import Config
    cfg = Config()
    cfg.mode_hfdl = True
    items, logs = [], []
    center, vfo = 8_942_000.0 + 1500.0, 8_942_000.0
    eng = WideEngine(54000.0, cfg, lambda: (center, vfo), items.append, logs.append)
    rng = np.random.default_rng(7)
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="VIA WIDE ENGINE"))], dst_gs=7)
    iq = S.to_iq(S.frame_symbols(pdu, 2, rng), 54000.0, off_hz=vfo - center, snr_db=16, f_err=8.0)
    for i in range(0, len(iq), 4096):
        eng.process(iq[i:i + 4096])
    hf = [i for i in items if i["kind"] == "HFDL"]
    assert hf and "VIA WIDE ENGINE" in hf[0]["text"] and "Shannon" in hf[0]["id"], (items, logs)
    assert abs(hf[0]["freq_khz"] - 8942.0) < 1e-6
    # fuori dalla banda IQ o senza modo HFDL: nessun canale
    cfg.mode_hfdl = False
    eng.process(iq[:4096])
    assert eng.hfdl is None
    print("  WideEngine HFDL OK:", hf[0]["text"][:70])


def test_multichannel():
    """Tre canali HFDL contemporanei nella stessa banda IQ (270 kS/s), con modulazioni diverse; uno fuori banda."""
    from flexcw.wide import WideEngine
    from flexcw.config import Config
    from flexcw.hfdl import hfdl_windows, HFDL_FREQS, parse_chans
    # finestre: tutti i canali coperti una sola volta, ciascuna entro lo span ammesso
    for rate in (192000.0, 250000.0):
        for band, fr in HFDL_FREQS.items():
            w = hfdl_windows(band, rate)
            got = sorted(k for _, g in w for k in g)
            assert got == sorted(fr), (band, rate)
            for c, g in w:
                assert (g[-1] - g[0]) * 1000.0 <= 0.85 * rate - 6400.0 + 1e-6
    assert parse_chans("8825, 8834,x") == [8825.0, 8834.0] and parse_chans("") == []
    cfg = Config()
    cfg.mode_hfdl = True
    cfg.hfdl_chans = "8912,8921,8927,9100"                      # 9100: fuori dalla banda IQ
    fs = 270000.0
    center = 8920000.0 + 1440.0
    items, logs = [], []
    eng = WideEngine(fs, cfg, lambda: (center, center), items.append, logs.append)
    rng = np.random.default_rng(11)
    tot = None
    for k, (khz, m1, txt) in enumerate(((8912, 0, "UNO"), (8921, 2, "DUE"), (8927, 4, "TRE"))):
        pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="CANALE " + txt))], dst_gs=7)
        iq = S.to_iq(S.frame_symbols(pdu, m1, rng), fs, off_hz=khz * 1000.0 - center, snr_db=24, f_err=6.0 * k, seed=20 + k)
        if tot is None:
            tot = iq
        else:
            n = max(len(tot), len(iq))
            tot = np.concatenate([tot, np.zeros(n - len(tot), np.complex64)]) + np.concatenate([iq, np.zeros(n - len(iq), np.complex64)])
    for i in range(0, len(tot), 8192):
        eng.process(tot[i:i + 8192])
    hf = [i for i in items if i["kind"] == "HFDL"]
    seen = {round(i["freq_khz"]): i["text"] for i in hf}
    for khz, txt in ((8912, "UNO"), (8921, "DUE"), (8927, "TRE")):
        assert khz in seen and ("CANALE " + txt) in seen[khz], (seen, logs)
    assert any("3 canali" in l and "fuori dalla banda IQ" in l and "9100" in l for l in logs), logs
    print("  multicanale OK:", sorted(seen))


def test_mirror_channels_no_duplicate():
    """Canali con portanti simmetriche rispetto al centro (8825 e 8977 con centro 8901): un solo segnale non deve comparire
    su due frequenze ne' far dire "I/Q invertiti"; con un flusso davvero invertito la frequenza giusta e' quella dei canali non ambigui."""
    from flexcw.wide import WideEngine
    from flexcw.config import Config
    fs, center = 270000.0, 8902400.0                          # portanti 8825+1,44 e 8977+1,44 kHz: -75,96 e +76,04 kHz (simmetriche)
    def run(invert):
        cfg = Config()
        cfg.mode_hfdl = True
        cfg.hfdl_chans = "8825,8942,8977"
        items, logs = [], []
        eng = WideEngine(fs, cfg, lambda: (center, center), items.append, logs.append)
        rng = np.random.default_rng(12)
        tot = None
        for k, (khz, txt) in enumerate(((8942, "MID"), (8942, "MID2"), (8942, "MID3"), (8825, "WEST"), (8825, "WEST2"))):
            pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="MIRROR " + txt))], dst_gs=7)
            iq = S.to_iq(S.frame_symbols(pdu, 0, rng), fs, off_hz=khz * 1000.0 - center, snr_db=24, f_err=3.0 * k, seed=70 + k)
            iq = np.concatenate([np.zeros(int(fs * 2.5 * k), np.complex64), iq])
            if tot is None:
                tot = iq
            else:
                n = max(len(tot), len(iq))
                tot = np.concatenate([tot, np.zeros(n - len(tot), np.complex64)]) + np.concatenate([iq, np.zeros(n - len(iq), np.complex64)])
        if invert:
            tot = np.conj(tot)
        for i in range(0, len(tot), 8192):
            eng.process(tot[i:i + 8192])
        return [i for i in items if i["kind"] == "HFDL"], logs
    hf, logs = run(False)
    seen = sorted({(round(i["freq_khz"]), i["text"].split("MIRROR ")[1][:5].strip()) for i in hf if "MIRROR " in i["text"]})
    print("  normale:", seen)
    assert (8942, "MID") in seen and (8825, "WEST") in seen and (8825, "WEST2") in seen, (seen, logs)
    assert not any(k == 8977 for k, _ in seen), seen
    assert not any("INVERTITI" in l for l in logs), logs
    hf, logs = run(True)
    seen = sorted({(round(i["freq_khz"]), i["text"].split("MIRROR ")[1][:5].strip()) for i in hf if "MIRROR " in i["text"]})
    print("  invertito:", seen)
    assert (8825, "WEST") in seen and (8825, "WEST2") in seen and any(k == 8942 for k, _ in seen) and not any(k == 8977 for k, _ in seen), seen
    assert any("INVERTITI" in l for l in logs), logs


def test_window_85_percent_192k():
    """A 192 kS/s la banda 8 MHz sta in una sola finestra da 15 canali (8825-8977 kHz) e il motore li ascolta tutti."""
    from flexcw.hfdl import hfdl_windows, HFDL_FREQS
    from flexcw.wide import WideEngine
    from flexcw.config import Config
    w = hfdl_windows("8 MHz", 192000)
    assert len(w) == 1 and len(w[0][1]) == 15 and w[0][1][0] == 8825 and w[0][1][-1] == 8977, w
    assert w[0][0] == 8905440, w                                # centro spostato di 3 kHz verso l'alto: 8977 a +73,0 kHz, 8825 a -79,0 kHz
    for band in HFDL_FREQS:
        for rate in (96000, 192000, 250000):
            for c, ch in hfdl_windows(band, rate):
                half = max(abs(f * 1000.0 + 1440.0 - c) for f in ch)
                assert half + 3000.0 <= rate / 2 - 4500.0 + 1.0 or len(ch) == 1, (band, rate, c, ch, half)
    cfg = Config()
    cfg.mode_hfdl = True
    cfg.hfdl_chans = ",".join(str(f) for f in w[0][1])
    logs = []
    eng = WideEngine(192000.0, cfg, lambda: (w[0][0], w[0][0]), lambda i: None, logs.append)
    rng = np.random.default_rng(1)
    for _ in range(40):
        eng.process((rng.normal(size=8192) + 1j * rng.normal(size=8192)).astype(np.complex64) * 1e-3)
    print("  ", [l for l in logs if "canali" in l][:2])
    assert any("15 canali" in l for l in logs) and not any("fuori" in l for l in logs), logs


def test_inverted_iq_and_recording():
    """Spettro speculare (I/Q invertiti): decodifica comunque; registrazione WAV del segnale e sua rilettura."""
    import os, tempfile, wave, struct
    from flexcw.wide import WideEngine
    from flexcw.config import Config
    from flexcw.hfdl import HfdlChannel, IqRecorder
    cfg = Config()
    cfg.mode_hfdl = True
    fs, center, vfo = 270000.0, 8_940_000.0, 8_942_000.0
    items, logs = [], []
    eng = WideEngine(fs, cfg, lambda: (center, vfo), items.append, logs.append)
    rng = np.random.default_rng(21)
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="SPECULARE"))], dst_gs=7)
    iq = S.to_iq(S.frame_symbols(pdu, 1, rng), fs, off_hz=vfo - center, snr_db=22, f_err=4.0, seed=3)
    iq = np.conj(iq).astype(np.complex64)                      # ricevitore con spettro invertito
    for i in range(0, len(iq), 8192):
        eng.process(iq[i:i + 8192])
    hf = [i for i in items if i["kind"] == "HFDL"]
    assert hf and "SPECULARE" in hf[0]["text"], (items, logs)
    assert any("INVERTITI" in l for l in logs), logs
    # registrazione: dial a 0 Hz, 10800 S/s; il file si decodifica con un canale a fs=10800, off=0
    iq = S.to_iq(S.frame_symbols(pdu, 1, rng), fs, off_hz=vfo - center, snr_db=24, f_err=4.0, seed=4)
    path = os.path.join(tempfile.mkdtemp(), "t.wav")
    rec = IqRecorder(fs, vfo - center, 6.0, path)
    for i in range(0, len(iq), 8192):
        rec.feed(iq[i:i + 8192])
    rec.finish()
    raw = open(path, "rb").read()
    assert raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    ch, sr = struct.unpack("<HI", raw[22:28])
    assert ch == 2 and sr == 10800
    a = np.frombuffer(raw[44:], "<f4")
    z = (a[0::2] + 1j * a[1::2]).astype(np.complex64)
    got = []
    c = HfdlChannel(10800.0, 0.0, got.append)
    for i in range(0, len(z), 2048):
        c.feed(z[i:i + 2048])
    assert any(d["ok"] and "SPECULARE" in d["text"] for d in got), (c.stats, len(z))
    print("  I/Q invertiti e registrazione OK:", len(z), "campioni")


def test_systable_and_position():
    from flexcw.hfdl import HFDL_FREQS, GS_NAMES, find_position, hfdl_windows
    from flexcw.hfdl_systable import SYSTABLE, SYSTABLE_VERSION
    assert SYSTABLE_VERSION == 52 and len(SYSTABLE) == 16
    assert GS_NAMES[15].startswith("Al Muharraq") and GS_NAMES[16].startswith("Agana")
    for i, (name, lat, lon, fr) in SYSTABLE.items():
        assert -90 <= lat <= 90 and -180 <= lon <= 180 and fr, i
    assert len(HFDL_FREQS) == 11
    assert sorted(f for v in HFDL_FREQS.values() for f in v) == sorted({f for v in SYSTABLE.values() for f in v[3]})
    for band in HFDL_FREQS:
        for c, ch in hfdl_windows(band, 250000.0):
            assert (max(ch) - min(ch)) * 1000.0 <= 0.85 * 250000.0 - 6400.0 + 1
    assert find_position("Performance data N123 45.5,-9.25 x") == ("N123", 45.5, -9.25)
    assert find_position("Frequency data DLH400 45.50,9.25")[1:] == (45.5, 9.25)
    assert find_position("Performance data X 95.0,10.0") is None and find_position("niente") is None
    print("  systable e posizione OK")


def test_channelizer():
    """Front end a FFT condiviso: decodifica a offset grandi (anche negativi) e con I/Q invertiti, come il filtro per canale."""
    from flexcw.hfdl import HfdlChannel, HfdlChannelizer
    from scipy.signal import resample_poly
    rng = np.random.default_rng(3)
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="CHANNELIZER"))], dst_gs=7)
    sym = S.frame_symbols(pdu, 2, rng)
    fs = 250000
    for off, inv in ((39600.0, False), (-60500.0, False), (39600.0, True), (0.0, False), (95000.0, False)):
        iq = S.to_iq(sym, 270000.0, off_hz=off, snr_db=18, f_err=20.0, seed=9)
        y = resample_poly(iq, 25, 27).astype(np.complex64)
        if inv:
            y = np.conj(y)
        got = []
        ch = HfdlChannel(float(fs), off, got.append, lambda m: None, invert=inv)
        cz = HfdlChannelizer(fs, [(off, inv)])
        for i in range(0, len(y), 4096):
            ch.feed_bb(cz.feed(y[i:i + 4096])[0], cz.cfg[0]["resid"])
        assert any(d["ok"] for d in got), (off, inv, ch.stats)
        assert abs(ch.stats["ferr"] - 20.0) < 8.0, ch.stats["ferr"]
    print("  canalizzatore OK")


def test_amplitude_independent():
    """Flussi IQ normalizzati (TCI: RMS ~5e-4) e flussi interi grandi devono dare lo stesso risultato."""
    from flexcw.hfdl import HfdlChannel, HfdlChannelizer
    from scipy.signal import resample_poly
    rng = np.random.default_rng(3)
    pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="AMPLITUDE"))], dst_gs=7)
    sym = S.frame_symbols(pdu, 2, rng)
    iq = S.to_iq(sym, 216000.0, off_hz=13440.0, snr_db=18, f_err=5.0, seed=9)
    y0 = resample_poly(iq, 8, 9).astype(np.complex64)
    for amp in (3000.0, 0.25, 1e-3, 1e-4):
        y = (y0 / np.abs(y0).max() * amp).astype(np.complex64)
        got = []
        ch = HfdlChannel(192000.0, 13440.0, got.append, lambda m: None)
        cz = HfdlChannelizer(192000, [(13440.0, False)])
        for i in range(0, len(y), 2048):
            ch.feed_bb(cz.feed(y[i:i + 2048])[0], cz.cfg[0]["resid"])
        assert any(d["ok"] for d in got), (amp, ch.stats)
    print("  indipendente dall'ampiezza OK")


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok ", n)
    print("OK")
