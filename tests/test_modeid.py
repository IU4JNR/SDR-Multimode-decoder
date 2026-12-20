"""Test del classificatore del segnale sotto il VFO (spettri sintetici)."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flexcw.modeid import classify

N, DF, CENTER = 2048, 46.875, 14_100_000.0
rng = np.random.default_rng(3)


def spec(components):
    f = (np.arange(N) - N // 2) * DF + CENTER
    p = 10 ** (rng.normal(-100, 1.5, N) / 10)
    for f0, bw, db in components:
        if bw >= 300:                                   # emissione larga: forma piatta con bordi ripidi
            p += 10 ** ((-100 + db) / 10) / (1.0 + (np.abs(f - f0) / (bw / 2)) ** 12)
        else:                                           # portante: lobo della finestra di Hann (~3 bin)
            p += 10 ** ((-100 + db) / 10) * np.exp(-0.5 * ((f - f0) / (DF * 0.8)) ** 2)
    return 10 * np.log10(p)


def lab(comps, vfo):
    return classify(spec(comps), DF, CENTER, vfo)[0]


def test_all():
    v = 14_074_000.0
    assert lab([], v) == "Nessun segnale"
    assert lab([(v + 700, 30, 30)], v).startswith("Portante stretta")
    r = lab([(v + 1000, 30, 30), (v + 1170, 30, 30)], v)
    assert r.startswith("FSK / RTTY") and 130 <= float(r.split("~")[1].split()[0]) <= 215, r
    assert lab([(v + 1500, 400, 25)], v).startswith("Dati a banda stretta")
    assert lab([(v + 1400, 2400, 22)], v).startswith("SSB")
    r = lab([(v + 1000, 30, 30), (v + 1850, 30, 30)], v)
    assert r.startswith("FSK / RTTY") and 800 <= float(r.split("~")[1].split()[0]) <= 900, r
    # AM: portante forte con bande laterali larghe
    assert lab([(v, 40, 40), (v, 7000, 14)], v).startswith("AM"), lab([(v, 40, 40), (v, 7000, 14)], v)
    # il decoder ha la precedenza
    ch = [dict(freq=v + 500, mode="RTTY 45.45", rawn=10)]
    assert classify(spec([]), DF, CENTER, v, ch)[0] == "RTTY 45.45"
    print("modeid OK")


if __name__ == "__main__":
    test_all()
