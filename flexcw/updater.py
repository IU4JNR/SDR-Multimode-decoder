"""Controllo nuove release su GitHub e aggiornamento (scarica l'installer e lo avvia: l'installer disinstalla la versione precedente)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

REPO = "IU4JNR/SDR-Multimode-decoder"                  # nome come lo scrive GitHub (le maiuscole contano nel confronto dei link: bug fino alla 1.30.11)
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
ALLOWED_PREFIX = f"https://github.com/{REPO}/releases/download/"
# il repository puo' avere cambiato nome: GitHub reindirizza ma i link degli asset usano il nome attuale
ALLOWED_REPOS = ("IU4JNR/SDR-Multimode-decoder", "IU4JNR/flexradio-multimode-decoder")


def allowed_url(url):
    """True se l'indirizzo e' un asset di una release di questo progetto (https, github.com, nome del repository senza distinguere le maiuscole)."""
    u = str(url or "").lower()
    return any(u.startswith(f"https://github.com/{r.lower()}/releases/download/") for r in ALLOWED_REPOS)
UA = "SDRMultimodeDecoder-updater"


def parse_version(s):
    """'1.10 beta', 'v1.10-beta', 'SDR MM Dec v. 1.10 beta' -> (1, 10); None se non riconosciuta."""
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(s or ""))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def is_newer(remote, local):
    a, b = parse_version(remote), parse_version(local)
    return bool(a and b and a > b)


def _http_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check_latest(current, fetch=None):
    """Ritorna {'version','tag','url','page','notes'} se esiste una release piu' recente, altrimenti None.
    'url' e' l'installer .exe della release (vuoto se assente). Solleva eccezione se la rete non risponde."""
    data = (fetch or _http_json)(API_LATEST)
    tag = data.get("tag_name") or data.get("name") or ""
    if data.get("draft") or data.get("prerelease") or "beta" in tag.lower():
        return None
    if not is_newer(tag, current):
        return None
    url = ""
    for a in data.get("assets") or []:
        u = a.get("browser_download_url") or ""
        if u.lower().endswith(".exe") and allowed_url(u):
            url = u
            break
    v = parse_version(tag)
    return {"version": f"{v[0]}.{v[1]}" if v[2] == 0 else ".".join(map(str, v)), "tag": tag, "url": url,
            "page": data.get("html_url") or RELEASES_PAGE, "notes": (data.get("body") or "")[:1500]}


def download(url, progress=None, dest_dir=None):
    """Scarica l'installer in una cartella temporanea e ne ritorna il percorso."""
    if not allowed_url(url):
        raise ValueError("indirizzo di download non valido")
    d = dest_dir or tempfile.mkdtemp(prefix="fmd_update_")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(url.split("?")[0])) or "setup.exe"
    path = os.path.join(d, name)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r, open(path + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
            got += len(b)
            if progress:
                progress(got, total)
    if total and got != total:
        raise IOError("download incompleto")
    if got < 100_000 or open(path + ".part", "rb").read(2) != b"MZ":
        raise IOError("il file scaricato non e' un installer valido")
    os.replace(path + ".part", path)
    return path


def installer_args(path):
    """Comando di installazione: l'installer (Inno Setup) disinstalla da solo la versione precedente (parametro /UPDATE)
    e conserva le impostazioni dell'utente."""
    return [path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/UPDATE"]


def launch_installer(path):
    flags = 0
    if sys.platform.startswith("win"):
        flags = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(installer_args(path), creationflags=flags, close_fds=True)


def can_self_update():
    return sys.platform.startswith("win") and bool(getattr(sys, "frozen", False))
