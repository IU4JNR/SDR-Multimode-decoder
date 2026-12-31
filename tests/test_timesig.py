"""DCF77 e MSF: codifica/lettura dei frame, decodifica da segnale IQ sintetico (rumore, offset di frequenza, fase del secondo
qualsiasi, bit sbagliato), scarto rispetto all'orologio, nessun falso positivo sul solo rumore."""
import calendar, datetime, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from flexcw import timesig as T

FS = 96000.0


def envelope_second(kind, bit, low_level, fs, mark=False, A=0, B=0):
    n = int(fs)
    e = np.ones(n)
    ramp = max(2, int(0.004 * fs))                       # fronti da 4 ms
    def off(a, b):
        i0, i1 = int(a * fs), int(b * fs)
        e[i0:i1] = low_level
        e[i0:i0 + ramp] = np.linspace(1, low_level, ramp)
        e[i1:i1 + ramp] = np.linspace(low_level, 1, ramp)[:len(e[i1:i1 + ramp])]
    if kind == "DCF77":
        if bit is None:
            return e                                     # secondo 59: nessun impulso
        off(0.0, 0.2 if bit else 0.1)
    else:
        if mark:
            off(0.0, 0.5)
        else:
            off(0.0, 0.1 + 0.1 * A + (0.1 * B if A else 0.0)) if (A or not B) else (off(0.0, 0.1), off(0.2, 0.3))
    return e


def make_signal(kind, start_utc, minutes, fs=FS, offset=-17000.0, noise=0.5, seed=1, flip=None, skew=0.37, bst=False):
    """Genera (IQ, istante UTC reale del primo campione). Il primo campione cade 'skew' secondi dentro un secondo."""
    rng = np.random.default_rng(seed)
    envs = []
    for m in range(minutes):
        t = start_utc + datetime.timedelta(minutes=m)
        if kind == "DCF77":
            local = t + datetime.timedelta(hours=1)
            bits = T.dcf77_bits(local + datetime.timedelta(minutes=1), cest=False)
            if flip and m == flip[0]:
                bits[flip[1]] ^= 1
            for s in range(60):
                envs.append(envelope_second(kind, bits[s] if s < 59 else None, 0.15, fs))
        else:
            A, B = T.msf_bits(t + datetime.timedelta(minutes=1), bst=bst)
            if flip and m == flip[0]:
                A[flip[1]] ^= 1
            for s in range(60):
                envs.append(envelope_second(kind, None, 0.0, fs, mark=(s == 0), A=A[s], B=B[s]))
    env = np.concatenate(envs)
    n = len(env)
    tt = np.arange(n) / fs
    iq = env * np.exp(2j * np.pi * offset * tt)
    iq = iq + (rng.normal(size=n) + 1j * rng.normal(size=n)) * noise / np.sqrt(2)
    cut = int(skew * fs)
    return iq[cut:].astype(np.complex64), start_utc + datetime.timedelta(seconds=skew)


def run(kind, iq, t_first_utc, offset=-17000.0, clock_skew=0.0, fs=FS, block=4800):
    ev = []
    dc = T.LfDownconverter(fs, offset)
    dec = T.TimeSigDecoder(kind, dc.fs_o, ev.append)
    wall0 = calendar.timegm(t_first_utc.timetuple()) + t_first_utc.microsecond / 1e6 + clock_skew
    pos = 0
    rng = np.random.default_rng(3)
    while pos < len(iq):
        n = int(rng.integers(block // 2, block * 2))
        x = dc.feed(iq[pos:pos + n])
        pos += n
        dec.feed(x, wall0 + min(pos, len(iq)) / fs)
    return dec, ev


def decoded(ev):
    return [e["decoded"] for e in ev if e.get("event") == "decoded"]


def main():
    # ---- frame
    d = datetime.datetime(2026, 12, 31, 23, 59)
    r, e = T.parse_dcf77(T.dcf77_bits(d, False)); assert r and r["local"] == d and r["utc"] == d - datetime.timedelta(hours=1) and r["dst_name"] == "CET", (r, e)
    r, e = T.parse_dcf77(T.dcf77_bits(datetime.datetime(2027, 7, 14, 8, 5), True)); assert r["dst"] and r["utc"].hour == 6 and r["weekday"] == 3
    bits = T.dcf77_bits(d, False)
    for i, why in ((0, "inizio"), (20, "s20"), (24, "minuto"), (31, "ora"), (40, "data")):
        b = list(bits); b[i] ^= 1
        r, e = T.parse_dcf77(b); assert r is None and e, (i, e)
    b = list(bits); b[25] = None; assert T.parse_dcf77(b)[0] is None
    A, B = T.msf_bits(datetime.datetime(2026, 7, 1, 8, 5), bst=True)
    r, e = T.parse_msf(A, B); assert r and r["local"].hour == 9 and r["utc"].hour == 8 and r["dst_name"] == "BST", (r, e)
    A2 = list(A); A2[41] ^= 1; assert T.parse_msf(A2, B)[0] is None
    A2 = list(A); A2[55] = 0; assert "marcatore" in T.parse_msf(A2, B)[1]
    # ---- DCF77 da IQ
    start = datetime.datetime(2026, 12, 31, 10, 20, 0)
    for noise, seed in ((0.4, 1), (2.0, 2)):
        iq, t0 = make_signal("DCF77", start, 5, noise=noise, seed=seed)
        dec, ev = run("DCF77", iq, t0)
        dd = decoded(ev)
        assert len(dd) >= 3, (noise, len(dd), dec.last_error, dec.status())
        want = [datetime.datetime(2026, 12, 31, 11, 22), datetime.datetime(2026, 12, 31, 11, 23)]     # locale CET = UTC+1, minuto successivo
        got = {x["local"] for x in dd}
        assert set(want) <= got or {datetime.datetime(2026, 12, 31, 11, 24)} <= got, (sorted(got),)
        for x in dd:
            assert x["dst_name"] == "CET" and abs(x["offset"]) < 0.25, (x["local"], x["offset"])
        assert dd[-1]["valid_run"] >= 2 and dec.state() == "synced", (dec.state(), dd[-1]["valid_run"])
        assert dec.status()["station"] == "DCF77" and dec.status()["level"] > -20
    # scarto dall'orologio del PC: +2,0 s
    iq, t0 = make_signal("DCF77", start, 4, noise=0.4, seed=4)
    dec, ev = run("DCF77", iq, t0, clock_skew=2.0)
    dd = decoded(ev); assert dd and all(1.75 < x["offset"] < 2.25 for x in dd), [x["offset"] for x in dd]
    # offset di frequenza della portante (la radio non e' esatta): +-30 Hz
    iq, t0 = make_signal("DCF77", start, 4, noise=0.4, seed=5, offset=-17030.0)
    dec, ev = run("DCF77", iq, t0, offset=-17000.0)
    assert len(decoded(ev)) >= 2, "portante spostata di 30 Hz"
    # un bit sbagliato in un minuto: quel minuto e' scartato per la parita', gli altri sono decodificati
    iq, t0 = make_signal("DCF77", start, 5, noise=0.4, seed=6, flip=(1, 30))
    dec, ev = run("DCF77", iq, t0)
    bad = [e for e in ev if e.get("event") == "bad"]
    assert len(bad) == 1 and "parita" in bad[0]["error"], [e.get("error") for e in bad]
    assert dec.minutes_bad == 1 and len(decoded(ev)) >= 2
    # ---- MSF da IQ
    start = datetime.datetime(2026, 7, 1, 8, 10, 0)
    for noise, seed in ((0.4, 7), (1.5, 8)):
        iq, t0 = make_signal("MSF", start, 5, noise=noise, seed=seed, offset=-36000.0, bst=True)
        dec, ev = run("MSF", iq, t0, offset=-36000.0)
        dd = decoded(ev)
        assert len(dd) >= 3, (noise, len(dd), dec.last_error, dec.status())
        for x in dd:
            assert x["dst_name"] == "BST" and x["utc"].hour == 8 and abs(x["offset"]) < 0.25, (x["utc"], x["local"], x["offset"])
        assert [x["utc"].minute for x in dd][:2] == [dd[0]["utc"].minute, dd[0]["utc"].minute + 1]
        assert dec.state() == "synced"
    # ---- solo rumore: nessuna decodifica, nessun falso positivo
    rng = np.random.default_rng(9)
    for kind in ("DCF77", "MSF"):
        n = int(FS * 200)
        iq = ((rng.normal(size=n) + 1j * rng.normal(size=n)) * 0.3).astype(np.complex64)
        dec, ev = run(kind, iq, datetime.datetime(2026, 12, 31, 10, 0, 0))
        assert not decoded(ev) and dec.state() in ("searching", "weak", "locked", "receiving"), (kind, dec.state())
    # ---- integrazione nel WideEngine (flag di configurazione, centro IQ qualunque, portante fuori banda)
    from flexcw.config import Config
    from flexcw.wide import WideEngine
    cfg = Config(); cfg.mode_dcf77 = True; cfg.mode_msf = False
    items, logs = [], []
    center = [77500.0 + 17000.0]
    eng = WideEngine(FS, cfg, lambda: (center[0], None), items.append, logs.append)
    iq, t0 = make_signal("DCF77", datetime.datetime(2026, 12, 31, 10, 20, 0), 4, noise=0.4, seed=11, offset=-17000.0)
    for i in range(0, len(iq), 9600):
        eng.process(iq[i:i + 9600])
    ts = [x for x in items if x.get("kind") == "TIME"]
    dec = [x for x in ts if x.get("event") == "decoded"]
    assert ts and all(x["station"] == "DCF77" and x["key"] == ("TIME", "DCF77") for x in ts) and len(dec) >= 2, (len(ts), len(dec), logs[-3:])
    assert dec[-1]["decoded"]["local"].minute in (22, 23, 24) and dec[-1]["state"] in ("decoded", "synced")
    assert "MSF" not in eng.ts and "DCF77" in eng.ts
    cfg.mode_dcf77 = False; eng.process(iq[:9600]); assert not eng.ts, "decoder fermato quando il flag si spegne"
    cfg.mode_dcf77 = True; center[0] = 14_050_000.0; n = len(items); eng.process(iq[:9600])
    assert not eng.ts and len(items) == n and any("fuori dalla banda IQ" in m for m in logs), logs
    print("OK")


main()
