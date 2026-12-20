"""Scheda HF decoder: scelta dei 4 flussi piu' forti, riquadri stabili, Packet HF, scadenza."""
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
    print("OK test_hfview")


if __name__ == "__main__":
    main()
