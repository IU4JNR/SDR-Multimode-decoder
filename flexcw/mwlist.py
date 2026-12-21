"""MWLIST (mwlist.org): elenco delle stazioni in onde medie e lunghe di tutto il mondo, in aggiunta a EiBi.

Il file si ottiene dall'utente (non si puo' scaricare in automatico: fmscan.org lo da' solo agli utenti registrati, per la
posizione di chi lo scarica, e il file e' «per uso personale, non per pubblicazione»): registrazione gratuita su fmlist.org,
accesso a fmscan.org, posizione, Tools -> Userlist for Perseus/ELAD/Winradio/SDR Console -> LW/MW/SW (0-30 MHz) -> CSV ->
«DOWNLOAD userlist1.csv». Qui si importa quel file; una copia resta in %APPDATA%/SDRMultimodeDecoder/mwlist e si usa
ai riavvii. Il file non viene mai incluso nel programma ne' ridistribuito.

Colonne documentate (SDR-Radio.com): kHz / paese / lingua / programma / modulazione / localita' / latitudine / longitudine /
potenza verso il ricevitore / potenza massima ERP / direzione / distanza / azimut / dB / area di destinazione / orari /
giorni / offset in Hz / dati del radiofaro / ID. Non avendo un file reale da provare, il parser e' tollerante: tiene per
posizione le prime otto colonne e cerca orari, destinazione, giorni e offset attorno al campo degli orari (HHMM-HHMM)."""
import csv
import datetime
import io
import html
import html.parser
import http.cookiejar
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple

from .config import config_dir

Entry = namedtuple("Entry", "khz country lng station mod loc lat lon power target t1 t2 days offset id times note dist az",
                   defaults=(((0, 1440),), "", None, None))

KEEP_LO, KEEP_HI = 100.0, 1800.0            # si tengono onde lunghe e medie (il resto serve a EiBi)
MIN_ENTRIES = 20                            # un file con meno stazioni non e' un elenco MWLIST

_TIME = re.compile(r"^(\d{2})(\d{2})\s*-\s*(\d{2})(\d{2})$")
_DAYS = re.compile(r"^[1-7]{1,7}$")


def _num(s):
    try:
        return float(str(s).strip().replace(",", "."))
    except ValueError:
        return None


def _separator(lines):
    best, bn = ";", 0
    for sep in (";", "\t", ","):
        n = sum(1 for ln in lines[:200] if ln.count(sep) >= 6 and _num(ln.split(sep)[0].strip().strip('"')) is not None)
        if n > bn:
            best, bn = sep, n
    return best


# ----------------------------------------------------------------------------- formato con intestazione (esportazione MWLIST)
# Regione;kHz;Banda;Paese ITU;Programma;Orario e lingua;Sito trasmittente;kW;Note;Distanza km;Azimut
_OC = {"AUS", "NZL", "FJI", "FSM", "GUM", "KIR", "MHL", "NFK", "PLW", "PNG", "SLM", "SMO", "TON", "TUV", "VUT", "HWA"}
_SA = {"ARG", "B", "BOL", "CHL", "CLM", "COL", "CUB_", "EQA", "GUY", "PRG", "PRU", "SUR", "URG", "VEN", "FLK"}
_ME = {"ARM", "ARS", "AZE", "BHR", "IRN", "IRQ", "ISR", "JOR", "KWT", "OMA", "QAT", "UAE", "TUR", "SYR", "LBN", "YEM"}
_AF = {"AFS", "AGL", "ALG", "BEN", "BOT", "DJI", "EGY", "ERI", "ETH", "GHA", "LSO", "MAU", "MOZ", "MRC", "MWI", "NIG", "ROD",
       "SWZ", "TGO", "TUN", "CNR", "LBY", "SDN", "KEN", "TZA", "UGA", "ZMB", "CME", "COD", "SEN", "MLI", "NGR"}
_NAMED = ("regione", "khz", "banda", "paese itu", "programma", "orario e lingua", "sito trasmittente", "kw", "note",
          "distanza km", "azimut")
_INT = re.compile(r"(\d{2})(\d{2})\s*-\s*(\d{2})(\d{2})")


def region_from_itu(code, file_region=""):
    """Regione di ascolto da codice paese ITU e regione dell'esportazione (America / Asia-Pacifico / Europa-Africa-Medio Oriente)."""
    c = (code or "").strip().upper()
    fr = (file_region or "").lower()
    if c in _OC:
        return "OC"
    if c in _SA:
        return "SA"
    if c in _ME:
        return "ME"
    if c in _AF:
        return "AF"
    if fr.startswith("america"):
        return "NA"
    if fr.startswith("asia"):
        return "AS"
    if fr.startswith("europ"):
        return "EU"
    return None


def parse_times(text):
    """Orario e lingua («0600-0700, 1800-2000 zh», «24h», «????-????», «0000-») -> (intervalli in minuti, lingua)."""
    t = (text or "").strip()
    lng = ""
    m = re.search(r"(?:^|[\s\]])([a-z]{2,3})(?=$|[\s,\[])", re.sub(r"\d{4}-\d{4}|\d{2}h", " ", t))
    if m:
        lng = m.group(1)
    iv = []
    for a in _INT.finditer(t):
        x, y = int(a.group(1)) * 60 + int(a.group(2)), int(a.group(3)) * 60 + int(a.group(4))
        if 0 <= x <= 1440 and 0 <= y <= 1440 and x != y:
            iv.append((x, y))
    return (tuple(iv) if iv else ((0, 1440),)), lng


def _is_named(first_line):
    cols = [c.strip().strip("\ufeff").lower() for c in first_line.split(";")]
    return "khz" in cols and "programma" in cols


def parse_named(text):
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), delimiter=";"))
    if not rows:
        return []
    head = [c.strip().lower() for c in rows[0]]
    ix = {n: i for n in _NAMED for i, h in enumerate(head) if h == n or h.startswith(n)}
    if "khz" not in ix or "programma" not in ix:
        return []
    out = []
    for r in rows[1:]:
        g = lambda n: r[ix[n]].strip() if n in ix and ix[n] < len(r) else ""
        khz = _num(g("khz"))
        if khz is None or not (KEEP_LO <= khz <= KEEP_HI):
            continue
        times, lng = parse_times(g("orario e lingua"))
        pw = re.search(r"\d+(?:[.,]\d+)?", g("kw"))
        out.append(Entry(khz=khz, country=g("paese itu"), lng=lng, station=html.unescape(g("programma")) or html.unescape(g("sito trasmittente")) or "(senza nome)", mod="AM",
                         loc=html.unescape(g("sito trasmittente")), lat=None, lon=None,
                         power=float(pw.group(0).replace(",", ".")) if pw else None, target=g("regione"),
                         t1=times[0][0], t2=times[0][1], days=g("orario e lingua"), offset=None, id="", times=times,
                         note=html.unescape(g("note")), dist=_num(g("distanza km")), az=_num(g("azimut"))))
    return out


def parse(text, sep=None):
    """[Entry]: formato con intestazione (esportazione MWLIST) oppure userlist di fmscan.org per posizione."""
    first = text.lstrip("\ufeff").split("\n", 1)[0]
    if _is_named(first):
        return parse_named(text)
    return parse_positional(text, sep)


def parse_positional(text, sep=None):
    lines = [ln.rstrip("\r\n") for ln in text.splitlines()]
    sep = sep or _separator(lines)
    out = []
    for ln in lines:
        f = [x.strip().strip('"').strip() for x in ln.split(sep)]
        if len(f) < 6:
            continue
        khz = _num(f[0])
        if khz is None or not (KEEP_LO <= khz <= KEEP_HI):
            continue
        g = lambda i: f[i] if i < len(f) else ""
        t1, t2, ti = 0, 1440, None
        for i in range(8, len(f)):
            m = _TIME.match(f[i])
            if m:
                a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
                if 0 <= a <= 1440 and 0 <= b <= 1440:
                    t1, t2, ti = a, b, i
                    break
        target = days = ""
        offset = None
        if ti is not None:
            target = g(ti - 1) if ti - 1 >= 8 else ""
            d = g(ti + 1)
            days = d if _DAYS.match(d) else ""
            o = _num(g(ti + 2)) if days else None
            offset = o if o is not None and abs(o) < 100000 else None
        power = _num(g(9))
        if power is None:
            power = _num(g(8))
        out.append(Entry(khz=khz, country=g(1), lng=g(2), station=g(3), mod=g(4), loc=g(5), lat=_num(g(6)), lon=_num(g(7)),
                         power=power, target=target, t1=t1, t2=t2, days=days, offset=offset, id=f[-1] if len(f) > 18 else "",
                         times=((t1, t2),)))
    return out


# regione di ascolto dal punto di trasmissione, se la destinazione manca o non e' riconosciuta (approssimata)
def region_from_latlon(lat, lon):
    if lat is None or lon is None:
        return None
    if 12 <= lat <= 42 and 34 <= lon <= 63:
        return "ME"
    if -170 <= lon <= -50 and lat >= 7:
        return "NA"
    if -92 <= lon <= -30 and lat < 13:
        return "SA"
    if -26 <= lon <= 45 and lat >= 35:
        return "EU"
    if -20 <= lon <= 52 and -36 <= lat < 35:
        return "AF"
    if lat < 0 and lon >= 110:
        return "OC"
    if lon >= 45 and lat > -12:
        return "AS"
    if lon >= 150 and lat < 0:
        return "OC"
    return None


def region_of(e):
    if e.target.lower().startswith(("america", "asia", "europ")):                # esportazione con intestazione
        return region_from_itu(e.country, e.target)
    from .bcview import region_of as by_target
    return by_target(e.target) or region_from_latlon(e.lat, e.lon)


class MwDB:
    def __init__(self):
        self.entries, self.keys, self.source = [], [], ""

    def __len__(self):
        return len(self.entries)

    def load_text(self, text, source="", min_entries=MIN_ENTRIES):
        ents = parse(text)
        if len(ents) < min_entries:
            raise ValueError(f"file MWLIST non valido: {len(ents)} stazioni riconosciute (servono almeno {min_entries})")
        ents.sort(key=lambda e: (e.khz, e.station))
        self.entries, self.keys, self.source = ents, [e.khz for e in ents], source
        return len(ents)

    def clear(self):
        self.entries, self.keys, self.source = [], [], ""

    @staticmethod
    def is_active(e, now):
        """In onda secondo l'orario UTC (i giorni non si usano: il significato delle cifre non e' stato verificato)."""
        d = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
        m = d.hour * 60 + d.minute
        for t1, t2 in (e.times or ((e.t1, e.t2),)):
            if t1 == 0 and t2 >= 1440:
                return True
            if (t1 <= m < t2) if t1 <= t2 else (m >= t1 or m < t2):
                return True
        return False

    def in_range(self, lo, hi):
        import bisect
        return self.entries[bisect.bisect_left(self.keys, lo):bisect.bisect_right(self.keys, hi)]

    def near(self, khz, tol=1.0):
        return self.in_range(khz - tol, khz + tol)


DB = MwDB()


# ----------------------------------------------------------------------------------------------- file conservato
def cache_dir():
    d = os.path.join(config_dir(), "mwlist")
    os.makedirs(d, exist_ok=True)
    return d


def saved_path():
    return os.path.join(cache_dir(), "userlist.csv")


def _read(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def import_file(path, db=None, min_entries=MIN_ENTRIES):
    """Importa il file scaricato da fmscan.org: lo controlla, ne conserva una copia e lo carica. Ritorna il numero di stazioni."""
    db = DB if db is None else db
    text = _read(path)
    n = db.load_text(text, "userlist1.csv" if path.endswith("download.tmp") else os.path.basename(path), min_entries)
    tmp = saved_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, saved_path())
    with open(os.path.join(cache_dir(), "meta.txt"), "w", encoding="utf-8") as f:
        f.write(f"{db.source}\n{time.strftime('%Y-%m-%d %H:%M', time.gmtime())} UTC\n{n}\n")
    return n


def load_saved(db=None):
    """Carica la copia conservata, se c'e'. Ritorna il numero di stazioni o 0."""
    db = DB if db is None else db
    p = saved_path()
    if not os.path.exists(p):
        return 0
    try:
        return db.load_text(_read(p), "userlist.csv", 1)
    except Exception:
        return 0


def remove_saved(db=None):
    db = DB if db is None else db
    for n in ("userlist.csv", "meta.txt"):
        try:
            os.remove(os.path.join(cache_dir(), n))
        except OSError:
            pass
    db.clear()


def saved_info():
    """Testo breve sull'elenco conservato (nome file, data, numero di stazioni) o ''."""
    try:
        a = open(os.path.join(cache_dir(), "meta.txt"), encoding="utf-8").read().split("\n")
        return f"{a[0]}  ·  {a[1]}  ·  {a[2]} stazioni"
    except OSError:
        return ""


# ------------------------------------------------------------------------------- download con le credenziali dell'utente
# Il modulo di accesso e' stato verificato sul sito reale; la pagina di download (dopo l'accesso) NO, perche' l'account
# dell'autore era ancora in verifica: si cerca nella pagina perseus.php il collegamento o il pulsante di download. Se qualcosa non torna si
# salva la pagina (senza la password) in mwlist/debug.html per poter adattare il codice.
FMSCAN_LOGIN = "https://www.fmscan.org/fmscan_login.php"
ACCOUNTS = ("MWLIST", "FMLIST")                # il modulo ha due account: si prova prima quello MWLIST
LIST_URL = "https://www.fmscan.org/perseus.php"
REFRESH_S = 30 * 86400                      # il file si rinnova al piu' ogni 30 giorni


class _Forms(html.parser.HTMLParser):
    """Raccoglie moduli (azione, metodo, campi) e collegamenti di una pagina."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.links, self._f, self._sel = [], [], None, None

    def handle_starttag(self, tag, a):
        a = {k: (v or "") for k, v in a}
        if tag == "form":
            self._f = dict(action=a.get("action", ""), method=a.get("method", "get").lower(), fields=[])
            self.forms.append(self._f)
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif self._f is not None and tag == "input":
            self._f["fields"].append(dict(name=a.get("name", ""), type=a.get("type", "text").lower(), value=a.get("value", ""),
                                          checked="checked" in a))
        elif self._f is not None and tag == "select":
            self._sel = dict(name=a.get("name", ""), type="select", value="", checked=True)
            self._f["fields"].append(self._sel)
        elif self._sel is not None and tag == "option" and ("selected" in a or not self._sel["value"]):
            self._sel["value"] = a.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self._f = None
        elif tag == "select":
            self._sel = None


def _parse_html(text):
    p = _Forms()
    try:
        p.feed(text)
    except Exception:
        pass
    return p


def _login_form(page):
    for f in page.forms:
        if any(x["type"] == "password" for x in f["fields"]):
            return f
    return None


def _form_data(f, user, pw):
    data, done_user = {}, False
    for x in f["fields"]:
        if not x["name"] or x["type"] in ("submit", "button", "image", "reset", "file"):
            continue
        if x["type"] == "password":
            data[x["name"]] = pw
        elif x["type"] in ("text", "email") and not done_user:
            data[x["name"]], done_user = user, True
        elif x["type"] in ("checkbox", "radio"):
            if x["checked"] or x["name"].lower() in ("remember", "rememberme", "stay"):
                data[x["name"]] = x["value"] or "1"
        else:
            data[x["name"]] = x["value"]
    return data


def filter_regions(text, regions):
    """Tiene del file solo le righe delle regioni scelte (insieme di codici EU, NA, ...; vuoto = tutto). Le righe che non
    sono dati (banner, intestazione) si scartano: il file risultante e' un elenco di sole stazioni."""
    want = {r for r in (regions or ()) if r}
    if not want:
        return text
    lines = [ln.rstrip("\r\n") for ln in text.lstrip("\ufeff").splitlines()]
    if lines and _is_named(lines[0]):                                 # esportazione con intestazione: si tiene l'intestazione
        out = [lines[0]]
        for ln in lines[1:]:
            ents = parse_named(lines[0] + "\n" + ln)
            if ents and region_of(ents[0]) in want:
                out.append(ln)
        return "\n".join(out) + "\n"
    sep = _separator(lines)
    out = []
    for ln in lines:
        ents = parse(ln, sep)
        if ents and region_of(ents[0]) in want:
            out.append(ln)
    return "\n".join(out) + "\n"


def parse_regions(s):
    """«EU,NA» -> {'EU','NA'}; vuoto o «Tutte» -> insieme vuoto (tutte le regioni)."""
    return {x.strip().upper() for x in str(s or "").split(",") if x.strip().upper() in ("EU", "NA", "SA", "AF", "ME", "AS", "OC")}


def fetch_with_login(user, pw, opener=None, timeout=30, debug_dir=None, progress=None):
    """Accede con nome utente e password, scarica l'elenco LW/MW/SW e lo ritorna come testo. Solleva RuntimeError con la
    causa (accesso non riuscito, pagina di download non riconosciuta)."""
    if not user or not pw:
        raise RuntimeError("nome utente o password mancanti")
    if opener is None:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.addheaders = [("User-Agent", "Mozilla/5.0 SDRMultimodeDecoder")]
    last = {"html": ""}
    prog = progress or (lambda f, t: None)
    prog(0.05, "Accesso al sito…")

    def get(url, data=None):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data is not None else None)
        with opener.open(req, timeout=timeout) as r:
            raw = r.read()
            last["url"] = r.geturl()
        txt = raw.decode("utf-8", "replace")
        last["html"] = txt
        return txt

    def dump():
        if debug_dir:
            try:
                with open(os.path.join(debug_dir, "debug.html"), "w", encoding="utf-8") as f:
                    clean = lambda t: t.replace(pw, "***").replace(urllib.parse.quote(pw, safe=""), "***").replace(urllib.parse.quote_plus(pw), "***")
                    f.write(f"<!-- {clean(re.sub(r'(pwd|lgn)=[^&]*', r'\\1=***', last.get('url', '')))} -->\n" + clean(last["html"]))
            except OSError:
                pass

    # Accesso verificato sul sito reale (dicembre 2026): fmscan_login.php, metodo GET, campi accountwhere (MWLIST o FMLIST),
    # lgn (EMAIL dell'account) e pwd. Un account appena creato risponde «being verified» finche' non e' confermato.
    logged = False
    for acct in ACCOUNTS:
        try:
            resp = get(FMSCAN_LOGIN + "?" + urllib.parse.urlencode({"accountwhere": acct, "lgn": user, "pwd": pw}))
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"accesso: {e}")
        if "being verified" in resp.lower():
            raise RuntimeError("l'account e' ancora in verifica da parte di FMLIST/MWLIST (24-48 ore): attendi la conferma "
                               "via email, poi riprova")
        if _login_form(_parse_html(resp)) is None:
            logged = True
            break
    if not logged:
        dump()
        raise RuntimeError("accesso rifiutato: l'utente e' l'EMAIL dell'account MWLIST (o FMLIST) e la password quella dell'account")
    prog(0.25, "Cerco la pagina dell'elenco…")
    # pagina dell'elenco: potrebbe richiedere l'accesso anche li'
    try:
        page_html = get(LIST_URL)
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"pagina dell'elenco non raggiungibile: {e}")
    page = _parse_html(page_html)
    if _login_form(page) is not None and not logged:
        f = _login_form(page)
        act = urllib.parse.urljoin(last.get("url", LIST_URL), f["action"] or "")
        page_html = get(act, _form_data(f, user, pw))
        page = _parse_html(page_html)
        if _login_form(page) is not None:
            dump()
            raise RuntimeError("accesso rifiutato: controlla nome utente e password")
    candidates = []
    for h in page.links:
        if re.search(r"userlist|\.csv|download", h, re.I):
            candidates.append(("get", urllib.parse.urljoin(last.get("url", LIST_URL), h), None))
    for f in page.forms:
        names = " ".join(f"{x['name']} {x['value']}" for x in f["fields"]).lower()
        if "download" in names or "userlist" in names or "csv" in names:
            data = {x["name"]: x["value"] for x in f["fields"] if x["name"] and x["type"] not in ("button", "image", "reset")
                    and (x["type"] not in ("checkbox", "radio") or x["checked"])
                    and (x["type"] != "submit" or re.search(r"download|userlist|csv", x["value"], re.I))}
            candidates.append((f["method"], urllib.parse.urljoin(last.get("url", LIST_URL), f["action"] or ""), data))
    prog(0.4, "Scarico l'elenco LW/MW…")
    for how, url, data in candidates:
        try:
            if how == "post":
                txt = get(url, data)
            else:
                txt = get(url + (("&" if "?" in url else "?") + urllib.parse.urlencode(data)) if data else url)
        except (urllib.error.URLError, OSError):
            continue
        if len(parse(txt)) >= MIN_ENTRIES:
            return txt
    dump()
    raise RuntimeError("elenco LW/MW non trovato nella pagina di download (il sito potrebbe essere cambiato: "
                       "vedi mwlist/debug.html)")


def needs_refresh(now=None):
    now = time.time() if now is None else now
    try:
        return now - os.path.getmtime(saved_path()) > REFRESH_S
    except OSError:
        return True


def download(user, pw, db=None, fetch=None, regions=None, progress=None):
    """Scarica con le credenziali, tiene le regioni scelte e lo conserva come se fosse stato importato. Ritorna il numero
    di stazioni. progress(frazione 0-1, testo) e' chiamata a ogni passo."""
    db = DB if db is None else db
    prog = progress or (lambda f, t: None)
    text = (fetch or (lambda u, p: fetch_with_login(u, p, debug_dir=cache_dir(), progress=prog)))(user, pw)
    prog(0.7, "Seleziono le regioni…")
    text = filter_regions(text, regions)
    prog(0.85, "Salvo il file…")
    tmp = os.path.join(cache_dir(), "download.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        n = import_file(tmp, db, min_entries=1)
        prog(1.0, f"Fatto: {n} stazioni in {saved_path()}")
        return n
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
