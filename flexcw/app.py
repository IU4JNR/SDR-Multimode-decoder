"""Controller: collega radio -> motore DSP -> spot (radio, cluster telnet, GUI)."""
import threading
import time
from .bands import BAND_ORDER, all_ranges, describe_ranges, pan_center_for, band_of, active_plan, eff_plan
from .dxcc import Dxcc
from .flexapi import FlexRadio, IQReceiver
from .tci import TciRadio, TciIQReceiver, PAN_ID as TCI_PAN
from .dsp import SkimmerEngine
from .logbook import WorkedDB
from .spots import SpotManager, ClusterServer
from .wide import WideEngine

BANDS = {b: None for b in BAND_ORDER}      # elenco bande per la GUI


def _flex_mode(m):
    if m.startswith("RTTY"):
        return "RTTY"
    return m.replace(" ", "") if m else "CW"


def slice_mode_for_spot(m):
    """Modo dello slice SmartSDR adatto a uno spot (decodifichiamo dal flusso IQ, ma l'operatore vuole
    ascoltare il segnale nel modo giusto)."""
    m = (m or "").upper()
    if m.startswith("CW") or m == "NDB":
        return "CW"
    if m.startswith("RTTY") or m.startswith("AMTOR") or m.startswith("SITOR") or m.startswith("NAVTEX"):
        return "RTTY"
    if m.startswith(("PSK", "PACTOR", "PKT", "PACKET", "HF PACKET", "FT", "JT", "WSPR")):
        return "DIGU"
    return None


class Controller:
    def __init__(self, cfg, log, on_spot, dxcc=None, worked=None, master=None, on_remove=None):
        self.cfg, self.log, self.on_spot = cfg, log, on_spot
        self.on_remove = on_remove
        self._pan_logged = 0.0
        self._pan_hold = (0.0, 0.0)      # (centro richiesto, scadenza): ignora stati vecchi della radio
        self.last_freq = {}              # banda -> ultima frequenza sintonizzata (kHz)
        self.dxcc = dxcc if dxcc is not None else Dxcc()
        self.worked = worked if worked is not None else WorkedDB(path=None)
        self.range_note = ""
        self.ranges = []
        self.radio = self.rx = self.engine = self.cluster = None
        self.wide = None                 # WSPR e Packet HF (thread a parte)
        self.on_wide = None              # callback(dict) per le voci WSPR / Packet HF (impostata dalla GUI)
        self.pan_id = None
        self.stream_id = None
        self.spots = SpotManager(cfg, self._spot, self.dxcc, self.worked, self._touch, master, self._unspot)
        self.n_spots = 0
        self.warmup = 3.0

    @property
    def connected(self):
        return bool(self.radio and self.radio.alive)

    # ------------------------------------------------------------------
    def connect(self, ip):
        cfg, log = self.cfg, self.log
        self.disconnect()
        if getattr(cfg, "protocol", "smartsdr") == "tci":
            return self._connect_tci(ip)
        radio = FlexRadio(ip, log)
        radio.on_pan = self._on_pan
        radio.on_slice = self._on_slice
        radio.connect()
        self.radio = radio
        log(f"Connesso a {ip} (SmartSDR API v{radio.version})")
        radio.command("client program SDRMultimodeDecoder")
        radio.command("sub pan all")
        radio.command("sub slice all")
        self._wait_pans(3.0)
        if not radio.pans:
            log("Nessun panadapter: provo a crearne uno")
            try:
                radio.command("display panafall create x=800 y=400")
            except Exception as e:
                log(f"Creazione panadapter fallita: {e}")
            self._wait_pans(3.0)
        if not radio.pans:
            raise RuntimeError("Nessun panadapter disponibile: aprine uno in SmartSDR")
        pid = cfg.pan_id if cfg.pan_id in radio.pans else sorted(radio.pans)[0]
        self.pan_id = pid
        pan = radio.pans[pid]
        center = float(pan.get("center", "14.05")) * 1e6
        fs = int(cfg.rate)

        self.engine = SkimmerEngine(fs, center, cfg, self.spots.on_word)
        self.engine.on_info = self.log
        self._pan_logged = center
        self.update_ranges()
        self.engine.start()
        self.wide = WideEngine(fs, cfg, self._stream_tuning, lambda it: self.on_wide and self.on_wide(it), log)
        self.wide.start()
        threading.Thread(target=self._poll_pan, args=(radio,), daemon=True).start()
        rx = IQReceiver(self._on_iq, warmup=self.warmup, endian=cfg.iq_endian)
        rx.on_restart = lambda: self.engine and self.engine.flush()
        rx.start()
        self.rx = rx
        ch, port, lip = cfg.iq_channel, rx.port, radio.local_ip
        self._cmd("sub dax_iq all")
        self._cmd(f"client udpport {port}")
        sid, created = None, False
        for v in (f"stream create type=dax_iq daxiq_channel={ch} pan={pid} ip={lip} port={port}",
                  f"stream create type=dax_iq daxiq_channel={ch} ip={lip} port={port}",
                  f"stream create type=dax_iq daxiq_channel={ch}"):
            st, msg = self._cmd(v)
            if st != 0:
                continue
            created = True
            sid = self._parse_sid(msg) or self._wait_stream(ch, 2.5)
            break
        if not created:
            raise RuntimeError("Creazione stream DAX IQ rifiutata dalla radio (vedi log)")
        if sid is None:
            log("ID dello stream non comunicato dalla radio: accetto qualsiasi pacchetto IQ")
        self.stream_id = sid
        rx.stream_id = sid
        # associa il canale DAX IQ al panadapter e imposta la velocita' (kHz)
        self._cmd(f"display pan set {pid} daxiq_channel={ch}")
        ok = False
        if sid is not None:
            st, _ = self._cmd(f"stream set 0x{sid:X} daxiq_rate={fs // 1000}")
            ok = st == 0
        if not ok:
            self._cmd(f"dax iq set {ch} pan={pid} rate={fs}")
        sidtxt = f"0x{sid:X}" if sid is not None else "?"
        log(f"Stream DAX IQ {sidtxt}: pan {pid}, {fs} Hz, centro {center/1e6:.4f} MHz")
        threading.Timer(6.0, self._watchdog_iq).start()
        threading.Timer(15.0, self._watchdog_iq, args=(False,)).start()
        threading.Timer(20.0, self._watchdog_dsp).start()
        if cfg.telnet_port:
            try:
                self.cluster = ClusterServer(cfg.telnet_port, cfg.my_call, log)
                self.cluster.start()
            except OSError as e:
                log(f"Cluster telnet non avviato: {e}")

    def _connect_tci(self, ip):
        """Collegamento via TCI (WebSocket): AetherSDR, ExpertSDR, ecc. Comandi e flusso IQ passano dalla stessa connessione."""
        cfg, log = self.cfg, self.log
        radio = None
        ports = [cfg.tci_port] + [x for x in (50001, 40001) if x != cfg.tci_port]      # ExpertSDR3/AetherSDR: 50001, ExpertSDR2: 40001
        err = None
        for i, port in enumerate(ports):
            r = TciRadio(ip, log, port)
            r.on_pan = self._on_pan
            r.on_slice = self._on_slice
            try:
                r.connect(8.0 if i == 0 else 3.0)
                radio = r
                if port != cfg.tci_port:
                    log(f"TCI: il server risponde sulla porta {port} (non {cfg.tci_port}): la uso e la salvo nelle impostazioni.")
                    cfg.tci_port = port
                    cfg.save()
                break
            except ConnectionError as e:
                r.close()
                if err is None:
                    err = e
                if i == 0:
                    log(f"TCI: {e}")
        if radio is None:
            raise ConnectionError(f"{err} (provate anche le porte {', '.join(str(x) for x in ports[1:])}; "
                                  "ExpertSDR2 usa di solito la 40001, ExpertSDR3 e AetherSDR la 50001)")
        self.radio = radio
        log(f"Connesso a {ip}:{cfg.tci_port} ({radio.version})")
        self.pan_id = TCI_PAN
        center = float(radio.pans[TCI_PAN]["center"]) * 1e6
        req = cfg.rate if cfg.rate in (48000, 96000, 192000) else 192000
        rx = TciIQReceiver(radio, self._on_iq, rate=req)
        rx.on_restart = lambda: self.engine and self.engine.flush()
        self.rx = rx
        rx.start()
        if not rx.got.wait(8.0):
            raise RuntimeError("Il server TCI non invia il flusso IQ (iq_start): verifica che supporti IQ")
        fs = int(rx.rate)
        if fs != req:
            log(f"Il server TCI usa {fs} Hz invece di {req} Hz: uso {fs} Hz")
        if fs in (24000, 48000, 96000, 192000):
            cfg.rate = fs
        self.engine = SkimmerEngine(fs, center, cfg, self.spots.on_word)
        self.engine.on_info = log
        self._pan_logged = center
        self.update_ranges()
        self.engine.start()
        self.wide = WideEngine(fs, cfg, self._stream_tuning, lambda it: self.on_wide and self.on_wide(it), log)
        self.wide.start()
        threading.Thread(target=self._poll_pan, args=(radio,), daemon=True).start()
        log(f"Flusso IQ TCI: {fs} Hz, centro {center / 1e6:.4f} MHz")
        threading.Timer(6.0, self._watchdog_iq).start()
        threading.Timer(15.0, self._watchdog_iq, args=(False,)).start()
        threading.Timer(20.0, self._watchdog_dsp).start()
        if cfg.telnet_port:
            try:
                self.cluster = ClusterServer(cfg.telnet_port, cfg.my_call, log)
                self.cluster.start()
            except OSError as e:
                log(f"Cluster telnet non avviato: {e}")

    @staticmethod
    def _parse_sid(msg):
        try:
            return int(msg.strip().split()[0], 16) if msg and msg.strip() else None
        except ValueError:
            return None

    def _wait_stream(self, ch, timeout):
        """Se la risposta non contiene l'ID, lo ricava dal messaggio di stato dello stream."""
        t0 = time.time()
        while time.time() - t0 < timeout and self.radio:
            for sid, d in list(self.radio.streams.items()):
                if d.get("type") == "dax_iq" and d.get("daxiq_channel") == str(ch):
                    try:
                        return int(sid, 16)
                    except ValueError:
                        pass
            time.sleep(0.1)
        return None

    def _watchdog_iq(self, first=True):
        rx = self.rx
        if not rx or not self.connected:
            return
        if rx.pkts > 0:
            rms = (rx.sumsq / rx.tot) ** 0.5 if rx.tot else 0.0
            nzp = 100.0 * rx.nz / rx.tot if rx.tot else 0.0
            self.log(f"Diagnostica: flusso IQ: {rx.pkts} pacchetti ({rx.lost} persi), "
                     f"campioni non nulli {nzp:.1f}%, RMS {rms:.3g}, max {rx.maxabs:.3g}, "
                     f"non finiti {rx.bad}; scartati: {rx.warm_dropped} all'avvio, {rx.wrong_cc} di altro tipo; "
                     f"class 0x{(rx.cc_lock or 0):04X}; formato float {({'be': 'big-endian', 'le': 'little-endian'}).get(rx.fmt, 'non ancora deciso')}")
            f = rx.first
            if first and f:
                self.log(f"Diagnostica: primo pacchetto: tipo {f['ptype']}, class 0x{(f['cc'] or 0):04X}, "
                         f"{f['total']} byte (payload {f['plen']} = {f['plen'] // 8} campioni IQ)")
                self.log("Diagnostica: header " + f["head"])
                self.log("Diagnostica: primi valori big-endian " +
                         " ".join(f"{v:.3g}" for v in f["be"]))
                self.log("Diagnostica: primi valori little-endian " +
                         " ".join(f"{v:.3g}" for v in f["le"]))
        elif rx.unmatched:
            self.log(f"Diagnostica: arrivano pacchetti con ID stream diverso da quello atteso: "
                     f"{', '.join('0x%X' % k for k in rx.seen)}. Riconnetti per riprovare.")
        elif isinstance(self.radio, TciRadio):
            self.log("Diagnostica: NESSUN messaggio IQ ricevuto dal server TCI. Controlla che il server TCI sia attivo, "
                     "che supporti IQ (iq_start) e che la porta sia raggiungibile.")
        else:
            self.log("Diagnostica: NESSUN pacchetto IQ ricevuto. Controlla il firewall di "
                     "Windows (UDP in ingresso per SDRMultimodeDecoder.exe), che DAX IQ sia abilitato "
                     "e che PC e radio siano sulla stessa rete.")

    def _watchdog_dsp(self):
        eng = self.engine
        if not eng or not self.connected:
            return
        d = eng.debug()
        if d is None or d.get("peak_db") is None:
            self.log("Diagnostica: il motore non ha ancora elaborato campioni")
            return
        self.log(f"Diagnostica: blocchi elaborati {d['blocks']}, canali CW {d['channels']}, "
                 f"picco {d['peak_db']:.0f} dB sul rumore")

    def _cmd(self, cmd):
        try:
            st, msg = self.radio.command(cmd)
        except Exception as e:
            self.log(f"[{cmd}] -> {e}")
            return -1, ""
        self.log(f"[{cmd}] -> {st:08X} {msg}")
        return st, msg

    def _wait_pans(self, t):
        t0 = time.time()
        while not self.radio.pans and time.time() - t0 < t:
            time.sleep(0.1)

    def disconnect(self):
        if self.radio and self.radio.alive and self.stream_id:
            try:
                self.radio.command(f"stream remove 0x{self.stream_id:X}", timeout=2)
            except Exception:
                pass
        for o in (self.rx, self.engine, self.wide, self.cluster, self.radio):
            try:
                if o:
                    (o.close if o is self.radio else o.stop)()
            except Exception:
                pass
        self.radio = self.rx = self.engine = self.wide = self.cluster = None
        self.stream_id = None

    # ------------------------------------------------------------------
    def _on_iq(self, iq):
        if self.engine:
            self.engine.feed(iq)
        w = self.wide
        if w:
            w.feed(iq)

    def _on_pan(self, pid, d):
        if pid == self.pan_id and self.engine and "center" in d:
            try:
                c = float(d["center"]) * 1e6
            except ValueError:
                return
            hc, until = self._pan_hold
            if time.time() < until and abs(c - hc) > 1000.0:
                return              # stato precedente al cambio banda appena richiesto: lo ignora
            if abs(c - self._pan_logged) > 500.0:
                self._pan_logged = c
                self.log(f"Panadapter {pid}: centro {c / 1e6:.4f} MHz, larghezza {d.get('bandwidth', '?')} MHz")
            self.engine.center_pending = c
            self.update_ranges()

    def _poll_pan(self, radio):
        """Richiede periodicamente lo stato dei panadapter: cosi' il cambio banda fatto dalla radio
        (o da AetherSDR) viene seguito anche se la radio non invia l'aggiornamento spontaneamente."""
        last, still, stalled = -1, 0, False
        while self.radio is radio and radio.alive:
            time.sleep(2.0)
            try:
                radio.send("sub pan all")
                radio.send("sub slice all")            # stato degli slice aggiornato anche dopo i comandi di questo programma
            except Exception:
                return
            rx = self.rx
            if rx is not None:                       # il flusso IQ si e' fermato? (diagnosi: lo scrive nel Log)
                if rx.pkts == last:
                    still += 1
                    if still >= 2 and not stalled:
                        stalled = True
                        self.log(f"ATTENZIONE: nessun pacchetto IQ da {still * 2} s (totale {rx.pkts}): "
                                 f"controlla firewall/rete o ricrea il flusso con Disconnetti/Connetti")
                else:
                    if stalled:
                        self.log("Flusso IQ ripreso")
                    still, stalled = 0, False
                last = rx.pkts

    def _on_slice(self):
        if self.cfg.decode_mode == "slice":
            self.update_ranges()

    # --------------------------------------------------- finestre di decodifica
    def slice_freqs_hz(self):
        """Frequenze (Hz) degli slice sul nostro panadapter; se ce ne sono di attivi, solo quelli."""
        if not self.radio:
            return []
        act, allf = [], []
        for d in list(self.radio.slices.values()):
            if d.get("in_use") == "0" or "RF_frequency" not in d:
                continue
            if self.pan_id and d.get("pan") not in (None, self.pan_id):
                continue
            try:
                f = float(d["RF_frequency"]) * 1e6
            except ValueError:
                continue
            allf.append(f)
            if d.get("active") == "1":
                act.append(f)
        return act or allf

    def _active_slice(self):
        """(indice, dati) dello slice attivo (o del primo) sul nostro panadapter, oppure None."""
        if not self.radio:
            return None
        cands = [(i, d) for i, d in self.radio.slices.items()
                 if d.get("in_use") != "0" and "RF_frequency" in d and (not self.pan_id or d.get("pan") in (None, self.pan_id))]
        if not cands:
            return None
        cands.sort(key=lambda x: x[1].get("active") != "1")
        return cands[0]

    def _vfo_hz(self):
        a = self._active_slice()
        try:
            return float(a[1]["RF_frequency"]) * 1e6 if a else None
        except (KeyError, ValueError):
            return None

    def _stream_tuning(self):
        """(centro IQ, frequenza dello slice attivo) in Hz per i decoder WSPR / Packet HF."""
        eng = self.engine
        if not eng:
            return None, None
        return getattr(eng, "center_pending", eng.center), self._vfo_hz()

    def vfo_band_hz(self):
        """(f_basso, f_alto) in Hz del filtro dello slice attivo, o None."""
        a = self._active_slice()
        if not a:
            return None
        d = a[1]
        try:
            vfo = float(d["RF_frequency"]) * 1e6
            lo, hi = float(d.get("filter_lo", 0)), float(d.get("filter_hi", 0))
        except (KeyError, ValueError):
            return None
        if hi <= lo:
            return None
        return vfo + lo, vfo + hi

    def view_snapshot(self, esnap):
        return esnap, None

    def add_manual_channel(self, freq_hz):
        eng = self.engine
        return eng.add_manual(freq_hz) if eng else None

    def pin_channel(self, cid):
        eng = self.engine
        return eng.pin(cid) if eng else None

    def unpin_channel(self, cid):
        eng = self.engine
        if eng:
            eng.unpin(cid)

    def update_ranges(self):
        """Ricalcola le finestre di decodifica (sempre dentro il bandplan) e le applica al motore."""
        eng = self.engine
        if not eng:
            return
        center = getattr(eng, "center_pending", eng.center)
        cw, dig, note = all_ranges(self.cfg, center, eng.fs, self.slice_freqs_hz())
        ranges = sorted(cw + dig)
        key = (cw, dig)
        changed = key != getattr(self, "_rkey", None) or abs(center - eng.center) > 1.0
        self._rkey = key
        eng.center_pending = center
        eng.set_center(center, cw, dig)
        self.ranges, self.range_note = ranges, note
        if changed and not (not cw and not dig and center >= 30e6):      # da 30 MHz in su niente messaggio
            txt = "CW " + describe_ranges(cw)
            if dig:
                txt += " | RTTY/PSK " + describe_ranges(dig)
            self.log("Decodifica: " + txt + (f" ({note})" if note else ""))

    def apply_config(self):
        """Da chiamare dopo aver cambiato le impostazioni di bandplan/decodifica."""
        self.update_ranges()

    # ------------------------------------------------------------ azioni radio
    def go_band(self, name):
        plan = active_plan(self.cfg)
        if not self.connected or name not in plan:
            return
        center = pan_center_for(name, plan, self.cfg.rate)
        bw = self.cfg.rate / 1e6
        for kind in ("pan", "panafall"):
            st, _ = self._cmd(f"display {kind} set {self.pan_id} center={center / 1e6:.6f} bandwidth={bw:.6f}")
            if st == 0:
                self.cfg.wide_band = name if name in ("GEN HF", "LF/NDB", "MW") else ""
                # la radio ha accettato: segui subito il nuovo centro (lo stato successivo lo confermera' o correggera')
                self._pan_hold = (center, time.time() + 2.0)
                self._pan_logged = center
                if self.engine:
                    self.engine.center_pending = center
                    self.update_ranges()
                if self.cfg.band_moves_slice:
                    from .bands import EXTRA_PRESET
                    pre = EXTRA_PRESET.get(name)
                    if pre:                                                    # GEN HF -> 1503 kHz AM, LF/NDB -> 300 kHz USB
                        self.last_freq[name] = pre[0]
                    self._slice_to_band(name)
                    self._slice_mode(pre[1] if pre else "CW")                  # bande radioamatoriali -> CW
                    if name == "MW":                                           # onde medie: filtro AM 8 kHz
                        a = self._active_slice()
                        if a:
                            self._cmd(f"slice set {a[0]} filter_lo=-4000 filter_hi=4000")
                return

    def genhf_keep(self):
        """GEN HF da un'altra ricezione HF (es. DSC): slice e modo restano, cambia solo l'intervallo decodificato (0-30 MHz)."""
        if not self.connected:
            return False
        self.cfg.wide_band = "GEN HF"
        v = self.slice_freqs_hz()
        if v:
            self.last_freq["GEN HF"] = v[0] / 1000.0
        self.update_ranges()
        self.log("GEN HF: frequenza invariata, tutti i modi HF con riconoscimento automatico")
        return True

    def _slice_mode(self, mode):
        a = self._active_slice()
        if a:
            self._cmd(f"slice set {a[0]} mode={mode}")

    def _preset_hf(self, hz, mode, label):
        """Centra il panadapter sulla frequenza e porta lo slice attivo (hz, modo)."""
        if not self.connected:
            return False
        bw = self.cfg.rate / 1e6
        for kind in ("pan", "panafall"):
            st, _ = self._cmd(f"display {kind} set {self.pan_id} center={hz / 1e6:.6f} bandwidth={bw:.6f}")
            if st == 0:
                self._pan_hold = (float(hz), time.time() + 2.0)
                self._pan_logged = float(hz)
                if self.engine:
                    self.engine.center_pending = float(hz)
                    self.update_ranges()
                break
        a = self._active_slice()
        if a is None:
            self.log(f"{label}: nessuno slice da sintonizzare (apri uno slice in SmartSDR)")
            return False
        st, _ = self._cmd(f"slice tune {a[0]} {hz / 1e6:.6f}")
        if st == 0:
            a[1]["RF_frequency"] = f"{hz / 1e6:.6f}"
        self._cmd(f"slice set {a[0]} mode={mode}")
        self.log(f"{label}: slice {a[0]} su {hz / 1e6:.4f} MHz {mode}")
        return True

    def preset_wspr(self, dial_hz):
        """WSPR: pan e slice sul dial, USB; i segnali stanno 1400-1600 Hz sopra."""
        hz = int(dial_hz)
        self.cfg.wspr_dial = float(hz)
        self.cfg.wide_band = ""
        self.last_freq["WSPR"] = hz / 1000.0
        ok = self._preset_hf(hz, "USB", "WSPR")
        if ok:
            self.log("WSPR: la decodifica parte al minuto pari successivo")
        return ok

    def preset_hfdl(self, khz):
        """HFDL: slice sulla frequenza assegnata (USB); la portante HFDL sta 1440 Hz sopra, GEN HF."""
        self.cfg.hfdl_chans = ""
        self.cfg.wide_band = "GEN HF"
        self.last_freq["GEN HF"] = khz
        ok = self._preset_hf(int(round(khz * 1000.0)), "USB", f"HFDL {khz:g} kHz")
        if ok:
            self.log("HFDL: un canale alla volta; i frame (circa ogni 32 s) compaiono nella scheda dei decoder")
        return ok

    def preset_hfdl_multi(self, center_hz, chans):
        """HFDL a piu' canali: pan e slice al centro della finestra (USB); i canali dentro la banda IQ si decodificano insieme."""
        self.cfg.hfdl_chans = ",".join(f"{k:g}" for k in chans)
        self.cfg.wide_band = "GEN HF"
        self.last_freq["GEN HF"] = center_hz / 1000.0
        ok = self._preset_hf(int(center_hz), "USB", f"HFDL {len(chans)} canali")
        if ok:
            self.log(f"HFDL: {len(chans)} canali ({chans[0]:g}-{chans[-1]:g} kHz) con la banda IQ di {self.cfg.rate / 1e3:g} kHz; "
                     f"quelli fuori banda vengono saltati (compare un avviso nel Log)")
        return ok

    def preset_navtex(self, khz):
        """NAVTEX / SITOR-B: GEN HF (nessun limite di bandplan), slice in USB sul dial = frequenza assegnata - 1,7 kHz
        (con il centro IQ sulla frequenza assegnata i toni cadrebbero sullo spike centrale)."""
        from .dsc import DSC_DIAL_OFFSET_KHZ
        dial = khz - DSC_DIAL_OFFSET_KHZ
        self.cfg.wide_band = "GEN HF"
        self.last_freq["GEN HF"] = dial
        return self._preset_hf(int(round(dial * 1000.0)), "USB", f"NAVTEX {khz:g} kHz (dial {dial:g} kHz)")

    def preset_timesig(self, name):
        """DCF77 (77,5 kHz) / MSF (60 kHz): pan e slice sulla portante, AM. La decodifica usa il flusso IQ, non l'audio."""
        from .timesig import STATIONS
        khz = STATIONS[name]
        self.cfg.wide_band = "LF/NDB"
        self.last_freq["LF/NDB"] = khz
        return self._preset_hf(int(round(khz * 1000.0)), "AM", f"{name} {khz:g} kHz")

    def preset_dsc(self, khz):
        """DSC (GMDSS) MF/HF: GEN HF, USB sul dial = frequenza assegnata - 1,7 kHz (toni a 1615/1785 Hz)."""
        from .dsc import DSC_DIAL_OFFSET_KHZ
        dial = khz - DSC_DIAL_OFFSET_KHZ
        self.cfg.wide_band = "GEN HF"
        self.last_freq["GEN HF"] = dial
        return self._preset_hf(int(round(dial * 1000.0)), "USB", f"DSC {khz:g} kHz")

    def _slice_to_band(self, name):
        """Cambiando banda sposta anche lo slice attivo: ultima frequenza usata su quella banda,
        altrimenti l'inizio della banda (+10 kHz, dentro il bandplan)."""
        lo, hi = active_plan(self.cfg)[name]
        f = self.last_freq.get(name) or min(lo + 10.0, 0.5 * (lo + hi))
        if self.radio and any(d.get("in_use") != "0" for d in list(self.radio.slices.values())):
            self.tune(f)
        else:
            self.log("Cambio banda: nessuno slice da spostare")

    def tune(self, freq_khz, mode=None, force=False):
        """Sintonizza uno slice sulla frequenza (kHz), solo se dentro il bandplan (force=True: sempre, come la frequenza digitata).
        Con mode (modo di uno spot) imposta anche il modo dello slice."""
        from .bands import in_plan
        if not self.connected:
            return False
        if not force and not (in_plan(freq_khz, eff_plan(self.cfg, self.cfg.bandplan))
                or in_plan(freq_khz, eff_plan(self.cfg, self.cfg.bandplan_dig))):
            self.log(f"Sintonia rifiutata: {freq_khz:.1f} kHz e' fuori dal bandplan")
            return False
        cands = [(i, d) for i, d in self.radio.slices.items()
                 if d.get("in_use") != "0" and (not self.pan_id or d.get("pan") in (None, self.pan_id))]
        if not cands:
            self.log("Nessuno slice disponibile da sintonizzare: apri uno slice in AetherSDR/SmartSDR")
            return False
        cands.sort(key=lambda x: x[1].get("active") != "1")      # prima lo slice attivo
        idx = cands[0][0]
        b = band_of(freq_khz, eff_plan(self.cfg, self.cfg.bandplan)) or band_of(freq_khz, eff_plan(self.cfg, self.cfg.bandplan_dig))
        if b:
            self.last_freq[b] = freq_khz
        st, _ = self._cmd(f"slice tune {idx} {freq_khz / 1000.0:.6f}")
        if st == 0:
            # il cursore segue subito la nuova frequenza, senza aspettare lo status dalla radio (che per i comandi
            # inviati da questo programma puo' non arrivare)
            self.radio.slices.setdefault(idx, {})["RF_frequency"] = f"{freq_khz / 1000.0:.6f}"
            fm = slice_mode_for_spot(mode)
            if fm:
                self._cmd(f"slice set {idx} mode={fm}")
                self.radio.slices[idx]["mode"] = fm
            self._on_slice()
            try:
                self.radio.send("sub slice all")        # chiede alla radio di rimandare lo stato degli slice
            except Exception:
                pass
        return st == 0

    def _spot(self, sp):
        self.n_spots += 1
        self.on_spot(sp)
        if self.cluster:
            self.cluster.broadcast(sp)
        self._radio_spot(sp)

    def clear_spots(self):
        """Cancella tutti gli spot e azzera timer e memoria anti-duplicati (anche sulla radio)."""
        self.spots.seen.clear()
        eng = self.engine
        if eng:
            with eng.lock:
                for ch in eng.channels.values():
                    ch.votes = {}
                    ch.call = ""
                    ch.ctx_calls = set()
        if self.connected:
            try:
                self.radio.send("spot clear")
            except Exception as e:
                self.log(f"Cancellazione spot sulla radio fallita: {e}")

    def _unspot(self, sp, winner):
        """Un call simile e piu' ripetuto ha vinto: ritira lo spot da elenco, cluster e radio."""
        self.log(f"Verifica call: {sp['call']} scartato, consolidato {winner}")
        if self.on_remove:
            self.on_remove(sp)
        ev = sp.get("_ev")
        if ev and self.connected and ev[0].is_set() and ev[1] == 0 and str(ev[2]).strip().isdigit():
            try:
                self.radio.send(f"spot remove {int(str(ev[2]).strip())}")
            except Exception:
                pass

    def _touch(self, sp):
        """Nominativo gia' spottato ricevuto di nuovo: rinnova lo spot sulla radio (al massimo ogni 60 s)."""
        now = sp["heard"]
        if now - sp.get("_sent", 0) >= 60:
            self._radio_spot(sp)

    def _radio_spot(self, sp):
        if self.cfg.spot_to_radio and self.connected:
            sp["_sent"] = sp["heard"]
            f = lambda s: s.replace(" ", "\x7f")
            life = self.cfg.spot_max_age * 60 if self.cfg.spot_max_age > 0 else self.cfg.spot_lifetime
            try:
                sp["_ev"] = self.radio.send(
                    f"spot add rx_freq={sp['freq_khz']/1000:.6f} callsign={sp['call']} mode={_flex_mode(sp.get('mode', 'CW'))} "
                    f"source=SDRMultimodeDecoder spotter_callsign={f(self.cfg.my_call)} "
                    f"comment={f('%d dB %d %s' % (sp['snr'], sp['wpm'], 'WPM' if sp.get('mode', 'CW') in ('CW', 'NDB') else 'Bd'))} "
                    f"timestamp={int(sp['heard'])} lifetime_seconds={life}")
            except Exception as e:
                self.log(f"Invio spot fallito: {e}")

    def stats(self):
        r = self.rx
        return dict(pkts=r.pkts if r else 0, lost=r.lost if r else 0, spots=self.n_spots)
