"""Collaudo del collegamento TCI (AetherSDR, ExpertSDR...) con un server TCI simulato: WebSocket, flusso IQ, sintonia, spot."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from flexcw.app import Controller
from flexcw.config import Config
from flexcw.tci import parse_tci
from test_dsp import synth
from tci_fake import FakeTciServer


def test_parse():
    assert parse_tci("vfo:0,0,7074000;modulation:0,USB;ready;") == [("vfo", ["0", "0", "7074000"]), ("modulation", ["0", "USB"]), ("ready", [])]


def _run(port, **kw):
    x = synth(192000, 40, [(-20000, 20, "CQ CQ DE I3ABC I3ABC K ", 1.0)], seed=3)
    srv = FakeTciServer(port, x, **kw)
    cfg = Config()
    cfg.protocol, cfg.tci_port, cfg.telnet_port = "tci", port, 0
    cfg.min_spot_snr, cfg.spot_to_radio = 3.0, True
    logs, spots = [], []
    ctl = Controller(cfg, logs.append, spots.append)
    ctl.connect("127.0.0.1")
    return srv, cfg, ctl, logs, spots


def _wait(cond, t=45):
    t0 = time.time()
    while not cond() and time.time() - t0 < t:
        time.sleep(0.2)


def test_tci_decodes_and_controls():
    srv, cfg, ctl, logs, spots = _run(50931)
    _wait(lambda: spots)
    assert spots and spots[0]["call"] == "I3ABC", (spots, logs[-5:])
    assert abs(spots[0]["freq_khz"] - 14030.0) < 0.6, spots[0]          # centro 14050 kHz dal comando dds, segnale a -20 kHz
    # sintonia + modo (clic su uno spot): vfo e modulation
    assert ctl.tune(14025.0, "CW")
    _wait(lambda: any(c.startswith("modulation:0,CW") for c in srv.cmds), 5)
    assert any(c == "vfo:0,0,14025000" for c in srv.cmds), srv.cmds[-8:]
    assert any(c.startswith("modulation:0,CWU") for c in srv.cmds), srv.cmds[-8:]
    # spot inviato al server TCI
    _wait(lambda: any(c.startswith("spot:I3ABC,CW,14030000") for c in srv.cmds), 8)
    assert any(c.startswith("spot:I3ABC,CW,14030000") for c in srv.cmds), [c for c in srv.cmds if c.startswith("spot")]
    # cambio centro (preset): dds
    assert ctl._preset_hf(7_038_300, "USB", "prova")
    assert any(c == "dds:0,7038300" for c in srv.cmds), srv.cmds[-6:]
    ctl.disconnect()
    _wait(lambda: any(c.startswith("iq_stop") for c in srv.cmds), 5)
    assert any(c.startswith("iq_stop") for c in srv.cmds), srv.cmds[-12:]


def test_tci_without_dds_uses_vfo_and_refuses_unapplied_center():
    srv, cfg, ctl, logs, spots = _run(50932, send_dds=False, center_hz=14_030_000, vfo_hz=14_050_000)
    assert any("non comunica il centro" in l for l in logs), logs
    assert abs(ctl.engine.center - 14_050_000) < 1.0, ctl.engine.center       # centro stimato dal VFO
    ctl.disconnect()
    srv, cfg, ctl, logs, spots = _run(50933, apply_dds=False)                  # il server ignora dds:0,Hz;
    ctl._preset_hf(7_038_300, "USB", "prova")
    time.sleep(0.5)
    cp = getattr(ctl.engine, "center_pending", None)
    assert cp is None or abs(cp - 14_050_000.0) < 1.0, cp                  # nessun finto ricentraggio
    assert abs(ctl.engine.center - 14_050_000) < 1.0, ctl.engine.center
    ctl.disconnect()


TESTS = [test_parse, test_tci_decodes_and_controls, test_tci_without_dds_uses_vfo_and_refuses_unapplied_center]
def test_mode_survives_band_memory_of_server():
    """Alcuni server TCI, dopo il cambio di frequenza, rimettono il modo della banda (CW): il modo richiesto va ripristinato."""
    srv, cfg, ctl, logs, spots = _run(50937)
    _wait(lambda: srv.streaming, 10)
    srv.flip_mode = "CWU"
    assert ctl._preset_hf(7_038_300, "USB", "prova")
    _wait(lambda: srv.mod == "USB" and srv.cmds.count("modulation:0,USB") >= 2, 8)
    assert srv.mod == "USB", (srv.mod, srv.cmds[-8:])
    ctl.disconnect()


def test_tci_hfdl_multichannel():
    """HFDL a piu' canali dal flusso IQ TCI (192 kS/s) con segnali sintetici."""
    import numpy as np
    import hfdl_synth as S
    from scipy.signal import resample_poly
    fs, center = 192000.0, 8_930_000
    rng = np.random.default_rng(5)
    tot = None
    for k, (dial, m1, txt) in enumerate([(8942000, 2, "UNO"), (8921000, 1, "DUE")]):
        pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="TCIHF " + txt))], dst_gs=7)
        iq = S.to_iq(S.frame_symbols(pdu, m1, rng), 216000.0, off_hz=dial - center, snr_db=24, f_err=3.0 * k, seed=40 + k)
        iq = resample_poly(iq, 8, 9).astype(np.complex64)        # 216 -> 192 kS/s (il sintetizzatore vuole multipli di 5400)
        if tot is None:
            tot = iq
        else:
            n = max(len(tot), len(iq))
            tot = np.concatenate([tot, np.zeros(n - len(tot), np.complex64)]) + np.concatenate([iq, np.zeros(n - len(iq), np.complex64)])
    tot = np.concatenate([np.zeros(int(8 * fs), np.complex64), tot, np.zeros(int(fs), np.complex64)])   # il server TCI parte subito: lead per il motore
    tot = (tot / (np.abs(tot).max() + 1e-9) * 0.25).astype(np.complex64)
    port = 50939
    srv = FakeTciServer(port, tot, center_hz=center, vfo_hz=8_942_000)
    cfg = Config()
    cfg.protocol, cfg.tci_port, cfg.telnet_port = "tci", port, 0
    cfg.mode_hfdl = True
    cfg.hfdl_chans = "8942,8921"
    items, logs = [], []
    ctl = Controller(cfg, logs.append, lambda s: None)
    ctl.on_wide = items.append
    ctl.connect("127.0.0.1")
    t0 = time.time()
    while time.time() - t0 < 60 and not all(any(w in i["text"] for i in items) for w in ("TCIHF UNO", "TCIHF DUE")):
        time.sleep(0.3)
    ctl.disconnect()
    hf = [i for i in items if i["kind"] == "HFDL"]
    print("HFDL TCI:", [(round(i["freq_khz"]), i["text"][:40]) for i in hf], logs[-4:])
    assert any("TCIHF UNO" in i["text"] for i in hf) and any("TCIHF DUE" in i["text"] for i in hf), (hf, logs)


def test_mode_names_follow_tci_standard():
    from flexcw.tci import TciRadio
    r = TciRadio("127.0.0.1", lambda m: None, 1)
    std = "AM,SAM,DSB,LSB,USB,CW,NFM,WFM,DIGL,DIGU,SPEC,DRM".split(",")
    r.modulations = std
    assert r._tci_mode("CW") == "CW"                       # in TCI il CW si chiama "CW", non "CWU"
    assert r._tci_mode("RTTY", 7.040e6) == "DIGL" and r._tci_mode("RTTY", 14.083e6) == "DIGU"
    assert r._tci_mode("DIGU") == "DIGU" and r._tci_mode("FM") == "NFM" and r._tci_mode("USB") == "USB"
    r.modulations = "am,usb,lsb,cwu,cwl,digu".split(",")
    assert r._tci_mode("CW") == "cwu"                      # server con nomi diversi e minuscoli
    r.modulations = "AM,USB,LSB".split(",")
    assert r._tci_mode("CW") == "USB" and r._tci_mode("RTTY", 14e6) == "USB"     # mai DIGU per un CW
    r.modulations = ["AM", "FM"]
    assert r._tci_mode("CW") is None                       # nessun modo adatto: non si cambia
    r.modulations = []
    assert r._tci_mode("CW") == "CW"



def test_falls_back_to_other_tci_port():
    """Porta impostata 50001 ma il server (ExpertSDR2) ascolta su 40001: il programma la trova da solo."""
    x = synth(192000, 40, [(-20000, 20, "CQ CQ DE I3ABC I3ABC K ", 1.0)], seed=3)
    srv = FakeTciServer(40001, x)
    cfg = Config()
    cfg.protocol, cfg.tci_port, cfg.telnet_port = "tci", 50001, 0
    logs = []
    ctl = Controller(cfg, logs.append, lambda s: None)
    ctl.connect("127.0.0.1")
    assert cfg.tci_port == 40001, cfg.tci_port
    assert any("40001" in l for l in logs), logs
    ctl.disconnect()



def test_connection_errors_are_explained():
    import socket, threading
    from flexcw.tci import TciRadio
    # porta chiusa -> rifiutata
    s0 = socket.socket(); s0.bind(("127.0.0.1", 0)); port = s0.getsockname()[1]; s0.close()
    try:
        TciRadio("127.0.0.1", lambda m: None, port).connect(2.0)
        raise AssertionError("doveva fallire")
    except ConnectionError as e:
        # Linux: connessione rifiutata subito; Windows: la porta chiusa in locale viene ritentata per ~2 s e poi risulta "nessuna risposta"
        assert ("rifiutata" in str(e) or "Nessuna risposta" in str(e)) and "TCI server" in str(e), e
    # porta che accetta ma non parla WebSocket -> messaggio sull'handshake
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
    keep = []
    threading.Thread(target=lambda: keep.append(srv.accept()), daemon=True).start()
    try:
        TciRadio("127.0.0.1", lambda m: None, port).connect(1.0)
        raise AssertionError("doveva fallire")
    except ConnectionError as e:
        assert "handshake" in str(e) and "50001" in str(e), e
    srv.close()


if __name__ == "__main__":
    for t in TESTS + [test_tci_hfdl_multichannel, test_mode_survives_band_memory_of_server, test_mode_names_follow_tci_standard, test_falls_back_to_other_tci_port, test_connection_errors_are_explained]:
        t0 = time.time()
        t()
        print(f"ok  {t.__name__} ({time.time() - t0:.1f}s)")
    print("OK")
