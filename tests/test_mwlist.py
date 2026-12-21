"""MWLIST: parse del CSV userlist (file sintetico nel formato documentato), unione con EiBi, copia conservata."""
import os, sys, tempfile, calendar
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


main()
