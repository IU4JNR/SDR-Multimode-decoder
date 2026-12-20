"""EiBi: parser, attivita' (giorni, ore, mezzanotte, date), stagioni, ricerca, download con file conservato, filtro nel motore."""
import os, sys, tempfile, time, datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["APPDATA"] = tempfile.mkdtemp()          # cartella di configurazione isolata
from flexcw import eibi
from flexcw.eibi import EibiDB, parse

HDR = "kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop\n"


def sample(n=1200):
    rows = [
        "6070;0000-2400;;D;Deutsche Welle;G;Eu;;1;;",
        "9410;0500-0600;1245;ENG;BBC World Service;E;Afr;;1;;",
        "7200;2300-0100;Mo;USA;Radio Test;E;NAm;;1;;",
        "5000;0000-2400;Sa-Su;USA;Weekend;E;NAm;;1;;",
        "11800;0000-2400;;ITA;Stagionale;I;Eu;;1;0315;0930",
        "11900;0000-2400;;ITA;Stagionale2;I;Eu;;1;1503;3009",
        "11950;0000-2400;;ITA;Ambigua;I;Eu;;1;0301;0302",
        "6000;0000-2400;irr;CHN;Irregolare;C;As;;1;;",
    ]
    rows += [f"{20000 + i};0000-2400;;X;Riempimento {i};E;Eu;;1;;" for i in range(n)]
    return HDR + "\n".join(rows) + "\n"


def t(y, mo, d, h, mi):
    return datetime.datetime(y, mo, d, h, mi, tzinfo=datetime.timezone.utc).timestamp()


def main():
    ents = parse(sample())
    assert len(ents) == 1208 and ents[0].khz == 6070 and ents[0].station == "Deutsche Welle"
    assert parse("kHz;Time(UTC);Days\nabc;def\n") == []                 # intestazione e righe non valide ignorate
    db = EibiDB()
    try:
        db.load_text(HDR + "6070;0000-2400;;D;X;G;Eu\n")
        assert False
    except ValueError:
        pass
    assert db.load_text(sample(), "s.csv") == 1208
    # 2026-12-21 e' lunedi'
    mon = lambda h, m: t(2026, 12, 21, h, m)
    assert db.lookup(6070.0, mon(12, 0))[0][0].station == "Deutsche Welle"
    assert db.lookup(6070.8, mon(12, 0), tol=1.0) and not db.lookup(6072.0, mon(12, 0), tol=1.0)
    # BBC 0500-0600 giorni 1245 (lun, mar, gio, ven)
    assert db.lookup(9410, mon(5, 30)) and not db.lookup(9410, mon(6, 0)) and not db.lookup(9410, mon(4, 59))
    assert not db.lookup(9410, t(2026, 12, 23, 5, 30))                  # mercoledi'
    # a cavallo della mezzanotte: lunedi' 2300-0100 vale fino a martedi' 01:00
    assert db.lookup(7200, mon(23, 30)) and db.lookup(7200, t(2026, 12, 22, 0, 30))
    assert not db.lookup(7200, t(2026, 12, 22, 23, 30)) and not db.lookup(7200, t(2026, 12, 21, 0, 30))
    # Sa-Su
    assert db.lookup(5000, t(2026, 12, 26, 10, 0)) and not db.lookup(5000, mon(10, 0))
    # date di inizio/fine (15 marzo - 30 settembre): non attiva a dicembre, attiva a giugno
    assert not db.lookup(11800, mon(10, 0)) and db.lookup(11800, t(2026, 6, 10, 10, 0))
    assert not db.lookup(11900, mon(10, 0)) and db.lookup(11900, t(2026, 6, 10, 10, 0))       # formato giorno-mese
    assert db.lookup(11950, mon(10, 0))                                  # data ambigua: ignorata, sempre valida
    # irregolare: considerata in onda
    assert db.lookup(6000, mon(3, 0))
    # tutte: anche le non attive, dopo quelle in onda, con orario nel testo
    h = db.lookup(9410, mon(12, 0), active_only=False)
    assert h and not h[0][1] and "0500-0600" in EibiDB.describe(h[0][0], h[0][1])
    assert "BBC World Service E > Afr" in EibiDB.describe(h[0][0], True)
    assert db.active_near(6070.5, 1.0, mon(1, 0)) and not db.active_near(6100.0, 1.0, mon(1, 0))
    r = db.in_range(6000, 6100, mon(12, 0))
    assert [x[0] for x in r] == [6000, 6070], r
    # stagioni
    d = datetime.date
    assert eibi.season_tag(d(2026, 12, 20)) == "b26" and eibi.season_tag(d(2027, 2, 1)) == "b26"
    assert eibi.season_tag(d(2026, 10, 24)) == "a26" and eibi.season_tag(d(2026, 10, 25)) == "b26"
    assert eibi.season_tag(d(2026, 3, 28)) == "b25" and eibi.season_tag(d(2026, 3, 29)) == "a26"
    assert eibi.prev_season_tag("b26") == "a26" and eibi.prev_season_tag("a26") == "b25"
    assert eibi.tag_order("a26") < eibi.tag_order("b26") < eibi.tag_order("a27")
    # download, ritenzione e fallback sulla stagione precedente
    cur = eibi.season_tag(d(2026, 12, 20))
    calls = []

    def fetch_ok(url, timeout=30):
        calls.append(url)
        return sample().encode("utf-8")

    assert eibi.needs_download(d(2026, 12, 20), 1e9)
    r = eibi.download(d(2026, 12, 20), 1e9, fetch=fetch_ok)
    assert r and r[0] == "b26" and os.path.isfile(r[1]) and calls[0].endswith("sked-b26.csv"), (r, calls)
    assert not eibi.needs_download(d(2026, 12, 20), 1e9 + 100)            # appena scaricato / tentativo recente
    assert not eibi.needs_download(d(2026, 12, 20), 1e9 + 7 * 3600)       # file giovane
    assert eibi.needs_download(d(2026, 12, 20), 1e9 + 15 * 86400)         # file vecchio di oltre 2 settimane
    # file della stagione nuova non ancora pubblicato: scarica la precedente
    def fetch_prev(url, timeout=30):
        if "sked-b27" in url:
            raise OSError("404")
        return sample().encode("utf-8")
    r2 = eibi.download(d(2027, 11, 1), 2e9, fetch=fetch_prev)
    assert r2 and r2[0] == "a27", r2
    # download fallito: il file conservato resta usabile
    assert eibi.download(d(2026, 12, 20), 3e9, fetch=lambda u, timeout=30: (_ for _ in ()).throw(OSError("rete"))) is None
    # contenuto non valido: non sovrascrive
    assert eibi.download(d(2026, 12, 20), 4e9, fetch=lambda u, timeout=30: b"<html>errore</html>") is None
    assert eibi.local_files() and eibi.local_files()[0][0] == "a27"
    # ritenzione: restano gli ultimi 2 file fino alla stagione scaricata
    for tag in ("a25", "b25", "a26"):
        with open(os.path.join(eibi.cache_dir(), eibi.file_name(tag)), "w") as f:
            f.write(sample())
    eibi.download(d(2026, 12, 20), 5e9, fetch=fetch_ok)
    past = [x[0] for x in eibi.local_files() if eibi.tag_order(x[0]) <= eibi.tag_order("b26")]
    assert past == ["b26", "a26"], past
    # caricamento del file conservato piu' adatto alla data
    db2 = EibiDB()
    got = eibi.load_best(db2, d(2026, 12, 20))
    assert got and got[0] == "b26" and len(db2) == 1208, got                # stagioni future ignorate
    print("OK test_eibi (dati)")
    # filtro antifalsi nel motore
    from flexcw.config import Config
    from flexcw.dsp import SkimmerEngine
    eibi.DB.load_text(sample(), "s.csv")
    cfg = Config(); cfg.eibi_filter = True
    eng = SkimmerEngine(125000, 6070000, cfg, lambda *a: None)
    now_active = eibi.DB.active_near(6070.0, 1.0)
    assert now_active and eng._eibi_block(6070500.0) and not eng._eibi_block(6075000.0)
    cfg.eibi_filter = False
    assert not eng._eibi_block(6070500.0)
    print("OK test_eibi")


if __name__ == "__main__":
    main()
