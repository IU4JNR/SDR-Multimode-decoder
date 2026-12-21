"""Ascolto broadcast MW/FM: regioni EiBi, stazioni, S-meter, S/N, SINPO, registrazione AM in MP3, rapporto, logo."""
import os, sys, tempfile, time, json, io
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["APPDATA"] = tempfile.mkdtemp()
import numpy as np
from flexcw import bcview as bc
from flexcw.eibi import EibiDB

HDR = "kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop\n"
ROWS = ["1008;0000-2400;;I;Radio Uno;I;Eu;;1;;", "1008;0000-2400;;CHN;Radio Cina;C;As;;1;;",
        "810;0000-2400;;USA;WGY Test;E;NAm;;1;;", "1440;0600-0700;;ARG;Radio Argentina;S;SAm;;1;;",
        "531;0000-2400;;ALG;Alger;A;NAf;;1;;", "1215;0000-2400;;OZ;Radio Oz;E;Oc;;1;;", "1600;0000-2400;;X;Mistero;E;Zz;;1;;"]
ROWS += [f"{20000 + i};0000-2400;;X;Riempimento {i};E;Eu;;1;;" for i in range(1200)]


def main():
    # regioni
    for t, r in (("Eu", "EU"), ("WEu", "EU"), ("NAm", "NA"), ("CAm", "NA"), ("SAm", "SA"), ("NAf", "AF"), ("ME", "ME"),
                 ("FE", "AS"), ("SEA", "AS"), ("Oc", "OC"), ("Zz", None), ("", None)):
        assert bc.region_of(t) == r, (t, bc.region_of(t))
    db = EibiDB(); db.load_text(HDR + "\n".join(ROWS) + "\n", "s.csv")
    now = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, 0))
    now = __import__("calendar").timegm((2026, 12, 21, 12, 0, 0))
    allst = bc.stations(db, bc.MW_LO, bc.MW_HI, now, None, True)
    names = [s["station"] for s in allst]
    assert "Radio Uno" in names and "Radio Cina" in names and "Radio Argentina" not in names      # 0600-0700: non attiva a mezzogiorno
    assert [s["station"] for s in bc.stations(db, 531, 1710, now, {"EU"})] == ["Radio Uno"]
    assert {s["station"] for s in bc.stations(db, 531, 1710, now, {"EU", "AS"})} == {"Radio Uno", "Radio Cina"}
    assert "Radio Argentina" in [s["station"] for s in bc.stations(db, 531, 1710, now, {"SA"}, active_only=False)]
    assert "Mistero" in names and all(s["khz"] <= 1710 for s in allst)
    assert [s["khz"] for s in allst] == sorted(s["khz"] for s in allst)
    # S-meter e S/N dal panadapter
    N, df, center = 2048, 100.0, 1_000_000.0
    spec = (-110 + np.random.RandomState(1).randn(N) * 1.0).astype(np.float32)
    k = N // 2 + int(8000 / df)
    spec[k - 1:k + 2] = -70.0
    pk, nz, snr = bc.measure(spec, df, center, center + 8000.0, 8000.0)
    assert abs(pk + 70) < 0.5 and abs(nz + 110) < 1.5 and 38 < snr < 42, (pk, nz, snr)
    assert bc.measure(spec, df, center, center + 5e6, 8000.0) is None
    assert bc.s_units(-73.0) == (9, 0) and bc.s_units(-53.0) == (9, 20) and bc.s_units(-97.0) == (5, 0) and bc.s_units(-200) == (0, 0)
    assert bc.s_text(-53.0) == "S9+20 dB" and bc.s_text(-79.0) == "S8"
    # SINPO
    assert bc.sinpo_valid("43433") and not bc.sinpo_valid("43463") and not bc.sinpo_valid("4343")
    assert bc.sinpo_suggest(25.0, -60.0) == "55555", bc.sinpo_suggest(25.0, -60.0)
    low = bc.sinpo_suggest(3.0, -105.0)
    assert bc.s_units(-105.0) == (4, 0) and bc.sinpo_valid(low) and low[0] == "3" and low[2] == "2", low
    assert bc.sinpo_valid(bc.sinpo_suggest(None, None))
    # registrazione AM: portante +10 kHz dal centro con tono a 1 kHz al 60 %
    fs, off, secs = 192000.0, 10000.0, 3.0
    n = int(fs * secs)
    t = np.arange(n) / fs
    am = (1.0 + 0.6 * np.sin(2 * np.pi * 1000.0 * t)) * np.exp(2j * np.pi * off * t)
    iq = (am * 0.3 + (np.random.RandomState(2).randn(n) + 1j * np.random.RandomState(3).randn(n)) * 0.01).astype(np.complex64)
    rec = bc.AmRecorder(fs, 1_000_000.0 + off, seconds=secs)
    done = False
    for i in range(0, n, 4096):
        done = rec.feed(iq[i:i + 4096], 1_000_000.0)
    assert done and rec.progress == 1.0
    pcm, rate = rec.audio()
    assert rate == 16000 and abs(len(pcm) - 16000 * secs) < 200, len(pcm)
    sp = np.abs(np.fft.rfft(pcm[2000:-2000].astype(float) * np.hanning(len(pcm) - 4000)))
    fpk = np.argmax(sp) * 16000.0 / (len(pcm) - 4000)
    assert abs(fpk - 1000.0) < 5, fpk                                   # il tono a 1 kHz e' recuperato
    assert np.abs(pcm).max() > 15000                                    # normalizzato
    # fuori dal filtro da 8 kHz (portante a +30 kHz): quasi silenzio rispetto al segnale giusto
    rec2 = bc.AmRecorder(fs, 1_000_000.0 + off + 30000.0, seconds=secs)
    for i in range(0, n, 4096):
        rec2.feed(iq[i:i + 4096], 1_000_000.0)
    a2 = np.concatenate(rec2.parts)
    a1 = np.concatenate(rec.parts)
    assert np.std(a2) < 0.05 * np.std(a1) + 1e-3 or np.mean(a2) < 0.1 * np.mean(a1)
    # MP3
    p = bc.report_paths("Radio Uno/Test", 1008.0, now)
    assert p.endswith("Radio_Uno_Test_1008kHz_20261221_120000UTC.mp3"), p
    sz = bc.save_mp3(p, pcm, rate)
    data = open(p, "rb").read()
    assert sz == len(data) and 15000 < sz < 25000, sz                    # 3 s a 48 kbps
    assert data[:2] == b"\xff\xfb" or data[:3] == b"ID3" or (data[0] == 0xFF and data[1] & 0xE0 == 0xE0), data[:4]
    # rapporto
    subj, body = bc.report_texts("Radio Uno", 1008.0, "43433", "IU4JNR", "JN64CD", snr_db=22.0, dbm=-70.0, mp3_name=os.path.basename(p), now=now)
    assert "SINPO 43433" in subj and "IU4JNR" in body and "1008 kHz" in body and "12:00 UTC" in body and "S9" in body and ".mp3" in body
    s2, b2 = bc.report_texts("Radio Uno", 1008.0, "43433", "IU4JNR", "JN64CD", now=now, lang="en")
    assert s2.startswith("Reception report") and "Dear Sirs" in b2
    u = bc.mailto_url("qsl@example.org", subj, body)
    assert u.startswith("mailto:qsl%40example.org?subject=") and "%0A" in u and " " not in u
    # logo da "Wikipedia" simulato
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (400, 300), (200, 30, 30)).save(buf, "JPEG")
    calls = []

    def fetch(url, timeout=12):
        calls.append(url)
        if "list=search" in url:
            return json.dumps({"query": {"search": [{"title": "Radio Uno"}]}}).encode()
        if "page/summary" in url:
            return json.dumps({"thumbnail": {"source": "https://upload.wikimedia.org/x.jpg"}}).encode()
        return buf.getvalue()
    lc = bc.LogoCache(fetch=fetch, directory=tempfile.mkdtemp())
    got = []
    lc.on_ready = lambda n, p: got.append(n)
    assert lc.get("Radio Uno", background=False) and os.path.exists(lc.path_for("Radio Uno"))
    assert Image.open(lc.path_for("Radio Uno")).format == "PNG" and Image.open(lc.path_for("Radio Uno")).width <= 220
    n0 = len(calls)
    assert lc.get("Radio Uno") == lc.path_for("Radio Uno") and len(calls) == n0           # in cache: nessuna rete
    lc2 = bc.LogoCache(fetch=lambda u, timeout=12: (_ for _ in ()).throw(OSError("rete")), directory=tempfile.mkdtemp())
    assert lc2.get("Boh", background=False) is None and lc2.get("Boh", background=False) is None   # fallito: segnaposto, niente ripetizioni
    assert bc.initials("Radio Cina Int") == "RCI" and bc.placeholder_colors("A")[1] == "#ffffff"
    print("OK")


main()
