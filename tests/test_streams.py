"""Modi di flusso SDRconnect: IQ Lite (canale ristretto centrato sul VFO) e Compact (solo audio demodulato)."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np

from test_dsp import keying
from test_sdrconnect import FakeSdrConnect
from flexcw.audioiq import AudioToIq
from flexcw.config import Config
from flexcw.sdrconnect import SdrConnectController


def _ctl(mode):
    cfg = Config()
    cfg.telnet_port = 0
    cfg.iq_mode = mode
    cfg.bandplan["20m"] = [14000, 14099]
    cfg.mode_cw, cfg.mode_rtty = True, False
    words = []
    ctl = SdrConnectController(cfg, lambda m: None, lambda s: None)
    ctl.spots.on_word_hook = None
    ctl.wait_s = 1.0
    return ctl, words


def test_audio_to_iq_sideband():
    fs = 48000
    t = np.arange(fs) / fs
    x = np.sin(2 * np.pi * 1500 * t)
    for lsb, sign in ((False, 1), (True, -1)):
        a = AudioToIq(fs, lsb)
        z = np.concatenate([a.feed(x[i:i + 2400]) for i in range(0, fs, 2400)])[2000:]
        sp = np.abs(np.fft.fft(z * np.hanning(len(z))))
        f = np.fft.fftfreq(len(z), 1 / fs)[np.argmax(sp)]
        rf = a.rf_center(0.0) + f                   # RF relativa al VFO
        print("lsb" if lsb else "usb", "tono audio 1500 Hz -> RF relativa", round(rf))
        assert abs(rf - sign * 1500) < 30
        img = np.sort(sp)[-2]
        assert sp.max() > 30 * np.median(sp)


def test_lite_follows_vfo():
    """IQ Lite: dichiarati 2 MS/s ma arrivano 192 kS/s centrati sul VFO: il motore usa il VFO come centro."""
    R, vfo = 192000, 14_030_000
    rng = np.random.default_rng(4)
    n = R * 30
    t = np.arange(n) / R
    x = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64) * 0.05
    y = keying("CQ CQ DE IU4JNR IU4JNR K " * 40, 22, R)[:n]
    x[:len(y)] += 0.5 * y * np.exp(2j * np.pi * 3000 * t[:len(y)])      # segnale a VFO + 3 kHz
    fake = FakeSdrConnect(rate=R, center=14_000_000, vfo=vfo, iq=x / 6000.0 * 6000.0 / 6000.0, declared=2_000_000)
    ctl, words = _ctl("auto")
    got = []
    ctl.spots.on_word = lambda ch, w: got.append(w)
    ctl.connect(f"127.0.0.1:{fake.port}")
    t0 = time.time()
    while time.time() - t0 < 30 and not (ctl.engine and ctl.stream_mode == "lite"):
        time.sleep(0.3)
    assert ctl.stream_mode == "lite", ctl.stream_mode
    assert abs(ctl.engine.center - vfo) < 1.0, ctl.engine.center
    ctl.disconnect()
    print("IQ Lite riconosciuto, centro", ctl.stream_mode)


def test_compact_audio():
    """Compact: solo audio demodulato (USB, tono CW a 1000 Hz sopra il VFO): decodifica del CW."""
    fs = 48000
    secs = 40
    n = fs * secs
    rng = np.random.default_rng(5)
    t = np.arange(n) / fs
    y = keying("CQ CQ DE IU4JNR IU4JNR K " * 60, 20, fs)[:n]
    audio = 0.4 * y * np.sin(2 * np.pi * 1000 * t[:len(y)]) + 0.01 * rng.normal(size=len(y))
    vfo = 14_030_000
    fake = FakeSdrConnect(rate=192000, center=14_030_000, vfo=vfo, audio=audio)
    ctl, _ = _ctl("compact")
    got = []
    ctl.spots.on_word = lambda ch, w: got.append(w)
    ctl.connect(f"127.0.0.1:{fake.port}")
    ctl.props["demodulator"] = "USB"
    t0 = time.time()
    while time.time() - t0 < 60 and sum("IU4JNR" in w for w in got) < 2:
        time.sleep(0.5)
    eng = ctl.engine
    freqs = [c.freq for c in eng.channels.values()] if eng else []
    ctl.disconnect()
    print("compact: parole", got[-6:], "canali a", [round(f - vfo) for f in freqs])
    assert ctl.stream_mode == "compact"
    assert sum("IU4JNR" in w for w in got) >= 2, got
    assert any(abs(f - (vfo + 1000)) < 60 for f in freqs), freqs


def test_late_iq_returns_from_compact():
    """Modo auto: l'audio arriva subito, l'IQ solo dopo 9 s (dispositivo avviato in ritardo): dopo il ripiego su
    Compact il programma deve tornare all'IQ completo."""
    rng = np.random.default_rng(6)
    audio = 0.01 * rng.normal(size=48000 * 40)
    iq = (0.3 * (rng.normal(size=192000 * 30) + 1j * rng.normal(size=192000 * 30))).astype(np.complex64)
    fake = FakeSdrConnect(rate=192000, center=14_030_000, vfo=14_030_000, audio=audio, iq=iq, iq_delay=9.0, secs=40)
    ctl, _ = _ctl("auto")
    ctl.connect(f"127.0.0.1:{fake.port}")
    t0 = time.time()
    seen_compact = False
    while time.time() - t0 < 60 and not (ctl.stream_mode == "full" and ctl.engine and seen_compact):
        seen_compact = seen_compact or ctl.stream_mode == "compact"
        time.sleep(0.3)
    ok = ctl.stream_mode == "full" and ctl.engine is not None
    ctl.disconnect()
    assert seen_compact, "il ripiego su Compact non c'e' stato"
    assert ok, ctl.stream_mode


TESTS = [test_audio_to_iq_sideband, test_lite_follows_vfo, test_compact_audio, test_late_iq_returns_from_compact]
if __name__ == "__main__":
    for t in TESTS:
        t()
        print("ok ", t.__name__)
    print("OK")
