"""EiBi: orari delle trasmissioni broadcast in onde corte (Eike Bierwirth, eibispace.de).

Il file CSV (campi separati da ';': kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop) viene scaricato
da solo, conservato in %APPDATA%/SDRMultimodeDecoder/eibi e riusato offline. Uso: nome della stazione sotto il VFO,
sul cursore e sul panadapter, colonna nei canali attivi e scarto delle portanti fantasma sulle emittenti broadcast."""
import bisect
import datetime
import json
import os
import re
import time
import urllib.request
from collections import namedtuple

from .config import config_dir

Entry = namedtuple("Entry", "khz t1 t2 days itu station lng target remarks start stop")

URLS = ("http://www.eibispace.de/dx/{name}", "https://www.eibispace.de/dx/{name}")
MIN_ENTRIES = 1000                 # un file con meno righe non e' un calendario EiBi
REFRESH_S = 14 * 86400.0           # file della stagione corrente: aggiornato ogni 2 settimane
RETRY_S = 6 * 3600.0               # tra due tentativi falliti (il file della nuova stagione a volte esce in ritardo)
KEEP_FILES = 2

_DAYS = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6}


# ----------------------------------------------------------------------------------------------- stagioni
def _last_sunday(year, month):
    d = datetime.date(year, month, 31)
    return d - datetime.timedelta(days=(d.weekday() + 1) % 7)


def season_tag(d=None):
    """Stagione broadcast: 'a26' (estate, da ultima domenica di marzo) o 'b26' (inverno, da ultima domenica di ottobre)."""
    d = d or datetime.datetime.now(datetime.timezone.utc).date()
    if d >= _last_sunday(d.year, 10):
        return f"b{d.year % 100:02d}"
    if d >= _last_sunday(d.year, 3):
        return f"a{d.year % 100:02d}"
    return f"b{(d.year - 1) % 100:02d}"


def prev_season_tag(tag):
    s, y = tag[0], int(tag[1:])
    return f"b{(y - 1) % 100:02d}" if s == "a" else f"a{y:02d}"


def tag_order(tag):
    """Ordine cronologico delle stagioni: a26 < b26 < a27."""
    return int(tag[1:]) * 2 + (1 if tag[0] == "b" else 0)


def file_name(tag):
    return f"sked-{tag}.csv"


# ----------------------------------------------------------------------------------------------- parser
def _days(s):
    """Campo 'Days' -> insieme di giorni (0 = lunedi') oppure None = tutti i giorni / irregolare."""
    s = (s or "").strip().lower()
    if not s or s in ("irr", "daily"):
        return None
    out = set()
    if re.fullmatch(r"[1-7]+", s):                              # '1245' = lun, mar, gio, ven
        return {int(c) - 1 for c in s}
    for part in re.split(r"[,;/ ]+", s):
        m = re.fullmatch(r"([a-z]{2})-([a-z]{2})", part)
        if m and m.group(1) in _DAYS and m.group(2) in _DAYS:
            a, b = _DAYS[m.group(1)], _DAYS[m.group(2)]
            out.update(range(a, b + 1) if a <= b else list(range(a, 7)) + list(range(0, b + 1)))
        elif part[:2] in _DAYS:
            out.add(_DAYS[part[:2]])
    return out or None


def _date(s):
    """'MMDD' o 'DDMM': usato solo se una sola delle due letture e' una data valida (altrimenti ignorato)."""
    s = (s or "").strip()
    if not re.fullmatch(r"\d{4}", s):
        return None
    a, b = int(s[:2]), int(s[2:])
    md = 1 <= a <= 12 and 1 <= b <= 31
    dm = 1 <= b <= 12 and 1 <= a <= 31
    if md and not dm:
        return (a, b)
    if dm and not md:
        return (b, a)
    return None


def _time(s):
    m = re.fullmatch(r"\s*(\d{2})(\d{2})\s*-\s*(\d{2})(\d{2})\s*", s or "")
    if not m:
        return None
    t1, t2 = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    return (t1, t2) if t1 <= 1440 and t2 <= 1440 else None


def parse(text):
    out = []
    for line in text.splitlines():
        f = line.rstrip("\r\n").split(";")
        if len(f) < 5:
            continue
        try:
            khz = float(f[0].strip().replace(",", "."))
        except ValueError:
            continue                                            # intestazione o riga di commento
        tm = _time(f[1])
        if tm is None or khz <= 0:
            continue
        g = lambda i: f[i].strip() if len(f) > i else ""
        out.append(Entry(khz, tm[0], tm[1], _days(g(2)), g(3), g(4), g(5), g(6), g(7), _date(g(9)), _date(g(10))))
    return out


# ----------------------------------------------------------------------------------------------- database
class EibiDB:
    def __init__(self):
        self.entries = []
        self.keys = []             # frequenze ordinate (per la ricerca)
        self.source = ""

    def __len__(self):
        return len(self.entries)

    def load_text(self, text, source=""):
        ents = parse(text)
        if len(ents) < MIN_ENTRIES:
            raise ValueError(f"{len(ents)} righe riconosciute: non sembra un calendario EiBi")
        ents.sort(key=lambda e: e.khz)
        self.entries, self.keys, self.source = ents, [e.khz for e in ents], source
        return len(ents)

    def load_file(self, path):
        with open(path, "rb") as f:
            raw = f.read()
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw.decode("latin-1")
        return self.load_text(txt, os.path.basename(path))

    @staticmethod
    def is_active(e, now):
        """Emissione in onda all'istante now (epoca, UTC)?  Giorni, orario e (se non ambigue) date di inizio e fine."""
        t = time.gmtime(now)
        m = t.tm_hour * 60 + t.tm_min
        wd = t.tm_wday
        if e.t1 <= e.t2:
            inside = e.t1 <= m < e.t2
        else:                                                   # a cavallo della mezzanotte
            inside = m >= e.t1 or m < e.t2
            if inside and m < e.t2:
                wd = (wd - 1) % 7                               # dopo mezzanotte vale il giorno di inizio
        if not inside:
            return False
        if e.days is not None and wd not in e.days:
            return False
        md = (t.tm_mon, t.tm_mday)
        if e.start and e.stop:
            a, b = e.start, e.stop
            if a <= b:
                if not (a <= md <= b):
                    return False
            elif not (md >= a or md <= b):
                return False
        return True

    def _near(self, khz, tol):
        i = bisect.bisect_left(self.keys, khz - tol)
        j = bisect.bisect_right(self.keys, khz + tol)
        return self.entries[i:j]

    def lookup(self, khz, now=None, tol=1.0, active_only=True):
        """Emissioni entro tol kHz da khz: prima quelle in onda (piu' vicine prima). Con active_only=False anche le altre."""
        now = time.time() if now is None else now
        res = []
        for e in self._near(khz, tol):
            act = self.is_active(e, now)
            if act or not active_only:
                res.append((not act, abs(e.khz - khz), e))
        res.sort(key=lambda r: (r[0], r[1]))
        return [(e, not inact) for inact, d, e in res]

    def active_near(self, khz, tol, now=None):
        now = time.time() if now is None else now
        return any(self.is_active(e, now) for e in self._near(khz, tol))

    def in_range(self, lo_khz, hi_khz, now=None, active_only=True):
        """[(kHz, Entry, attiva)] nell'intervallo, una sola emissione per frequenza (preferita quella in onda)."""
        now = time.time() if now is None else now
        i = bisect.bisect_left(self.keys, lo_khz)
        j = bisect.bisect_right(self.keys, hi_khz)
        best = {}
        for e in self.entries[i:j]:
            act = self.is_active(e, now)
            if not act and active_only:
                continue
            cur = best.get(e.khz)
            if cur is None or (act and not cur[1]):
                best[e.khz] = (e, act)
        return [(k, v[0], v[1]) for k, v in sorted(best.items())]

    @staticmethod
    def describe(e, active=True):
        """Testo breve: 'BBC World Service  eng > Afr' (+ orario se l'emissione non e' in onda)."""
        txt = e.station
        if e.lng:
            txt += f" {e.lng}"
        if e.target:
            txt += f" > {e.target}"
        if not active:
            txt += f" ({e.t1 // 60:02d}{e.t1 % 60:02d}-{e.t2 // 60:02d}{e.t2 % 60:02d})"
        return txt


def describe_hits(hits, limit=2):
    """Testo per l'interfaccia dai risultati di lookup()."""
    return " | ".join(EibiDB.describe(e, act) for e, act in hits[:limit])


# ----------------------------------------------------------------------------------------------- file locale e download
def cache_dir():
    d = os.path.join(config_dir(), "eibi")
    os.makedirs(d, exist_ok=True)
    return d


def _meta_path():
    return os.path.join(cache_dir(), "meta.json")


def _meta():
    try:
        with open(_meta_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_meta(m):
    try:
        with open(_meta_path(), "w", encoding="utf-8") as f:
            json.dump(m, f)
    except OSError:
        pass


def local_files():
    """[(tag, percorso)] dei file conservati, dal piu' recente."""
    out = []
    try:
        for n in os.listdir(cache_dir()):
            m = re.fullmatch(r"sked-([ab]\d{2})\.csv", n)
            if m:
                out.append((m.group(1), os.path.join(cache_dir(), n)))
    except OSError:
        pass
    return sorted(out, key=lambda x: -tag_order(x[0]))


def load_best(db, today=None):
    """Carica il file conservato piu' adatto (stagione corrente, altrimenti la piu' recente disponibile)."""
    cur = season_tag(today)
    for tag, path in local_files():
        if tag_order(tag) > tag_order(cur):
            continue                                            # stagione futura (orologio sbagliato): ignorata
        try:
            db.load_file(path)
            return tag, path
        except Exception:
            continue
    return None


def needs_download(today=None, now=None):
    """Serve un nuovo scaricamento? Si' se manca il file della stagione corrente o e' vecchio di 2 settimane; mai
    prima di 6 ore dall'ultimo tentativo."""
    now = time.time() if now is None else now
    meta = _meta()
    if now - float(meta.get("last_try", 0.0)) < RETRY_S:
        return False
    cur = season_tag(today)
    for tag, path in local_files():
        if tag == cur:
            try:
                t_ok = float(meta["last_ok"]) if meta.get("last_tag") == cur and "last_ok" in meta else os.path.getmtime(path)
                return now - t_ok > REFRESH_S
            except OSError:
                return True
    return True


def _fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "SDRMultimodeDecoder"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download(today=None, now=None, fetch=_fetch):
    """Scarica il file della stagione corrente (altrimenti quello della precedente se la nuova non e' ancora uscita),
    lo verifica e lo conserva. Ritorna (tag, percorso) oppure None. I file piu' vecchi dei 2 piu' recenti vengono tolti."""
    now = time.time() if now is None else now
    meta = _meta()
    meta["last_try"] = now
    _save_meta(meta)
    cur = season_tag(today)
    for tag in (cur, prev_season_tag(cur)):
        name = file_name(tag)
        for pat in URLS:
            try:
                raw = fetch(pat.format(name=name))
                try:
                    txt = raw.decode("utf-8")
                except UnicodeDecodeError:
                    txt = raw.decode("latin-1")
                if len(parse(txt)) < MIN_ENTRIES:
                    continue
                path = os.path.join(cache_dir(), name)
                with open(path + ".part", "wb") as f:
                    f.write(raw)
                os.replace(path + ".part", path)
                meta["last_ok"], meta["last_tag"] = now, tag
                _save_meta(meta)
                old = [x for x in local_files() if tag_order(x[0]) <= tag_order(tag)]       # i file piu' recenti restano
                for t, p in old[KEEP_FILES:]:
                    try:
                        os.remove(p)
                    except OSError:
                        pass
                return tag, path
            except Exception:
                continue
    return None


DB = EibiDB()                      # calendario condiviso (interfaccia e motore di decodifica)
