"""Classificazione euristica del segnale sotto il VFO dallo spettro del panadapter (GEN HF).

Non e' un decoder: stima il tipo di emissione da larghezza occupata, numero e distanza dei picchi. Se un canale
decodificato dal programma (CW, RTTY, PSK, AMTOR...) e' vicino al VFO, vale l'etichetta del decoder."""
import numpy as np

from .hfdl import HFDL_FREQS

_HFDL_KHZ = sorted(f for v in HFDL_FREQS.values() for f in v)


def _near_hfdl(vfo_hz):
    k = vfo_hz / 1000.0
    return any(abs(k - f) < 2.5 for f in _HFDL_KHZ)


def classify(spec_db, df, center, vfo_hz, channels=None):
    """spec_db: spettro in dB (bin crescenti in frequenza, il centro a N//2); df in Hz/bin; center e vfo_hz in Hz.
    Ritorna (etichetta, dettagli dict)."""
    if vfo_hz is None or spec_db is None or len(spec_db) < 16:
        return "", {}
    if channels:                                              # un decoder ha gia' agganciato il segnale (in USB sta sopra il VFO)
        cand = [c for c in channels if -300.0 <= c["freq"] - vfo_hz <= 3500.0]
        if cand:
            c = min(cand, key=lambda c: abs(c["freq"] - vfo_hz - 700.0))
            return (c.get("mode") or "CW"), dict(source="decoder", freq=c["freq"])
    N = len(spec_db)
    i0 = N // 2 + (vfo_hz - center) / df
    lo, hi = int(i0 - 800.0 / df), int(i0 + 6000.0 / df)
    if lo < 2 or hi > N - 2 or hi - lo < 6:
        return "", {}
    w = np.asarray(spec_db[lo:hi + 1], float)
    # rumore: mediana di una finestra larga attorno (robusta ai segnali), poi soglia
    wide = np.asarray(spec_db[max(0, int(i0 - 12000.0 / df)):min(N, int(i0 + 12000.0 / df))], float)
    noise = float(np.median(wide)) if len(wide) else float(np.median(w))
    thr = noise + 7.0
    wp = np.concatenate([w[:1], w, w[-1:]])
    s = (wp[:-2] + 2 * wp[1:-1] + wp[2:]) / 4.0                # media 1-2-1, bordi replicati
    near = slice(0, int(min(len(w), (4200.0 / df))))
    pk = int(np.argmax(s[near]))
    if s[pk] < thr:
        return "Nessun segnale", dict(noise=noise)
    gap = max(1, int(round(80.0 / df)))

    def runs(th):
        """Intervalli (a, b) in bin con s >= th, uniti se separati da meno di ~80 Hz."""
        out, a, last = [], None, None
        for i in range(len(s)):
            if s[i] >= th:
                if a is None:
                    a = i
                elif i - last > gap:
                    out.append((a, last))
                    a = i
                last = i
        if a is not None:
            out.append((a, last))
        return out

    def around(rs):
        return next((r for r in rs if r[0] <= pk <= r[1]), None)

    core_th = max(thr, float(s[pk]) - 18.0)
    core = around(runs(core_th)) or (pk, pk)
    floor_runs = runs(thr)
    floor = around(floor_runs) or core
    core_bw = (core[1] - core[0] + 1) * df
    floor_bw = (floor[1] - floor[0] + 1) * df
    det = dict(bw=floor_bw, core_bw=core_bw, noise=noise, crest=float(s[pk]) - noise, freq=center + (lo + floor[0] - N // 2) * df)
    narrow = 300.0
    med_floor = float(np.median(s[floor[0]:floor[1] + 1]))
    if floor_bw >= 4000.0 and core_bw <= 0.6 * floor_bw and float(s[pk]) - med_floor >= 12.0:
        return "AM (portante + bande laterali)", det
    # coppia di tracce strette (FSK / RTTY): due intervalli stretti a 100-1000 Hz uno dall'altro
    cr = runs(core_th)
    if len(cr) >= 2 and core_bw <= narrow:
        other = [r for r in cr if r != core and (r[1] - r[0] + 1) * df <= narrow]
        for r in other:
            sh = abs((r[0] + r[1]) / 2.0 - (core[0] + core[1]) / 2.0) * df
            if 100.0 <= sh <= 1000.0:
                det["shift"] = sh
                return f"FSK / RTTY (shift ~{sh:.0f} Hz)", det
    if core_bw <= 700.0:                                       # un'unica regione con due picchi distinti (shift piccoli)
        reg = s[core[0]:core[1] + 1]
        pks = [i for i in range(1, len(reg) - 1) if reg[i] >= reg[i - 1] and reg[i] > reg[i + 1]]
        if len(pks) >= 2:
            pks = sorted(pks, key=lambda i: -reg[i])[:2]
            sh = abs(pks[0] - pks[1]) * df
            valley = float(reg[min(pks) : max(pks) + 1].min())
            if 100.0 <= sh <= 1000.0 and float(reg[pks[1]]) - valley >= 2.0:
                det["shift"] = sh
                return f"FSK / RTTY (shift ~{sh:.0f} Hz)", det
    if core_bw <= narrow and floor_bw <= 600.0:
        return "Portante stretta (CW / PSK / tono)", det
    if floor_bw < 700.0:
        return "Dati a banda stretta (PACTOR / AMTOR / altri)", det
    if floor_bw < 1700.0:
        return "Dati a banda media (ALE / altri)", det
    if floor_bw <= 3800.0:
        if _near_hfdl(vfo_hz) and det["crest"] < 30.0 and core_bw > 1500.0:
            return "HFDL (probabile)", det
        return "SSB (voce) o dati a larga banda", det
    if floor_bw <= 11000.0:
        return "Banda larga (AM / broadcast / altro)", det
    return "Larga banda (altro)", det
