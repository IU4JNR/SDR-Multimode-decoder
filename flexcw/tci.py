"""Client TCI (Transceiver Control Interface di Expert Electronics) su WebSocket, senza librerie esterne.

Serve per collegarsi a un server TCI: AetherSDR (Linux, macOS, Windows), ExpertSDR2/3, Thetis, SunSDR...
- comandi: messaggi di testo "nome:arg1,arg2;" (anche piu' comandi in un messaggio);
- flusso IQ: messaggi binari con intestazione di 64 byte (16 uint32 little-endian: receiver, sample_rate, format,
  codec, crc, length, type, channels, 8 riservati) seguita dai campioni; type 0 = IQ, float32 I/Q alternati.
  `length` e' il numero di campioni reali (cioe' 2 per ogni campione complesso).
Il centro del flusso IQ non e' nell'intestazione: lo comunica il comando "dds:trx,Hz;".

TciRadio imita l'interfaccia di FlexRadio (pans, slices, command/send con i comandi SmartSDR usati dal programma),
cosi' il resto del programma (sintonia, preset, spot) funziona con entrambi i protocolli."""
import base64
import os
import socket
import struct
import threading
import time

import numpy as np

TCI_PORT = 50001
PAN_ID = "tci"
HEADER = 64
SPOT_COLOR = 0xFF7FFF00                  # ARGB (intero) degli spot inviati al server



# --------------------------------------------------------------------------- WebSocket minimale (client)
class WebSocket:
    def __init__(self, host, port, timeout=8.0, log=None):
        log = log or (lambda m: None)
        try:
            self.sock = socket.create_connection((host, port), timeout)
        except socket.timeout:
            raise ConnectionError(
                f"Nessuna risposta da {host}:{port} dopo {timeout:.0f} s. Controlla che l'indirizzo sia quello del COMPUTER con AetherSDR "
                f"(non quello della radio), che nel pannello «TCI server» di AetherSDR il server sia ATTIVO sulla porta {port} "
                "e che il firewall non blocchi la connessione.") from None
        except ConnectionRefusedError:
            raise ConnectionError(f"Connessione rifiutata da {host}:{port}: nessun server TCI in ascolto. Attiva il TCI server in AetherSDR "
                                  "(o nel programma che lo offre) e verifica la porta.") from None
        except OSError as e:
            raise ConnectionError(f"Impossibile collegarsi a {host}:{port}: {e}") from None
        log(f"TCI: connessione TCP a {host}:{port} stabilita, handshake WebSocket…")
        self.sock.settimeout(timeout)
        self.local_ip = self.sock.getsockname()[0]
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            try:
                d = self.sock.recv(4096)
            except socket.timeout:
                raise ConnectionError(f"{host}:{port} accetta la connessione ma non risponde all'handshake WebSocket: "
                                      "la porta non sembra quella del server TCI (di solito 50001).") from None
            if not d:
                raise ConnectionError("Il server TCI ha chiuso la connessione durante l'handshake")
            buf += d
            if len(buf) > 65536:
                raise ConnectionError("Risposta di handshake TCI non valida")
        head, _, self._buf = buf.partition(b"\r\n\r\n")
        first = head.split(b"\r\n", 1)[0].decode("latin1")
        if " 101" not in first:
            raise ConnectionError(f"Il server TCI ha rifiutato il WebSocket: {first}")
        log("TCI: handshake WebSocket riuscito")
        self.sock.settimeout(None)
        self._lock = threading.Lock()
        self._frag = b""
        self._frag_op = None

    def _need(self, n):
        while len(self._buf) < n:
            d = self.sock.recv(65536)
            if not d:
                raise ConnectionError("connessione chiusa")
            self._buf += d
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def recv(self):
        """Prossimo messaggio completo: ('text', str) oppure ('binary', bytes); None se il server chiude."""
        while True:
            b0, b1 = self._need(2)
            fin, op = bool(b0 & 0x80), b0 & 0x0F
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._need(8))[0]
            mask = self._need(4) if b1 & 0x80 else None
            data = self._need(n) if n else b""
            if mask:
                data = (np.frombuffer(data, np.uint8) ^ np.resize(np.frombuffer(mask, np.uint8), n)).tobytes()
            if op == 8:
                return None
            if op == 9:
                self._send(0xA, data)
                continue
            if op == 10:
                continue
            if op in (1, 2):
                self._frag_op, self._frag = op, data
            elif op == 0:
                self._frag += data
            if fin:
                op, data = self._frag_op, self._frag
                self._frag, self._frag_op = b"", None
                return ("text", data.decode("utf-8", "ignore")) if op == 1 else ("binary", data)

    def _send(self, op, data):
        mask = os.urandom(4)
        n = len(data)
        head = bytes([0x80 | op])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        body = (np.frombuffer(data, np.uint8) ^ np.resize(np.frombuffer(mask, np.uint8), n)).tobytes() if n else b""
        with self._lock:
            self.sock.sendall(head + mask + body)

    def send_text(self, s):
        self._send(1, s.encode("utf-8"))

    def close(self):
        try:
            self._send(8, b"")
            self.sock.shutdown(socket.SHUT_WR)      # chiusura ordinata: chiudere subito con dati IQ non letti genera un RST e il server perde gli ultimi comandi (iq_stop)
            time.sleep(0.25)
        except Exception:
            pass
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- radio TCI
def parse_tci(text):
    """'vfo:0,0,7074000;modulation:0,USB;ready;' -> [('vfo', ['0','0','7074000']), ('modulation', [...]), ('ready', [])]"""
    out = []
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, args = part.partition(":")
        out.append((name.strip().lower(), [a.strip() for a in args.split(",")] if args else []))
    return out


class TciRadio:
    """Connessione a un server TCI con la stessa interfaccia usata dal Controller per FlexRadio."""

    def __init__(self, ip, log=print, port=TCI_PORT):
        self.ip, self.log, self.port = ip, log, int(port)
        self.ws = None
        self.version = "TCI"
        self.local_ip = None
        self.pans = {}
        self.slices = {}
        self.streams = {}
        self.on_slice = None
        self.on_pan = None
        self.on_binary = None            # callback(bytes): messaggi binari (flusso IQ)
        self.alive = False
        self._logged_first = False
        self.ready = threading.Event()
        self.trx_count = 1
        self.iq_rate = None              # iq_samplerate annunciato dal server
        self.if_limits = None
        self.modulations = []
        self.center_known = False        # il server ha comunicato "dds" (centro del flusso IQ)
        self._dds_event = threading.Event()
        self._spots = {}
        self._spot_n = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ connessione
    def connect(self, timeout=8.0):
        self.ws = WebSocket(self.ip, self.port, timeout, self.log)
        self.local_ip = self.ws.local_ip
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()
        if not self.ready.wait(timeout):
            self.log("Il server TCI non ha inviato 'ready;': continuo comunque")
        self._set_slice(0, in_use="1", active="1")
        # richieste di stato (alcuni server non le inviano da soli)
        self.raw("dds:0;")
        self.raw("vfo:0,0;")
        self.raw("modulation:0;")
        self.raw("iq_samplerate;")
        t0 = time.time()
        while "center" not in self.pans.get(PAN_ID, {}) and time.time() - t0 < 1.5:
            time.sleep(0.05)
        if "center" not in self.pans.get(PAN_ID, {}):
            f = self.slices.get("0", {}).get("RF_frequency")
            if f:
                self.log("ATTENZIONE: il server TCI non comunica il centro del flusso IQ (comando dds): "
                         "uso la frequenza del VFO come centro. Se i segnali risultano spostati, "
                         "porta il centro del panadapter sul VFO o usa un server che invii dds.")
                self._set_pan(center_mhz=float(f))
            else:
                raise ConnectionError("Il server TCI non ha comunicato ne' dds ne' vfo")

    def close(self):
        self.alive = False
        if self.ws:
            self.ws.close()

    # ------------------------------------------------------------------ lettura
    def _reader(self):
        try:
            while self.alive:
                m = self.ws.recv()
                if m is None:
                    break
                kind, data = m
                if not self._logged_first and kind == "text":
                    self._logged_first = True
                    self.log("TCI: primo messaggio dal server: " + data[:300].replace("\n", " "))
                if kind == "binary":
                    cb = self.on_binary
                    if cb:
                        cb(data)
                else:
                    for name, args in parse_tci(data):
                        try:
                            self._handle(name, args)
                        except Exception as e:
                            self.log(f"Errore parsing TCI ({name}): {e}")
        except Exception as e:
            if self.alive:
                self.log(f"Connessione TCI persa: {e}")
        if self.alive:
            self.log("Connessione TCI persa")
        self.alive = False

    def _set_slice(self, idx, **kv):
        d = self.slices.setdefault(str(idx), {"in_use": "1"})
        d.update(kv)
        if self.on_slice:
            self.on_slice()

    def _set_pan(self, center_mhz=None, bandwidth_mhz=None):
        d = self.pans.setdefault(PAN_ID, {})
        if center_mhz is not None:
            d["center"] = f"{center_mhz:.6f}"
        if bandwidth_mhz is not None:
            d["bandwidth"] = f"{bandwidth_mhz:.6f}"
        if self.on_pan and "center" in d:
            self.on_pan(PAN_ID, d)

    def _handle(self, name, a):
        if name == "protocol":
            self.version = "TCI " + ",".join(a)
        elif name == "device":
            self.version = (self.version + " " if self.version != "TCI" else "TCI ") + ",".join(a)
            self.device = ",".join(a)
        elif name == "trx_count" and a:
            self.trx_count = max(1, int(a[0]))
            for i in range(self.trx_count):
                self._set_slice(i, in_use="1", active="1" if i == 0 else "0")
        elif name == "if_limits" and len(a) >= 2:
            self.if_limits = (float(a[0]), float(a[1]))
        elif name == "modulations_list":
            self.modulations = list(a)
        elif name == "iq_samplerate" and a:
            self.iq_rate = int(float(a[0]))
            self._set_pan(bandwidth_mhz=self.iq_rate / 1e6)
        elif name == "dds" and len(a) >= 2:
            if int(a[0]) == 0:
                self.center_known = True
                self._set_pan(center_mhz=float(a[1]) / 1e6)
                self._dds_event.set()
        elif name == "vfo" and len(a) >= 3:
            if int(a[1]) == 0:                      # canale A
                self._set_slice(int(a[0]), RF_frequency=f"{float(a[2]) / 1e6:.6f}", in_use="1")
        elif name == "modulation" and len(a) >= 2:
            self._set_slice(int(a[0]), mode=a[1].upper())
        elif name == "ready":
            self.ready.set()

    # ------------------------------------------------------------------ invio
    def raw(self, s):
        if s.split(":", 1)[0] in ("vfo", "dds", "modulation", "iq_samplerate") and s.count(",") >= (2 if s.startswith("vfo") else 1) \
                and not s.startswith("iq_samplerate:" + str(self.iq_rate or "")):
            self.log(f"TCI -> {s.rstrip(';')}")           # comandi di sintonia/modo inviati (diagnosi di frequenze o modi errati)
        self.ws.send_text(s)

    def _tci_mode(self, flex_mode, hz=None):
        """Nome TCI del modo. TCI standard: AM, SAM, DSB, LSB, USB, CW, NFM, WFM, DIGL, DIGU (non esiste «CWU»); se il server
        elenca i modi (modulations_list) si sceglie il primo candidato presente, senza mai passare a un modo digitale per un CW."""
        fm = flex_mode.upper()
        if fm == "RTTY":
            cands = ["DIGL", "DIGU", "USB"] if (hz is not None and hz < 10e6) else ["DIGU", "DIGL", "USB"]
        else:
            cands = {"CW": ["CW", "CWU", "USB"], "CWL": ["CWL", "CW", "LSB"], "DIGU": ["DIGU", "USB"], "DIGL": ["DIGL", "LSB"],
                     "FM": ["NFM", "FM"], "NFM": ["NFM", "FM"]}.get(fm, [fm])
        have = {m.upper(): m for m in self.modulations}
        if have:
            for c in cands:
                if c in have:
                    return have[c]
            return None                       # il server non ha un modo adatto: meglio lasciare quello attuale
        return cands[0]

    def _ensure_mode(self, idx, m):
        """Dopo un cambio di frequenza alcuni server TCI rimettono il modo memorizzato per quella banda (CW o USB a caso):
        si controlla che il modo richiesto sia rimasto e, se serve, lo si reinvia (fino a 3 volte)."""
        for d in (0.6, 1.2, 2.5):
            time.sleep(d)
            if not self.alive:
                return
            try:
                self.raw(f"modulation:{idx};")
                time.sleep(0.3)
                cur = str(self.slices.get(str(idx), {}).get("mode", "")).upper()
                if cur == m.upper():
                    return
                self.log(f"TCI: il server ha cambiato il modo in {cur or '?'}: rimetto {m}")
                self.raw(f"modulation:{idx},{m};")
            except Exception:
                return

    def send(self, cmd):
        """Esegue un comando SmartSDR traducendolo in TCI. Restituisce [evento, stato, messaggio] come FlexRadio.send."""
        ev = [threading.Event(), 0, ""]
        try:
            ev[1], ev[2] = self._exec(cmd)
        except Exception as e:
            ev[1], ev[2] = 1, str(e)
        ev[0].set()
        return ev

    def command(self, cmd, timeout=5.0):
        ev = self.send(cmd)
        return ev[1], ev[2]

    def _exec(self, cmd):
        tok = cmd.split()
        if not tok:
            return 0, ""
        if cmd.startswith("sub pan"):
            self.raw("dds:0;")
            self.raw("iq_samplerate;")
            return 0, ""
        if cmd.startswith("sub slice"):
            self.raw("vfo:0,0;")
            self.raw("modulation:0;")
            return 0, ""
        if tok[0] in ("client", "sub", "stream", "dax"):
            return 0, ""
        if cmd.startswith("slice tune"):
            idx, mhz = int(tok[2]), float(tok[3])
            self.raw(f"vfo:{idx},0,{int(round(mhz * 1e6))};")
            return 0, ""
        if cmd.startswith("slice set") and "mode=" in cmd:
            idx = int(tok[2])
            mode = cmd.split("mode=")[1].split()[0]
            f = self.slices.get(str(idx), {}).get("RF_frequency")
            m = self._tci_mode(mode, float(f) * 1e6 if f else None)
            if m is None:
                self.log(f"TCI: il server non ha un modo adatto a {mode}: lascio quello attuale")
                return 1, "modo non disponibile"
            self.raw(f"modulation:{idx},{m};")
            threading.Thread(target=self._ensure_mode, args=(idx, m), daemon=True).start()
            return 0, ""
        if cmd.startswith("display pan") and "center=" in cmd:
            hz = int(round(float(cmd.split("center=")[1].split()[0]) * 1e6))
            self._dds_event.clear()
            self.raw(f"dds:0,{hz};")
            self.raw("dds:0;")                       # alcuni server non confermano: si rilegge il valore
            t0 = time.time()
            while time.time() - t0 < 1.5:
                c = self.pans.get(PAN_ID, {}).get("center")
                if c and abs(float(c) * 1e6 - hz) < 1000.0:
                    return 0, ""
                time.sleep(0.05)
            return 1, "il server TCI non ha applicato il centro (dds)"
        if cmd.startswith("spot add"):
            kv = dict(p.split("=", 1) for p in tok[2:] if "=" in p)
            call = kv.get("callsign", "")
            hz = int(round(float(kv.get("rx_freq", "0")) * 1e6))
            text = kv.get("comment", "").replace("\x7f", " ").replace(",", " ").replace(";", " ")
            mode = kv.get("mode", "CW")
            with self._lock:
                self._spot_n += 1
                n = self._spot_n
                self._spots[n] = call
            self.raw(f"spot:{call},{mode},{hz},{SPOT_COLOR},{text};")
            return 0, str(n)
        if cmd.startswith("spot remove"):
            call = self._spots.pop(int(tok[2]), None)
            if call:
                self.raw(f"spot_delete:{call};")
            return 0, ""
        if cmd.startswith("spot clear"):
            self._spots.clear()
            self.raw("spot_clear;")
            return 0, ""
        return 0, ""


# --------------------------------------------------------------------------- flusso IQ
class TciIQReceiver:
    """Decodifica i messaggi binari TCI di tipo IQ e li passa al motore come complex64.
    Espone gli stessi contatori di IQReceiver, cosi' diagnostica e controllo di flusso restano uguali."""

    def __init__(self, radio, on_samples, rate=192000):
        self.radio, self.on_samples = radio, on_samples
        self.req_rate = int(rate)
        self.rate = None                 # frequenza di campionamento letta dall'intestazione
        self.fmt = "le"
        self.on_restart = None
        self.cc_lock = None
        self.stream_id = None
        self.port = 0
        self.warm_dropped = 0
        self.wrong_cc = 0
        self.pkts = 0
        self.lost = 0
        self.unmatched = 0
        self.seen = {}
        self.first = None
        self.tot = self.nz = self.bad = 0
        self.sumsq = 0.0
        self.maxabs = 0.0
        self.got = threading.Event()
        self._run = False

    def start(self):
        self._run = True
        self.radio.on_binary = self._on_binary
        self.radio.raw(f"iq_samplerate:{self.req_rate};")
        self.radio.raw("iq_start:0;")

    def stop(self):
        self._run = False
        self.radio.on_binary = None
        try:
            if self.radio.alive:
                self.radio.raw("iq_stop:0;")
        except Exception:
            pass

    def _on_binary(self, data):
        if not self._run or len(data) < HEADER:
            return
        h = struct.unpack("<16I", data[:HEADER])
        trx, rate, fmt, _codec, _crc, length, typ, chans = h[:8]
        if typ != 0:                                   # solo IQ (audio ecc. si ignorano)
            self.wrong_cc += 1
            return
        payload = data[HEADER:]
        chans = chans or 2
        if length and len(payload) >= length * 4:
            arr = np.frombuffer(payload, dtype="<f4", count=length)
        elif length and len(payload) >= length * 2:        # int16
            arr = np.frombuffer(payload, dtype="<i2", count=length).astype(np.float32) / 32768.0
        else:
            n = len(payload) // 4
            arr = np.frombuffer(payload[:n * 4], dtype="<f4")
        arr = arr[:len(arr) // 2 * 2]
        if arr.size == 0:
            return
        if self.rate != rate:
            if self.rate is not None and self.on_restart:
                self.on_restart()
            self.rate = int(rate)
        self.pkts += 1
        self.seen[trx] = self.seen.get(trx, 0) + 1
        with np.errstate(all="ignore"):
            fin = np.isfinite(arr)
        self.tot += arr.size
        self.nz += int(np.count_nonzero(arr))
        self.bad += int(arr.size - np.count_nonzero(fin))
        if fin.all():
            a64 = arr.astype(np.float64)
            self.sumsq += float(np.dot(a64, a64))
            self.maxabs = max(self.maxabs, float(np.abs(a64).max()))
        if self.first is None:
            self.first = dict(ptype=typ, cc=None, plen=len(payload), total=len(data), head=bytes(data[:32]).hex(),
                              be=[float(x) for x in arr[:6]], le=[float(x) for x in arr[:6]])
        self.got.set()
        self.on_samples(np.ascontiguousarray(arr, dtype=np.float32).view(np.complex64))
