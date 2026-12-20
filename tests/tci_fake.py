"""Server TCI simulato (WebSocket minimale) per provare il client senza AetherSDR."""
import base64
import hashlib
import socket
import struct
import threading
import time

import numpy as np


def _accept_key(key):
    return base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()


class FakeTciServer:
    def __init__(self, port, iq, rate=192000, center_hz=14_050_000, send_dds=True, apply_dds=True, vfo_hz=14_030_000,
                 modulations="AM,SAM,DSB,LSB,USB,CWL,CWU,NFM,DIGL,DIGU,SPEC,DRM"):
        self.iq, self.rate, self.center = iq, rate, center_hz
        self.send_dds, self.apply_dds = send_dds, apply_dds
        self.vfo, self.mod = vfo_hz, "USB"
        self.modulations = modulations
        self.cmds = []
        self.clients = 0
        self.streaming = False
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(1)
        threading.Thread(target=self._serve, daemon=True).start()

    # ---- framing
    def _send(self, op, data):
        n = len(data)
        head = bytes([0x80 | op])
        head += bytes([n]) if n < 126 else (bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n))
        with self.lock:
            self.c.sendall(head + data)

    def text(self, s):
        self._send(1, s.encode())

    def _recv_exact(self, n):
        while len(self.buf) < n:
            d = self.c.recv(65536)
            if not d:
                raise ConnectionError
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_frame(self):
        b0, b1 = self._recv_exact(2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._recv_exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4)
        data = self._recv_exact(n)
        data = (np.frombuffer(data, np.uint8) ^ np.resize(np.frombuffer(mask, np.uint8), n)).tobytes() if n else b""
        return b0 & 0x0F, data

    def _serve(self):
        self.c, _ = self.srv.accept()
        self.lock = threading.Lock()
        self.clients = 1
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self.buf += self.c.recv(4096)
        head, _, self.buf = self.buf.partition(b"\r\n\r\n")
        key = [l.split(b":", 1)[1].strip().decode() for l in head.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
        self.c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {_accept_key(key)}\r\n\r\n").encode())
        burst = (f"protocol:ExpertSDR3,2.0;device:FakeTCI;receive_only:false;trx_count:1;channels_count:2;"
                 f"vfo_limits:10000,60000000;if_limits:-96000,96000;modulations_list:{self.modulations};"
                 f"iq_samplerate:{self.rate};audio_samplerate:48000;vfo:0,0,{self.vfo};modulation:0,{self.mod};")
        if self.send_dds:
            burst += f"dds:0,{self.center};"
        self.text(burst + "ready;")
        try:
            while True:
                op, data = self._recv_frame()
                if op == 8:
                    return
                if op == 1:
                    for cmd in data.decode().split(";"):
                        if cmd.strip():
                            self.cmds.append(cmd.strip())
                            self._on_cmd(cmd.strip())
        except Exception:
            return

    def _on_cmd(self, cmd):
        name, _, args = cmd.partition(":")
        name, a = name.lower(), [x for x in args.split(",") if x]
        if name == "dds":
            if len(a) >= 2 and self.apply_dds:
                self.center = int(a[1])
                if self.send_dds:
                    self.text(f"dds:0,{self.center};")
            elif len(a) == 1 and self.send_dds:
                self.text(f"dds:0,{self.center};")
        elif name == "vfo":
            if len(a) >= 3:
                self.vfo = int(a[2])
                self.text(f"vfo:0,0,{self.vfo};")
                flip = getattr(self, "flip_mode", None)
                if flip:                                  # server che rimette il modo memorizzato della banda
                    def _flip():
                        self.mod = flip
                        self.text(f"modulation:0,{flip};")
                    threading.Timer(0.3, _flip).start()
            else:
                self.text(f"vfo:0,0,{self.vfo};")
        elif name == "modulation":
            if len(a) >= 2:
                self.mod = a[1]
            self.text(f"modulation:0,{self.mod};")
        elif name == "iq_samplerate":
            self.text(f"iq_samplerate:{self.rate};")
        elif name == "iq_start" and not self.streaming:
            self.streaming = True
            threading.Thread(target=self._stream, daemon=True).start()
        elif name == "iq_stop":
            self.streaming = False

    def _stream(self):
        n = 2048
        x = self.iq
        t0 = time.time()
        for k, i in enumerate(range(0, len(x) - n, n)):
            if not self.streaming:
                return
            fl = x[i:i + n].astype(np.complex64).view(np.float32)
            hdr = struct.pack("<16I", 0, self.rate, 3, 0, 0, len(fl), 0, 2, *([0] * 8))
            try:
                self._send(2, hdr + fl.tobytes())
            except Exception:
                return
            dt = t0 + (i + n) / self.rate / 2 - time.time()      # ~2x tempo reale
            if dt > 0:
                time.sleep(dt)
