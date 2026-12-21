"""MWLIST: parse del CSV userlist (file sintetico nel formato documentato), unione con EiBi, copia conservata."""
import os, sys, tempfile, calendar, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["APPDATA"] = tempfile.mkdtemp()
from flexcw import mwlist, bcview as bc
from flexcw.eibi import EibiDB

BANNER = ["FMSCAN userlist available at http://fmscan.org/perseus.php;;;;;;;;;;;;;;;;;;;",
          "(c) www.mwlist.org;;;;;;;;;;;;;;;;;;;", "*** THIS FILE IS FOR PERSONAL USE ONLY ***;;;;;;;;;;;;;;;;;;;"]


def row(khz, ctry, lng, prog, loc, lat, lon, kw, tgt, tm, days="1234567", off="0", mod="AM"):
    return ";".join(str(x) for x in (khz, ctry, lng, prog, mod, loc, lat, lon, kw, kw, 0, 500, 90, -20, tgt, tm, days, off, "", 1234))


def make(sep=";"):
    rows = [row(1008, "Italy", "Italian", "Radio Uno Italia", "Napoli", 40.8, 14.2, 10, "Eu", "0000-2400"),
            row(1008, "China", "Chinese", "Radio Cina", "Beijing", 39.9, 116.4, 100, "As", "0000-2400"),
            row(810, "USA", "English", "WGY Albany", "Schenectady", 42.8, -73.9, 50, "NAm", "0000-2400"),
            row(1440, "Argentina", "Spanish", "Radio Nacional", "Buenos Aires", -34.6, -58.4, 25, "SAm", "0600-0700"),
            row(549, "Germany", "German", "DLF Kultur", "Berlin", 52.5, 13.4, 5, "", "0000-2400"),      # destinazione assente: dalla posizione
            row(5000, "Italy", "", "Fuori gamma", "X", 0, 0, 1, "Eu", "0000-2400")]
    rows += [row(600 + i, "Spain", "Spanish", f"Riempimento {i}", "Madrid", 40.4, -3.7, 1, "Eu", "0000-2400") for i in range(60)]
    return "\n".join(BANNER + ["khz;country;..."] + rows).replace(";", sep) + "\n"


def main():
    for sep in (";", "\t", ","):
        ents = mwlist.parse(make(sep))
        k = {(e.khz, e.station) for e in ents}
        assert (1008.0, "Radio Uno Italia") in k and (5000.0, "Fuori gamma") not in k and len(ents) == 65, (sep, len(ents))
    e = {x.station: x for x in mwlist.parse(make())}
    u = e["Radio Uno Italia"]
    assert u.loc == "Napoli" and u.country == "Italy" and u.power == 10 and u.target == "Eu" and u.lat == 40.8
    assert e["Radio Nacional"].t1 == 360 and e["Radio Nacional"].t2 == 420 and e["Radio Nacional"].days == "1234567"
    assert mwlist.region_of(u) == "EU" and mwlist.region_of(e["Radio Cina"]) == "AS" and mwlist.region_of(e["WGY Albany"]) == "NA"
    assert mwlist.region_of(e["Radio Nacional"]) == "SA" and mwlist.region_of(e["DLF Kultur"]) == "EU"      # senza destinazione: da lat/lon
    # esportazione MWLIST con intestazione (campione sintetico nello stesso formato): Regione;kHz;Banda;Paese ITU;Programma;Orario e lingua;...
    sample = mwlist._read(os.path.join(os.path.dirname(__file__), "data_mwlist_sample.csv"))
    ents = mwlist.parse(sample)
    assert len(ents) >= 100 and all(100 <= e.khz <= 1800 for e in ents), len(ents)
    by = {(e.khz, e.station): e for e in ents}
    e = by[(153.0, "Radio Esempio Uno")]
    assert (e.country, e.loc, e.power, e.dist, e.az, e.lng) == ("ROU", "Localita Uno / Sito A", 200.0, 1067.0, 76.0, "ro") and e.times == ((235, 1200),)
    assert mwlist.region_of(e) == "EU" and mwlist.region_of(by[(164.0, "Radio Esempio Due")]) == "AS"
    assert any(x.country == "AUS" and mwlist.region_of(x) == "OC" for x in ents) and any(mwlist.region_of(x) == "NA" for x in ents)
    assert any(x.loc.startswith("Dà Nang / H") and "&#" not in x.loc for x in ents), [x.loc for x in ents if "Nang" in x.loc]         # entita' HTML e virgolette
    assert mwlist.parse_times("0600-0700, 1800-2000 zh") == (((360, 420), (1080, 1200)), "zh") and mwlist.parse_times("24h fa") == (((0, 1440),), "fa")
    assert mwlist.parse_times("????-????")[0] == ((0, 1440),) and mwlist.parse_times("")[0] == ((0, 1440),)
    nowt = calendar.timegm((2026, 12, 21, 12, 0, 0))
    ak = mwlist.Entry(khz=1.0, country="IND", lng="", station="x", mod="AM", loc="", lat=None, lon=None, power=1, target="Asia-Pacifico",
                      t1=25, t2=315, days="", offset=None, id="", times=((25, 315), (690, 780)))
    assert mwlist.MwDB.is_active(ak, nowt) and not mwlist.MwDB.is_active(ak, nowt + 3 * 3600)                              # 12:00 si', 15:00 no
    dbn = mwlist.MwDB(); dbn.load_text(sample, "s")
    assert any(s["src"] == "MWLIST" and s["dist"] is not None for s in bc.stations_all(None, dbn, 531, 1710, nowt, active_only=False, use_eibi=False))
    try:
        mwlist.MwDB().load_text("Regione;kHz;Programma\n"); raise SystemExit("atteso errore")
    except ValueError:
        pass
    ft = mwlist.filter_regions(sample, {"EU"})
    fe = mwlist.parse(ft)
    assert fe and all(mwlist.region_of(x) == "EU" for x in fe) and len(fe) < len(ents) and ft.startswith("Regione;kHz")
    # file non valido
    db = mwlist.MwDB()
    try:
        db.load_text("niente;di;utile\n"); raise SystemExit("atteso errore")
    except ValueError:
        pass
    # importazione, copia conservata, ricarica, rimozione
    d = tempfile.mkdtemp(); p = os.path.join(d, "userlist1.csv")
    open(p, "w", encoding="cp1252").write(make().replace("Napoli", "Nàpoli"))
    n = mwlist.import_file(p)
    assert n == 65 and len(mwlist.DB) == 65 and os.path.exists(mwlist.saved_path()) and "65 stazioni" in mwlist.saved_info()
    mwlist.DB.clear(); assert len(mwlist.DB) == 0
    assert mwlist.load_saved() == 65 and any(x.loc == "Nàpoli" for x in mwlist.DB.near(1008.0))
    # unione con EiBi
    now = calendar.timegm((2026, 12, 21, 12, 0, 0))
    hdr = "kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop\n"
    eb = EibiDB(); eb.load_text(hdr + "1008;0000-2400;;I;Radio Uno;I;Eu;nota EiBi;1;;\n1008;0000-2400;;J;Altra Emittente;J;Eu;;1;;\n"
                                "1215;0000-2400;;OZ;Radio Oz;E;Oc;;1;;\n"
                                + "".join(f"{20000 + i};0000-2400;;X;Riempimento {i};E;Eu;;1;;\n" for i in range(1200)), "s.csv")
    st = bc.stations_all(eb, mwlist.DB, 531, 1710, now)
    by = {(s["khz"], s["station"]): s for s in st}
    assert by[(1008.0, "Radio Uno Italia")]["src"] == "EiBi+MWLIST" and by[(1008.0, "Radio Uno Italia")]["remarks"] == "nota EiBi"
    assert (1008.0, "Radio Uno") not in by                                                   # duplicato assorbito
    assert by[(1008.0, "Altra Emittente")]["src"] == "EiBi" and by[(1215.0, "Radio Oz")]["src"] == "EiBi"
    assert by[(1008.0, "Radio Cina")]["src"] == "MWLIST" and (1440.0, "Radio Nacional") not in by           # 0600-0700: non in onda
    assert (1440.0, "Radio Nacional") in {(s["khz"], s["station"]) for s in bc.stations_all(eb, mwlist.DB, 531, 1710, now, active_only=False)}
    assert {s["station"] for s in bc.stations_all(eb, mwlist.DB, 531, 1710, now, {"AS"})} == {"Radio Cina"}
    assert [s["src"] for s in bc.stations_all(None, mwlist.DB, 1000, 1010, now, use_eibi=False)] == ["MWLIST", "MWLIST"]
    assert len(bc.stations_all(eb, None, 531, 1710, now)) == 3                                # senza MWLIST: solo EiBi
    mwlist.remove_saved(); assert not os.path.exists(mwlist.saved_path()) and len(mwlist.DB) == 0 and mwlist.load_saved() == 0
    print("OK")


def server_test():
    """Sito simulato: modulo di accesso con campo nascosto, cookie di sessione, pagina con il pulsante di download."""
    import threading, http.server, urllib.parse
    csv = make().encode()
    LOGIN = b'<form action="/fmscan_login.php" method="get"><input type="hidden" name="accountwhere" value="FMLIST"><input type="email" name="lgn"><input type="password" name="pwd"><input type="submit"></form>'
    state = {"verified": True}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, body, ctype="text/html", cookie=None):
            self.send_response(200); self.send_header("Content-Type", ctype)
            if cookie: self.send_header("Set-Cookie", cookie)
            self.end_headers(); self.wfile.write(body)
        def ok(self): return "sess=1" in (self.headers.get("Cookie") or "")
        def do_GET(self):
            u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
            if u.path == "/fmscan_login.php" and "lgn" in q:
                if q.get("accountwhere") == ["MWLIST"] and q.get("lgn") == ["iu4jnr@example.org"] and q.get("pwd") == ["segreta"]:
                    if not state["verified"]:
                        return self._send(b"Your login was correct, but your account is currently being verified")
                    return self._send(b"<p>welcome</p>", cookie="sess=1; Path=/")
                return self._send(LOGIN)
            if u.path == "/perseus.php":
                if not self.ok(): return self._send(LOGIN)
                if "go" in q: return self._send(csv, "text/csv")
                return self._send(b'<a href="/index.php">home</a><form action="/perseus.php" method="get"><input type="hidden" name="set" value="lwmw">'
                                  b'<input type="radio" name="sep" value=";" checked><input type="submit" name="go" value="DOWNLOAD userlist1.csv"></form>')
            self._send(LOGIN)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    mwlist.FMSCAN_LOGIN = base + "/fmscan_login.php"; mwlist.LIST_URL = base + "/perseus.php"
    try:
        db = mwlist.MwDB()
        try:
            mwlist.download("iu4jnr@example.org", "sbagliata", db); raise SystemExit("atteso rifiuto")
        except RuntimeError as e:
            assert "rifiutato" in str(e), e
        assert os.path.exists(os.path.join(mwlist.cache_dir(), "debug.html")) and "sbagliata" not in open(os.path.join(mwlist.cache_dir(), "debug.html")).read()
        state["verified"] = False                                       # account appena creato: ancora in verifica
        try:
            mwlist.download("iu4jnr@example.org", "segreta", db); raise SystemExit("atteso errore di verifica")
        except RuntimeError as e:
            assert "in verifica" in str(e), e
        state["verified"] = True
        steps = []
        assert mwlist.download("iu4jnr@example.org", "segreta", db, regions={"AS"}, progress=lambda f, t: steps.append((f, t))) == 1 and len(db) == 1
        assert [f for f, _ in steps] == sorted(f for f, _ in steps) and steps[-1][0] == 1.0 and mwlist.saved_path() in steps[-1][1], steps
        assert mwlist.parse_regions("EU, na,xx") == {"EU", "NA"} and mwlist.parse_regions("") == set()
        assert mwlist.download("iu4jnr@example.org", "segreta", db) == 65 and len(db) == 65 and os.path.exists(mwlist.saved_path())
        assert not mwlist.needs_refresh() and mwlist.needs_refresh(time.time() + 31 * 86400)
        try:
            mwlist.fetch_with_login("", ""); raise SystemExit("atteso errore")
        except RuntimeError:
            pass
    finally:
        srv.shutdown()


main()
server_test()
print("OK server")
