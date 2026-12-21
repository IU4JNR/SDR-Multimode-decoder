"""Scheda Maritime decoder: scelta dei 4 flussi piu' forti, riquadri stabili, Packet HF, scadenza."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flexcw.hfview import HfStreams, hf_label


def ch(mode, f, snr, raw="X"):
    return dict(mode=mode, freq=f * 1000.0, snr=snr, raw=raw)


def main():
    assert hf_label("NAVTEX") and hf_label("DSC") and hf_label("PACTOR 1") and hf_label("AMTOR-FEC") and hf_label("SITOR-B")
    assert not hf_label("RTTY 45") and not hf_label("PSK31") and not hf_label("CW") and not hf_label("")
    h = HfStreams()
    now = 1000.0
    h.update_channels([ch("NAVTEX", 4209.5, 30, "ZCZC FA01"), ch("DSC", 8414.5, 12, "MAYDAY"), ch("PACTOR 1", 7040.2, 20, "CQ"),
                      ch("AMTOR-FEC", 14090.1, 8, "TEST"), ch("RTTY 45", 7040.0, 40, "IGNORATO"), ch("CW", 7010.0, 40)], now)
    sel = h.select(now)
    labs = [s["label"] for k, s in sel if s]
    assert labs == ["NAVTEX", "PACTOR 1", "DSC", "AMTOR-FEC"], labs          # ordinati per segnale, RTTY/CW esclusi
    assert sel[0][1]["text"] == "ZCZC FA01"
    # un quinto flusso piu' forte entra al posto del piu' debole; gli altri restano nel proprio riquadro
    pos = {s["label"]: i for i, (k, s) in enumerate(sel)}
    now += 1
    h.update_channels([ch("PACTOR 2", 3600.0, 25, "NUOVO"), ch("NAVTEX", 4209.5, 30, "ZCZC FA01 B"), ch("DSC", 8414.5, 12), ch("PACTOR 1", 7040.2, 20)], now)
    sel = h.select(now)
    pos2 = {s["label"]: i for i, (k, s) in enumerate(sel) if s}
    assert "PACTOR 2" in pos2 and len(pos2) == 4, pos2
    assert pos2["NAVTEX"] == pos["NAVTEX"] and pos2["DSC"] == pos["DSC"] and pos2["PACTOR 1"] == pos["PACTOR 1"], (pos, pos2)
    assert "AMTOR-FEC" not in pos2 or pos2["AMTOR-FEC"] is None        # il piu' debole (8 dB) e' uscito
    # Packet HF (senza misura di segnale: valore nominale, compare se c'e' un riquadro libero o piu' debole)
    now += 20
    h.update_channels([ch("NAVTEX", 4209.5, 30), ch("DSC", 8414.5, 12)], now)
    h.add_packet(dict(freq_khz=14103.0, text="IU4JNR>CQ: ciao"), now)
    assert any(s and s["label"] == "Packet HF" for k, s in h.select(now))
    assert "ciao" in [s for k, s in h.select(now) if s and s["label"] == "Packet HF"][0]["text"]
    # scadenza dopo 3 minuti senza ricezione
    h.select(now + 400)
    assert not h.streams, h.streams
    # caratteri di controllo rimossi
    h.update_channels([ch("NAVTEX", 518.0, 20, "A\x00B\x07C\nD")], now + 500)
    assert [s for k, s in h.select(now + 500) if s][0]["text"] == "ABC\nD"
    # --- 60 s senza testo nuovo: il riquadro si libera; il testo nuovo lo riporta
    h = HfStreams()
    h.update_channels([dict(id=1, mode="NAVTEX", freq=4209500.0, snr=30.0, raw="ZCZC FA01")], 0.0)
    assert h.select(0.0)[0][1]["label"] == "NAVTEX"
    h.update_channels([dict(id=1, mode="NAVTEX", freq=4209500.0, snr=30.0, raw="ZCZC FA01")], 40.0)     # stesso testo: non e' nuovo
    assert h.select(40.0)[0][1] is not None
    h.update_channels([dict(id=1, mode="NAVTEX", freq=4209500.0, snr=30.0, raw="ZCZC FA01")], 61.0)
    assert h.select(61.0)[0] == (None, None) and all(x == (None, None) for x in h.select(61.0)), "dopo 60 s senza testo nuovo il riquadro e' libero"
    h.update_channels([dict(id=1, mode="NAVTEX", freq=4209500.0, snr=30.0, raw="ZCZC FA01 GALE")], 62.0)   # testo nuovo: ricompare
    assert h.select(62.0)[0][1]["label"] == "NAVTEX"
    # un flusso senza alcun testo viene liberato dopo 60 s dalla comparsa
    h2 = HfStreams()
    h2.update_channels([dict(id=2, mode="DSC", freq=8414500.0, snr=10.0, raw="")], 0.0)
    assert h2.select(30.0)[0][1] is not None and h2.select(61.0)[0] == (None, None)
    # --- invio a mano al riquadro scelto (anche un segnale non digitale HF), sostituisce il contenuto, segue il canale
    h = HfStreams()
    h.update_channels([ch("NAVTEX", 4209.5, 30, "A"), ch("DSC", 8414.5, 12, "B")], 100.0)
    h.select(100.0)
    rtty = dict(id=77, mode="RTTY 45", freq=7040000.0, snr=15.0, raw="CQ TEST")
    h.send(3, rtty, 100.0)
    sel = h.select(100.0)
    assert sel[3][1]["label"] == "RTTY 45" and sel[3][1]["text"] == "CQ TEST" and sel[0][1]["label"] == "NAVTEX" and sel[1][1]["label"] == "DSC"
    rtty2 = dict(rtty, raw="CQ TEST DE IU4JNR", freq=7040020.0)
    h.update_channels([rtty2], 110.0)
    sel = h.select(110.0)
    assert sel[3][1]["text"].endswith("IU4JNR") and abs(sel[3][1]["freq"] - 7040.02) < 1e-6
    # il riquadro inviato a mano non viene scalzato da un segnale piu' forte
    h.update_channels([dict(id=5, mode="PACTOR 1", freq=3600000.0, snr=40.0, raw="FORTE"), ch("AMTOR-FEC", 14090.1, 25, "Q")], 111.0)
    sel = h.select(111.0)
    assert sel[3][1]["label"] == "RTTY 45" and len({k for k, s in sel if k}) == len([k for k, s in sel if k])
    # stesso canale inviato a un altro riquadro: si sposta, non si duplica
    h.send(0, rtty2, 112.0)
    sel = h.select(112.0)
    assert sel[0][1]["label"] == "RTTY 45" and sel[3][0] != sel[0][0], [s and s["label"] for k, s in sel]
    # anche il riquadro inviato a mano si libera dopo 60 s senza testo nuovo
    h.update_channels([rtty2], 175.0)
    assert h.select(175.0)[0] == (None, None)
    print("OK test_hfview")


if __name__ == "__main__":
    main()
