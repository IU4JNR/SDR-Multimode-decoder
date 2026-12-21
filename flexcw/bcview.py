"""Ascolto broadcast (schede MW e FM): elenco stazioni per regione da EiBi, misure del segnale (S-meter, S/N), codice SINPO,
registrazione di 20 s in MP3 (demodulazione AM dal flusso IQ), rapporto di ascolto per email e logo della stazione.

Tutto il calcolo e' qui, senza GUI, cosi' si prova con segnali sintetici."""
import datetime
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request

import numpy as np

from .config import config_dir

# ----------------------------------------------------------------------------------------------- regioni di ascolto
# Campo "Target" di EiBi (codici di zona di ricezione) -> regione dell'interfaccia
REGIONS = ("EU", "NA", "SA", "AF", "ME", "AS", "OC")
REGION_NAMES = {"EU": "Europa", "NA": "Nord America", "SA": "Sud America", "AF": "Africa", "ME": "Medio Oriente",
                "AS": "Asia", "OC": "Oceania"}
REGION_NAMES_EN = {"EU": "Europe", "NA": "North America", "SA": "South America", "AF": "Africa", "ME": "Middle East",
                   "AS": "Asia", "OC": "Oceania"}
_TARGET_PREFIX = {
    "EU": ("eu", "weu", "ceu", "eeu", "neu", "seu"),
    "NA": ("nam", "cam", "car", "na"),
    "SA": ("sam", "sa"),
    "AF": ("af", "naf", "waf", "eaf", "saf", "caf"),
    "ME": ("me",),
    "AS": ("as", "fe", "sea", "sas", "cas", "ne", "ea"),
    "OC": ("oc", "pac", "pa"),
}


def region_of(target):
    """Regione ('EU', 'NA', ...) del campo Target di EiBi, oppure None se non riconosciuto (compare solo con «tutte»)."""
    t = re.sub(r"[^a-z]", "", (target or "").lower())
    if not t:
        return None
    for reg, pref in _TARGET_PREFIX.items():
        if t in pref:
            return reg
    return None


MW_LO, MW_HI = 531.0, 1710.0
MW_PRESET_KHZ = 1008.0               # frequenza di partenza del tasto MW (canale a 9 kHz)
MW_FILTER_HZ = 8000.0                # filtro AM del tasto MW


def stations(db, lo_khz, hi_khz, now=None, regions=None, active_only=True):
    """Stazioni EiBi in [lo, hi] kHz, ordinate per frequenza. regions: insieme di codici (None/vuoto = tutte).
    Una voce per (frequenza, stazione); ognuna come dict: khz, station, lng, target, region, t1, t2, active, remarks."""
    if db is None or not len(db):
        return []
    now = time.time() if now is None else now
    import bisect
    i = bisect.bisect_left(db.keys, lo_khz)
    j = bisect.bisect_right(db.keys, hi_khz)
    want = set(regions or ())
    seen, out = set(), []
    for e in db.entries[i:j]:
        act = db.is_active(e, now)
        if active_only and not act:
            continue
        reg = region_of(e.target)
        if want and reg not in want:
            continue
        key = (e.khz, e.station)
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(khz=e.khz, station=e.station, lng=e.lng, target=e.target, region=reg, t1=e.t1, t2=e.t2,
                        active=act, remarks=e.remarks, itu=e.itu))
    out.sort(key=lambda d: (d["khz"], d["station"]))
    return out


def _norm(n):
    return re.sub(r"[^a-z0-9]+", "", (n or "").lower())


def _same_station(a, b):
    a, b = _norm(a), _norm(b)
    return bool(a and b and (a == b or (len(min(a, b, key=len)) >= 4 and (a in b or b in a))))


def _utc_text(e):
    iv = e.times or ((e.t1, e.t2),)
    if iv == ((0, 1440),) or all(a == 0 and b >= 1440 for a, b in iv):
        return ""
    return ", ".join(f"{a // 60:02d}{a % 60:02d}-{b // 60:02d}{b % 60:02d}" for a, b in iv)


def stations_all(eibi_db, mw_db, lo_khz, hi_khz, now=None, regions=None, active_only=True, use_eibi=True):
    """Come stations(), ma unisce l'elenco MWLIST (importato dall'utente) a EiBi. Chiave 'src': EiBi, MWLIST o EiBi+MWLIST.
    Due voci sono la stessa stazione se hanno la stessa frequenza (entro 0,5 kHz) e nomi compatibili; allora si tiene la
    voce MWLIST (localita', potenza) e si aggiungono le note di EiBi."""
    now = time.time() if now is None else now
    ei = stations(eibi_db, lo_khz, hi_khz, now, regions, active_only) if use_eibi else []
    for d in ei:
        d["src"] = "EiBi"
    if mw_db is None or not len(mw_db):
        return ei
    from . import mwlist
    want = set(regions or ())
    out, used = [], set()
    seen = set()
    for e in mw_db.in_range(lo_khz, hi_khz):
        act = mw_db.is_active(e, now)
        if active_only and not act:
            continue
        reg = mwlist.region_of(e)
        if want and reg not in want:
            continue
        key = (e.khz, e.station, e.loc)
        if key in seen:
            continue
        seen.add(key)
        d = dict(khz=e.khz, station=e.station, lng=e.lng, target=e.target, region=reg, t1=e.t1, t2=e.t2, active=act,
                 remarks=e.note, src="MWLIST", loc=e.loc, power=e.power, country=e.country, offset=e.offset,
                 utc=_utc_text(e), dist=e.dist, az=e.az)
        for i, x in enumerate(ei):
            if i not in used and abs(x["khz"] - e.khz) <= 0.5 and _same_station(x["station"], e.station):
                used.add(i)
                d["src"], d["itu"] = "EiBi+MWLIST", x.get("itu", "")
                d["remarks"] = "; ".join(t for t in (e.note, x.get("remarks", "")) if t)
                break
        out.append(d)
    out += [x for i, x in enumerate(ei) if i not in used]
    out.sort(key=lambda d: (d["khz"], d["station"]))
    return out


# ----------------------------------------------------------------------------------------------- misure
def s_units(dbm):
    """Livello in dBm -> (S, dB sopra S9): S9 = -73 dBm, 6 dB per unita' (convenzione HF)."""
    if dbm is None:
        return 0, 0
    s = (dbm + 73.0) / 6.0 + 9.0
    if s >= 9.0:
        return 9, int(round(dbm + 73.0))
    return max(0, int(round(s))), 0


def s_text(dbm):
    s, over = s_units(dbm)
    return f"S{s}+{over} dB" if over else f"S{s}"


def measure(spec_db, df, center, f_hz, bw_hz, ring=3.0):
    """Misura nel panadapter attorno a f_hz: (picco dBFS, rumore dBFS, S/N dB) oppure None.
    picco = massimo entro ±bw/2; rumore = mediana nell'anello da bw/2 a ring*bw/2 ai lati (esclusa la finestra del segnale)."""
    n = len(spec_db)
    if n < 8 or df <= 0:
        return None
    c = n // 2
    k0 = int(round((f_hz - center) / df)) + c
    h = max(1, int(round(bw_hz / 2.0 / df)))
    if k0 + h < 0 or k0 - h >= n:
        return None
    a, b = max(0, k0 - h), min(n, k0 + h + 1)
    if b - a < 1:
        return None
    pk = float(np.max(spec_db[a:b]))
    ra, rb = max(0, k0 - int(ring * h)), min(n, k0 + int(ring * h) + 1)
    side = np.concatenate([spec_db[ra:a], spec_db[b:rb]])
    if len(side) < 4:
        side = spec_db
    nz = float(np.median(side))
    return pk, nz, pk - nz


def sinpo_suggest(snr_db, dbm=None):
    """Proposta di SINPO (cinque cifre 1-5) dalle misure; si modifica a mano. S dal livello (se noto), N/I/P dal S/N."""
    def from_snr(x):
        return 1 if x < 2 else 2 if x < 7 else 3 if x < 13 else 4 if x < 20 else 5
    n = from_snr(snr_db if snr_db is not None else 0.0)
    if dbm is None:
        s = n
    else:
        su, over = s_units(dbm)
        s = 1 if su < 1 else 2 if su <= 3 else 3 if su <= 6 else 4 if su <= 8 else 5
    i = n
    p = max(1, min(5, round((s + n) / 2.0)))
    o = max(1, min(5, round((s + i + n + p) / 4.0)))
    return f"{s}{i}{n}{p}{o}"


def sinpo_valid(code):
    return bool(re.fullmatch(r"[1-5]{5}", (code or "").strip()))


# ----------------------------------------------------------------------------------------------- registrazione
class AmRecorder:
    """Registra N secondi dal flusso IQ e li demodula in AM (filtro bw_hz) come audio mono a 16 kHz.
    feed(iq, center_hz) va chiamato per ogni blocco IQ; il VFO si legge a ogni blocco (il centro puo' spostarsi)."""

    RATE = 16000

    def __init__(self, fs, vfo_hz, seconds=20.0, bw_hz=MW_FILTER_HZ):
        from scipy import signal
        self.fs, self.vfo, self.seconds, self.bw = float(fs), float(vfo_hz), float(seconds), float(bw_hz)
        self.D = max(1, int(self.fs // (self.bw * 2.0)))           # decimazione: resta >= 2*bw di banda
        self.sos = signal.butter(6, (self.bw / 2.0) / (self.fs / 2.0), output="sos")
        self.zi = np.zeros((self.sos.shape[0], 2), np.complex128)
        self.ph = 0.0
        self.n_in = 0
        self.parts = []
        self.done = False
        self.lock = threading.Lock()
        self._sig = signal

    @property
    def progress(self):
        return min(1.0, self.n_in / (self.fs * self.seconds))

    def feed(self, iq, center_hz):
        if self.done:
            return True
        need = int(self.fs * self.seconds) - self.n_in
        x = np.asarray(iq[:max(0, need)], dtype=np.complex64)
        if len(x):
            off = self.vfo - float(center_hz)
            n = np.arange(len(x))
            w = 2.0 * math.pi * off / self.fs
            lo = np.exp(-1j * (self.ph + w * n)).astype(np.complex64)
            self.ph = (self.ph + w * len(x)) % (2.0 * math.pi)
            y, self.zi = self._sig.sosfilt(self.sos, x * lo, zi=self.zi)
            y = y[::self.D]
            self.parts.append(np.abs(y).astype(np.float32))
            self.n_in += len(x)
        if self.n_in >= int(self.fs * self.seconds):
            self.done = True
        return self.done

    def audio(self):
        """(int16, 16000): inviluppo AM senza continua, normalizzato, riportato a 16 kHz."""
        if not self.parts:
            return np.zeros(0, np.int16), self.RATE
        a = np.concatenate(self.parts).astype(np.float64)
        a -= np.mean(a)
        r_in = self.fs / self.D
        from math import gcd
        up, down = int(round(self.RATE * self.D)), int(round(self.fs))
        g = gcd(up, down)
        a = self._sig.resample_poly(a, up // g, down // g)
        pk = float(np.percentile(np.abs(a), 99.5)) if len(a) else 0.0
        if pk > 1e-12:
            a = a / pk * 0.8
        return (np.clip(a, -1.0, 1.0) * 32767.0).astype(np.int16), self.RATE


def save_mp3(path, pcm, rate=16000, kbps=48):
    """Scrive l'audio mono int16 in MP3 (encoder lameenc, incluso nel programma). Solleva RuntimeError se manca."""
    try:
        import lameenc
    except Exception as e:                      # pragma: no cover
        raise RuntimeError("encoder MP3 (lameenc) non disponibile") from e
    enc = lameenc.Encoder()
    enc.set_bit_rate(kbps)
    enc.set_in_sample_rate(int(rate))
    enc.set_channels(1)
    enc.set_quality(2)
    data = enc.encode(np.asarray(pcm, dtype=np.int16).tobytes()) + enc.flush()
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


def reports_dir():
    d = os.path.join(config_dir(), "reports")
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s or "").strip("_") or "stazione"


def report_paths(station, khz, now=None):
    now = time.time() if now is None else now
    t = time.strftime("%Y%m%d_%H%M%S", time.gmtime(now))
    return os.path.join(reports_dir(), f"{safe_name(station)}_{khz:g}kHz_{t}UTC.mp3")


# ----------------------------------------------------------------------------------------------- rapporto di ascolto
def report_texts(station, khz, sinpo, my_call, my_grid, snr_db=None, dbm=None, mp3_name="", now=None, lang="it"):
    """(oggetto, testo) del rapporto di ascolto."""
    now = time.time() if now is None else now
    d = time.strftime("%Y-%m-%d", time.gmtime(now))
    t = time.strftime("%H:%M", time.gmtime(now))
    sig = ""
    if dbm is not None:
        sig = f"{s_text(dbm)}"
    if snr_db is not None:
        sig += (", " if sig else "") + f"S/N {snr_db:.0f} dB"
    if lang == "en":
        subj = f"Reception report {station} {khz:g} kHz SINPO {sinpo}"
        body = (f"Dear Sirs,\n\nI listened to {station} on {khz:g} kHz on {d} at {t} UTC.\n\nSINPO: {sinpo}\n"
                + (f"Signal: {sig}\n" if sig else "")
                + f"Receiver: SDR, AM, 8 kHz filter\nMy location: {my_grid}\n"
                + (f"\nAudio recording (20 s, MP3): {mp3_name}\n" if mp3_name else "")
                + f"\nBest regards,\n{my_call}\n")
    else:
        subj = f"Rapporto di ascolto {station} {khz:g} kHz SINPO {sinpo}"
        body = (f"Gentili Signori,\n\nho ascoltato {station} sulla frequenza di {khz:g} kHz il {d} alle {t} UTC.\n\n"
                f"SINPO: {sinpo}\n" + (f"Segnale: {sig}\n" if sig else "")
                + f"Ricevitore: SDR, AM, filtro 8 kHz\nLocalita': {my_grid}\n"
                + (f"\nRegistrazione audio (20 s, MP3): {mp3_name}\n" if mp3_name else "")
                + f"\nCordiali saluti,\n{my_call}\n")
    return subj, body


def mailto_url(to, subject, body):
    q = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(to or '')}?{q}"


# ----------------------------------------------------------------------------------------------- logo della stazione
class LogoCache:
    """Logo scaricato da Wikipedia (API pubbliche), conservato in %APPDATA%/SDRMultimodeDecoder/logos.
    get(nome) -> percorso PNG se gia' in cache, altrimenti None e parte il download in un thread (una volta per nome)."""

    API = "https://en.wikipedia.org/w/api.php"
    SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
    UA = "SDRMultimodeDecoder-logo/1.0 (radio amateur software)"
    MAX_W = 220

    def __init__(self, fetch=None, directory=None):
        self.dir = directory or os.path.join(config_dir(), "logos")
        os.makedirs(self.dir, exist_ok=True)
        self.fetch = fetch or self._http
        self.tried = set()
        self.on_ready = None
        self.lock = threading.Lock()

    @staticmethod
    def _http(url, timeout=12):
        if os.environ.get("FMD_NO_UPDATE_CHECK"):                  # prove automatiche: nessuna rete
            raise OSError("rete disattivata")
        req = urllib.request.Request(url, headers={"User-Agent": LogoCache.UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def path_for(self, name):
        h = hashlib.sha1(name.lower().encode("utf-8")).hexdigest()[:10]
        return os.path.join(self.dir, f"{safe_name(name)[:40]}_{h}.png")

    def get(self, name, background=True):
        if not name:
            return None
        p = self.path_for(name)
        if os.path.exists(p):
            return p
        if os.path.exists(p + ".none"):
            return None
        with self.lock:
            if name in self.tried:
                return None
            self.tried.add(name)
        if background:
            threading.Thread(target=self.download, args=(name,), daemon=True).start()
        else:
            self.download(name)
            return p if os.path.exists(p) else None
        return None

    def download(self, name):
        """Cerca la pagina Wikipedia della stazione e salva la miniatura come PNG. True se riuscito."""
        p = self.path_for(name)
        try:
            q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": f"{name} radio station",
                                        "srlimit": 3, "format": "json"})
            hits = json.loads(self.fetch(f"{self.API}?{q}").decode("utf-8")).get("query", {}).get("search", [])
            for h in hits:
                title = h.get("title", "")
                s = json.loads(self.fetch(self.SUMMARY + urllib.parse.quote(title.replace(" ", "_"))).decode("utf-8"))
                th = (s.get("thumbnail") or {}).get("source")
                if not th:
                    continue
                raw = self.fetch(th)
                if self._to_png(raw, p):
                    if self.on_ready:
                        self.on_ready(name, p)
                    return True
        except Exception:
            pass
        try:
            open(p + ".none", "w").close()
        except OSError:
            pass
        return False

    def _to_png(self, raw, path):
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            im.thumbnail((self.MAX_W, self.MAX_W // 2 + 40))
            im.save(path, "PNG")
            return True
        except Exception:
            if raw[:8] == b"\x89PNG\r\n\x1a\n":          # senza Pillow: solo PNG
                with open(path, "wb") as f:
                    f.write(raw)
                return True
            return False


def placeholder_colors(name):
    """Coppia di colori stabile per il segnaposto del logo (sfondo, testo)."""
    h = int(hashlib.sha1((name or "?").encode("utf-8")).hexdigest()[:6], 16)
    hue = (h % 360) / 360.0
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55, 0.55)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)), "#ffffff"


def initials(name):
    w = [x for x in re.split(r"[^A-Za-z0-9]+", name or "") if x]
    return "".join(x[0] for x in w[:3]).upper() or "?"
