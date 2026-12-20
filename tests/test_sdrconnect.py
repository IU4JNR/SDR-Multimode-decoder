"""SDRconnect: client WebSocket (interoperabilita' con la libreria 'websockets') e catena completa
con un finto server SDRconnect che invia IQ int16 sintetico."""
import json
import os
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from websockets.sync.server import serve

from flexcw.config import Config
from flexcw.sdrconnect import SdrConnectController, Decimator, parse_target
from flexcw.wsclient import WsClient
from test_dsp import synth


def test_parse_target_and_decimator():
    assert parse_target("") == ("127.0.0.1", 5454)
    assert parse_target("192.168.1.5:6000") == ("192.168.1.5", 6000)
    assert parse_target("ws://pc:5454/") == ("pc", 5454)
    d = Decimator(4)
    x = (np.arange(1000) + 1j * np.arange(1000)).astype(np.complex64)
    out = np.concatenate([d.feed(x[:333]), d.feed(x[333:])])
    ref = x[:1000].reshape(-1, 4).mean(axis=1)
    assert len(out) == 250 and np.allclose(out, ref)


def test_wsclient_interop():
    got = []

    def handler(ws):
        for m in ws:
            got.append(m)
            ws.send("eco:" + m if isinstance(m, str) else b"\x02\x00" + m)
            ws.send(b"x" * 70000)                       # messaggio lungo (lunghezza a 64 bit)
            break

    srv = serve(handler, "127.0.0.1", 0)
    port = srv.socket.getsockname()[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = WsClient("127.0.0.1", port)
    c.connect()
    c.send_text("ciao" * 300)                           # > 125 byte e > 512: maschera numpy
    op1, m1 = c.recv()
    op2, m2 = c.recv()
    c.close()
    srv.shutdown()
    assert got == ["ciao" * 300] and op1 == 1 and m1.decode() == "eco:" + "ciao" * 300
    assert op2 == 2 and len(m2) == 70000


class FakeSdrConnect:
    def __init__(self, rate=384000, secs=40, center=14_050_000, stations=None, iq=None, vfo=None, declared=None, audio=None, iq_delay=0.0):
        self.declared, self.audio, self.iq_delay = declared, audio, iq_delay
        self.rate, self.center, self.vfo = rate, center, (center + 10000 if vfo is None else vfo)
        self.iq = iq
        self.cmds = []
        self.stations = stations
        self.secs = secs
        self.srv = serve(self.handler, "127.0.0.1", 0)
        self.port = self.srv.socket.getsockname()[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def _apump(self, send, stop):
        a = (np.clip(self.audio, -1, 1) * 12000.0).astype("<i2")
        st = np.empty(len(a) * 2, "<i2")
        st[0::2] = st[1::2] = a
        step = 2400
        t0 = time.time()
        for k in range(0, len(a), step):
            if stop.is_set():
                return
            send(b"\x01\x00" + st[2 * k:2 * (k + step)].tobytes())
            dt = t0 + (k + step) / 48000.0 - time.time()
            if dt > 0:
                time.sleep(dt)

    def handler(self, ws):
        streaming = threading.Event()
        stop = threading.Event()
        lock = threading.Lock()

        def send(m):
            with lock:
                ws.send(m)

        def pump():
            x = (self.iq if self.iq is not None else synth(self.rate, self.secs, self.stations, noise=0.3, seed=3)) * 6000.0
            iq = np.empty(len(x) * 2, "<i2")
            iq[0::2], iq[1::2] = x.real.astype(np.int16), x.imag.astype(np.int16)
            step = int(self.rate * 0.05)
            time.sleep(self.iq_delay)                    # dispositivo avviato in ritardo
            t0 = time.time()
            for k in range(0, len(x), step):
                if stop.is_set():
                    return
                send(b"\x02\x00" + iq[2 * k:2 * (k + step)].tobytes())
                dt = t0 + (k + step) / self.rate - time.time()
                if dt > 0:
                    time.sleep(dt)

        try:
            for m in ws:
                d = json.loads(m)
                self.cmds.append(d)
                et, p = d["event_type"], d.get("property")
                if et == "get_property":
                    v = {"device_center_frequency": self.center, "device_vfo_frequency": self.vfo,
                         "device_sample_rate": (self.declared or self.rate), "api_version": "1"}.get(p)
                    if v is not None:
                        send(json.dumps({"event_type": "get_property_response", "property": p,
                                         "device": "primary", "value": str(v)}))
                elif et == "set_property":
                    if p == "device_center_frequency":
                        self.center = int(d["value"])
                    elif p == "device_vfo_frequency":
                        self.vfo = int(d["value"])
                    send(json.dumps({"event_type": "property_changed", "property": p,
                                     "device": "primary", "value": d["value"]}))
                elif et == "audio_stream_enable" and d["value"] == "true" and self.audio is not None and not stop.is_set() \
                        and not getattr(self, "_a_on", False):
                    self._a_on = True
                    threading.Thread(target=self._apump, args=(send, stop), daemon=True).start()
                elif et == "iq_stream_enable" and d["value"] == "true" and not streaming.is_set():
                    streaming.set()
                    threading.Thread(target=pump, daemon=True).start()
        finally:
            stop.set()


def test_controller_end_to_end():
    fake = FakeSdrConnect(stations=[(-20000, 22, "CQ CQ DE I3ABC I3ABC K ", 1.0),
                                    (15000, 20, "CQ DE DL1XYZ DL1XYZ K ", 0.8)])
    cfg = Config()
    cfg.telnet_port = 0
    cfg.min_spot_snr = 3.0
    logs, spots = [], []
    ctl = SdrConnectController(cfg, logs.append, spots.append)
    ctl.wait_s = 2.0
    ctl.connect(f"127.0.0.1:{fake.port}")
    t0 = time.time()
    while time.time() - t0 < 45 and not {s["call"] for s in spots} >= {"I3ABC", "DL1XYZ"}:
        time.sleep(0.3)
    calls = {s["call"]: s["freq_khz"] for s in spots}
    eng_fs, center = ctl.engine.fs, ctl.engine.center
    ok = ctl.tune(14030.0)                           # dentro il bandplan CW
    bad = ctl.tune(14110.0)                          # fuori da entrambi
    ctl.go_band("40m")
    time.sleep(0.5)
    ctl.disconnect()
    t1 = time.time()
    while time.time() - t1 < 5 and not any(c["event_type"] == "iq_stream_enable" and c["value"] == "false"
                                           for c in list(fake.cmds)):
        time.sleep(0.1)
    cmds = list(fake.cmds)
    print("spot:", calls, "fs", eng_fs, "centro", center)
    print("log:", [l for l in logs if "IQ" in l or "SDRconnect" in l][:4])
    assert abs(calls.get("I3ABC", 0) - 14030.0) < 0.6 and abs(calls.get("DL1XYZ", 0) - 14065.0) < 0.6, calls
    assert eng_fs == 192000 and center == 14_050_000
    assert ok and not bad
    sets = [(c["property"], c["value"]) for c in cmds if c["event_type"] == "set_property"]
    assert ("device_vfo_frequency", "14030000") in sets, sets
    assert ("demodulator", "CW") in sets, sets
    assert ("device_sample_rate", "125000") in sets, sets          # bande radioamatoriali: banda IQ 125 kS/s                    # selezionando una banda radioamatoriale: CW
    assert any(p == "device_center_frequency" and 7_000_000 <= int(v) <= 7_100_000 for p, v in sets), sets
    assert any(c["event_type"] == "iq_stream_enable" and c["value"] == "true" for c in cmds)
    assert any(c["event_type"] == "iq_stream_enable" and c["value"] == "false" for c in cmds)


def test_controller_rds_wide_fm():
    """Catena completa: SDRconnect a 384 kHz, stazione FM con RDS a 100.0 MHz, VFO sulla stazione."""
    from wide_synth import rds_iq
    x = rds_iq(384000, 9.0, snr_db=30)
    fake = FakeSdrConnect(rate=384000, center=100_000_000, vfo=100_000_000, iq=x)
    cfg = Config()
    cfg.telnet_port = 0
    cfg.mode_rds = True
    items = []
    ctl = SdrConnectController(cfg, lambda m: None, lambda s: None)
    ctl.on_wide = items.append
    ctl.wait_s = 1.0
    ctl.connect(f"127.0.0.1:{fake.port}")
    t0 = time.time()
    while time.time() - t0 < 40 and not any("TESTFM01" in i["text"] and "CIAO MMDEC" in i["text"] for i in items):
        time.sleep(0.3)
    ctl.disconnect()
    ok = [i for i in items if i["kind"] == "RDS" and "TESTFM01" in i["text"]]
    print("RDS dal controller:", ok[-1]["text"] if ok else items[-1:])
    assert ok and abs(ok[-1]["freq_khz"] - 100000.0) < 0.01 and "CIAO MMDEC" in ok[-1]["text"]


def _hfdl_chain(multi):
    """Catena completa SDRconnect -> motore -> HFDL (un canale sul VFO oppure due canali insieme), segnali sintetici a 216 kS/s."""
    import hfdl_synth as S
    fs, center = 216000.0, 8_940_000
    rng = np.random.default_rng(5)
    tot = None
    plan = [(8942000, 2, "UNO")] + ([(8921000, 1, "DUE")] if multi else [])
    for k, (dial, m1, txt) in enumerate(plan):
        pdu = S.mpdu_down([S.lpdu_data(S.acars_block(text="CHAIN " + txt))], dst_gs=7)
        iq = S.to_iq(S.frame_symbols(pdu, m1, rng), fs, off_hz=dial - center, snr_db=24, f_err=3.0 * k, seed=40 + k)
        if tot is None:
            tot = iq
        else:
            n = max(len(tot), len(iq))
            tot = np.concatenate([tot, np.zeros(n - len(tot), np.complex64)]) + np.concatenate([iq, np.zeros(n - len(iq), np.complex64)])
    tot = np.concatenate([np.zeros(int(fs), np.complex64), tot, np.zeros(int(fs), np.complex64)])
    tot = (tot / (np.abs(tot).max() + 1e-9) * 0.25).astype(np.complex64)
    fake = FakeSdrConnect(rate=int(fs), center=center, vfo=8_942_000, iq=tot)
    cfg = Config()
    cfg.telnet_port = 0
    cfg.mode_hfdl = True
    cfg.hfdl_chans = "8942,8921" if multi else ""
    items = []
    ctl = SdrConnectController(cfg, lambda m: None, lambda s: None)
    ctl.on_wide = items.append
    ctl.wait_s = 1.0
    ctl.connect(f"127.0.0.1:{fake.port}")
    want = ["CHAIN UNO"] + (["CHAIN DUE"] if multi else [])
    t0 = time.time()
    while time.time() - t0 < 60 and not all(any(w in i["text"] for i in items) for w in want):
        time.sleep(0.3)
    ctl.disconnect()
    hf = [i for i in items if i["kind"] == "HFDL"]
    print("HFDL dal controller:", [(round(i["freq_khz"]), i["text"][:50]) for i in hf])
    for w in want:
        assert any(w in i["text"] for i in hf), (w, hf)
    return hf


def test_controller_hfdl():
    hf = _hfdl_chain(False)
    assert abs(hf[0]["freq_khz"] - 8942.0) < 0.01


def test_controller_hfdl_multi():
    hf = _hfdl_chain(True)
    assert {round(i["freq_khz"]) for i in hf} >= {8942, 8921}


TESTS = [test_parse_target_and_decimator, test_wsclient_interop, test_controller_end_to_end, test_controller_rds_wide_fm,
         test_controller_hfdl, test_controller_hfdl_multi]
if __name__ == "__main__":
    for t in TESTS:
        t0 = time.time()
        t()
        print(f"ok  {t.__name__} ({time.time() - t0:.1f}s)")
    print("OK")
