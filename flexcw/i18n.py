"""Lingua dell'interfaccia (italiano / inglese).

La lingua si sceglie nell'installer (file lang.txt accanto all'exe) oppure dal menu Lingua / Language.
Il testo e' scritto in italiano nel codice: con la lingua inglese ogni etichetta (menu, pulsanti, schede,
intestazioni, impostazioni, suggerimenti) viene tradotta quando il widget la riceve, tramite questa tabella.
Le frasi non presenti restano in italiano (es. alcuni messaggi del Log)."""
import os
import sys

EN = {
    "Regione": "Region", "Tutte": "All", "Registra 20 s e invia rapporto": "Record 20 s and send report", "A:": "To:",
    "Stazioni FM con RDS decodificato": "FM stations with decoded RDS", "Stacca": "Detach", "Aggancia": "Attach",
    "Auto (dalle misure)": "Auto (from measurements)", "Nome (PS)": "Name (PS)", "Tipo": "Type", "Stazione": "Station",
    "Dest.": "Target", "Lng": "Lang", "MW": "MW", "FM": "FM", "Soglia": "Threshold",
    "Nessuna stazione riconosciuta sotto il cursore": "No station recognised under the cursor",
    "Stacca la scheda in una finestra": "Detach tab into a window", "Stacca tutto l'Output in una finestra": "Detach the whole Output into a window",
    "Apri finestra di decodifica": "Open decoding window", "Invia a Maritime decoder": "Send to Maritime decoder", "Riquadro": "Box", "libero": "free",
    "HFDL: scegli il canale con il menu HFDL della barra. Packet HF 300 baud (sintonizza lo slice, es. 14.103 MHz): testo nella scheda Maritime decoder.": "HFDL: pick the channel with the HFDL menu in the bar. HF Packet 300 baud (tune the slice, e.g. 14.103 MHz): text in the Maritime decoder tab.",
    "Pulsanti ACARS, VDL2 e HFDL: portano SDRconnect sulla frequenza e sul modo giusti. Sintonizza il cursore sul canale da decodificare. Packet e RDS: scheda V/UHF decoder.": "ACARS, VDL2 and HFDL buttons: take SDRconnect to the right frequency and mode. Tune the cursor on the channel to decode. Packet and RDS: V/UHF decoder tab.",
    "I 4 segnali piu' forti decodificati in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF: un riquadro per segnale.": "The 4 strongest signals decoded in NAVTEX, DSC, PACTOR, SITOR/AMTOR and Packet HF: one box per signal.",
    "— in attesa di un segnale": "— waiting for a signal",
    "Packet AX.25 (V/U/SHF) e RDS (Wide FM): usa i pulsanti Packet/RDS della barra (SDRconnect).": "Packet AX.25 (V/U/SHF) and RDS (Wide FM): use the Packet/RDS buttons in the bar (SDRconnect).",
    "Segnale": "Signal", "Nessun segnale": "No signal", "Portante stretta (CW / PSK / tono)": "Narrow carrier (CW / PSK / tone)",
    "Dati a banda stretta (PACTOR / AMTOR / altri)": "Narrow data (PACTOR / AMTOR / other)",
    "Dati a banda media (ALE / altri)": "Medium-band data (ALE / other)", "HFDL (probabile)": "HFDL (probable)",
    "SSB (voce) o dati a larga banda": "SSB (voice) or wideband data", "AM (portante + bande laterali)": "AM (carrier + sidebands)",
    "Banda larga (AM / broadcast / altro)": "Wide band (AM / broadcast / other)", "Larga banda (altro)": "Very wide band (other)",
    "oscilloscopio RTTY: in attesa dei toni": "RTTY scope: waiting for tones",
    "Tutti insieme": "All together", "Registra 60 s del segnale HFDL (diagnosi)…": "Record 60 s of the HFDL signal (diagnostics)…", "Collegati alla radio e scegli un canale HFDL prima di registrare.": "Connect to the radio and pick an HFDL channel before recording.", "Ham Band": "Ham Band", "Report bug": "Report bug", "Palette": "Palette", "Solo": "Only", "canali": "channels",
    "Aiuto": "Help", "Impostazioni": "Settings", "Impostazioni…": "Settings…", "Connetti": "Connect",
    "Disconnetti": "Disconnect", "Cerca": "Search", "Radio": "Radio", "Banda": "Band", "Modi": "Modes",
    "Decodifica": "Decoding", "Filtro": "Filter", "Aspetto": "Appearance", "Marittimo": "Maritime",
    "Canali attivi": "Active channels", "Spot DX": "DX spots", "Spot RBN": "RBN spots", "Log": "Log",
    "PACKET HF": "HF PACKET", "PACKET HF/HFDL": "HF PACKET/HFDL", "ACARS/VDL2/Packet/RDS": "Aeronautical", "Aeronautical": "Aeronautical", "Maritime decoder": "Maritime decoder", "V/UHF decoder": "V/UHF decoder", "ACARS/RDS/PACKET/HFDL": "ACARS/RDS/PACKET/HFDL", "Waterfall": "Waterfall", "Panadapter": "Panadapter", "Output": "Output",
    "Non connesso": "Not connected", "Disconnesso": "Disconnected", "Connessione…": "Connecting…",
    "Non connesso: premi Connetti": "Not connected: press Connect",
    "Importa log ADIF…": "Import ADIF log…", "Esporta ADIF": "Export ADIF", "Esporta CSV": "Export CSV",
    "Log ADIF": "ADIF log", "Azzera Paesi lavorati": "Reset worked countries",
    "Azzerare i Paesi lavorati importati?": "Reset the imported worked countries?",
    "Solo nuovi": "New only", "Solo CQ/TEST/QRZ": "CQ/TEST/QRZ only", "Filtri spot": "Spot filters",
    "Qualità ≥": "Quality ≥", "SNR ≥": "SNR ≥", "Qualità": "Quality", "Tutti": "All", "Tutte": "All",
    "Auto": "Auto", "AFC": "AFC", "Cancella": "Clear", "Pulisci": "Clear",
    "Chiudi": "Close", "Salva": "Save", "Annulla": "Cancel", "Predefiniti": "Defaults",
    "Sintonizza": "Tune", "In primo piano": "Always on top", "Copia nominativo": "Copy callsign",
    "Finestra di decodifica": "Decoder window", "Aspetto finestre di decodifica": "Decoder window appearance",
    "Carattere": "Font", "Dimensione": "Size", "Colore del testo": "Text colour", "Colore dello sfondo": "Background colour",
    "Ripristina predefiniti": "Restore defaults", "Ripristina le colonne": "Restore columns",
    "Etichetta a sinistra": "Label left", "Etichetta al centro": "Label centre", "Etichetta a destra": "Label right",
    "Buy me a coffee": "Buy me a coffee", "Generale": "General", "DXCC e log": "DXCC and log",
    "Bandplan e decodifica": "Bandplan and decoding", "RTTY / PSK": "RTTY / PSK", "Modi digitali": "Digital modes",
    "Marcatori sullo spettro": "Markers on the spectrum", "Mostra spot RBN": "Show RBN spots",
    "RBN spento": "RBN off", "RBN disattivato": "RBN off",
    "Nominativo (spotter)": "Callsign (spotter)", "Soglia di rilevamento (dB)": "Detection threshold (dB)",
    "Il tuo locatore (Maidenhead)": "Your locator (Maidenhead)", "Correzione livello (dB)": "Level correction (dB)",
    "Sample rate DAX IQ (Hz)": "DAX IQ sample rate (Hz)", "Canale DAX IQ": "DAX IQ channel",
    "Ordine byte dei float IQ": "IQ float byte order", "Porta cluster telnet": "Telnet cluster port",
    "Invia gli spot al panadapter della radio": "Send spots to the radio panadapter",
    "Cambiando banda sposta anche lo slice attivo (CW; GEN HF 1503 kHz AM; LF/NDB 300 kHz USB)": "Changing band also moves the active slice (CW; GEN HF 1503 kHz AM; LF/NDB 300 kHz USB)",
    "Inverti I/Q (se i segnali sono specchiati)": "Swap I/Q (if signals are mirrored)",
    "Rate, canale, endian e porta valgono alla prossima connessione.": "Rate, channel, endian and port apply at the next connection.",
    "Durata massima spot (min, 0 = illimitata)": "Maximum spot age (min, 0 = unlimited)",
    "Finestra anti-duplicati (minuti)": "Duplicate window (minutes)", "Spostamento minimo per ripetere (Hz)": "Minimum shift to repeat (Hz)",
    "SNR minimo (dB)": "Minimum SNR (dB)", "Qualita' minima decodifica (0-1)": "Minimum decoding quality (0-1)",
    "Conferme del nominativo": "Callsign confirmations", "Richiedi CQ / DE / TEST / QRZ prima del nominativo": "Require CQ / DE / TEST / QRZ before the callsign",
    "Verifica i call con il master (preferisce i call noti)": "Check calls against the master (prefer known calls)",
    "Correggi con il master i call a distanza 1": "Correct calls at distance 1 using the master",
    "Spotta solo call presenti nel master": "Spot only calls present in the master",
    "Scarta nominativi con prefisso sconosciuto (con cty.dat completo)": "Discard callsigns with unknown prefix (with full cty.dat)",
    "Separa le parole CW incollate (CQDX -> CQ DX) con vocabolari EN/IT/radioamatori": "Split glued CW words (CQDX -> CQ DX) using EN/IT/ham vocabularies",
    "Avviso sonoro per un nuovo Paese": "Beep for a new country",
    "Carica cty.dat da file…": "Load cty.dat from file…", "Scarica cty.dat": "Download cty.dat",
    "Carica master da file…": "Load master from file…", "Scarica master (DTA/SCP)": "Download master (DTA/SCP)",
    "MASTER.DTA / MASTER.SCP": "MASTER.DTA / MASTER.SCP", "Scarico cty.dat…": "Downloading cty.dat…",
    "Scarico il database master…": "Downloading the master database…",
    "Ripristina bandplan predefinito": "Restore default bandplan", "Cosa decodificare": "What to decode",
    "Tutto il bandplan della banda (limiti qui sotto)": "Whole band plan of the band (limits below)",
    "Solo il segmento scelto per ogni banda (colonne 'Decodifica')": "Only the segment chosen for each band ('Decoding' columns)",
    "Solo intorno agli slice aperti nella radio": "Only around the slices open on the radio",
    "Ampiezza intorno allo slice (± kHz)": "Width around the slice (± kHz)", "Ampiezza slice": "Slice width",
    "Bandplan digitale (kHz): RTTY/PSK non vengono mai decodificati fuori da questi limiti": "Digital bandplan (kHz): RTTY/PSK are never decoded outside these limits",
    "Bandplan da": "Bandplan from", "Decodifica da": "Decode from", "a (kHz)": "to (kHz)",
    "RTTY inverti (mark/space)": "RTTY reverse (mark/space)", "RTTY inverti (scambia mark e space)": "RTTY reverse (swap mark and space)",
    "Baud RTTY": "RTTY baud", "RTTY baud: automatico": "RTTY baud: automatic",
    "Riconoscimento automatico del modo": "Automatic mode recognition",
    "Riconoscimento automatico del modo (prova tutti i modi)": "Automatic mode recognition (tries all modes)",
    "PACTOR (livello I, 100 e 200 baud)": "PACTOR (level I, 100 and 200 baud)", "AMTOR / SITOR (FEC e ARQ)": "AMTOR / SITOR (FEC and ARQ)",
    "AMTOR / SITOR / NAVTEX": "AMTOR / SITOR / NAVTEX",
    "Packet HF 300 baud (AFSK 1600/1800 Hz, USB sullo slice)": "HF Packet 300 baud (AFSK 1600/1800 Hz, USB on the slice)",
    "Packet AX.25 a 300 baud (AFSK 1600/1800 Hz, USB): sintonizza lo slice sulla frequenza, es. 14.103 MHz. HFDL: scegli il canale con il menu HFDL della barra.": "AX.25 packet at 300 baud (AFSK 1600/1800 Hz, USB): tune the slice to the frequency, e.g. 14.103 MHz. HFDL: choose the channel with the HFDL menu in the bar.",
    "HFDL (usa il menu HFDL della barra)": "HFDL (use the HFDL menu in the bar)",
    "HFDL (ACARS in HF, uno o più canali: usa il menu HFDL della barra)": "HFDL (ACARS on HF, one or more channels: use the HFDL menu in the bar)",
    "WSPR (usa il menu WSPR della barra)": "WSPR (use the WSPR menu in the bar)",
    "Scegli banda": "Choose band", "Scegli frequenza": "Choose frequency",
    "DCF77 (usa il pulsante DCF77 della barra)": "DCF77 (use the DCF77 button in the bar)", "MSF (usa il pulsante MSF della barra)": "MSF (use the MSF button in the bar)",
    "DCF77 (77,5 kHz, segnale orario: usa il pulsante DCF77 della barra)": "DCF77 (77.5 kHz time signal: use the DCF77 button in the bar)",
    "MSF (60 kHz, segnale orario: usa il pulsante MSF della barra)": "MSF (60 kHz time signal: use the MSF button in the bar)",
    "Scegli canale": "Choose channel", "Time Signals": "Time Signals",
    "Scegli la banda con il menu WSPR nella barra: il ricevitore va sul dial in USB.": "Choose the band with the WSPR menu in the bar: the receiver goes to the dial in USB.",
    "Nominativo": "Callsign", "Paese": "Country", "Dir °": "Dir °", "Modo": "Mode", "Stato": "Status", "Età": "Age",
    "Tipo": "Type", "Contenuto": "Content", "ID / Reg.": "ID / Reg.", "Testo decodificato": "Decoded text",
    "Da (skimmer)": "From (skimmer)", "Spottato": "Spotted", "Direzione": "Direction", "Locatore": "Locator",
    "Lo spotta (continente dello skimmer):": "Spotted by (skimmer continent):", "Viene spottato (continente del segnale):": "Is spotted (signal continent):",
    "■ chiamante": "■ caller", "■ corrispondente": "■ correspondent",
    "Ricerca radio in rete (3 s)…": "Searching for radios on the network (3 s)…",
    "Nessuna radio trovata (inserisci l'IP a mano)": "No radio found (type the IP by hand)",
    "Inserisci l'IP della radio o premi Cerca.": "Enter the radio IP or press Search.",
    "Scegli il collegamento alla radio": "Choose how to connect to the radio",
    "Come ti colleghi alla radio? Puoi cambiarlo in ogni momento dal menu accanto a Radio.": "How do you connect to the radio? You can change it at any time from the menu next to Radio.",
    "SmartSDR (Windows): collegamento diretto alla radio con l'API SmartSDR e il flusso DAX IQ. Serve l'indirizzo IP della radio.": "SmartSDR (Windows): direct connection to the radio with the SmartSDR API and the DAX IQ stream. The radio IP address is required.",
    "AetherSDR (Linux, macOS, Windows): collegamento diretto alla radio con l'API SmartSDR mentre AetherSDR resta il programma che controlla la radio (Multi-Flex). Serve l'indirizzo IP della radio e un panadapter aperto in AetherSDR.": "AetherSDR (Linux, macOS, Windows): direct connection to the radio with the SmartSDR API while AetherSDR stays the program that controls the radio (Multi-Flex). The radio IP address and a panadapter open in AetherSDR are required.",
    "TCI: collegamento al server TCI di AetherSDR o di un altro programma (ExpertSDR, ...). Comandi e IQ passano dalla stessa connessione WebSocket. Serve l'indirizzo del computer e la porta (di solito 50001); il server TCI va attivato nel programma.": "TCI: connection to the TCI server of AetherSDR or another program (ExpertSDR, ...). Commands and IQ use the same WebSocket connection. The computer address and the port (usually 50001) are required; the TCI server must be enabled in that program.",
    "Non chiedermelo più all'avvio": "Do not ask me again at startup",
    "TCI: inserisci l'indirizzo del computer con AetherSDR/ExpertSDR (127.0.0.1 se e' questo) e la porta del server TCI (50001 per AetherSDR e ExpertSDR3, 40001 per ExpertSDR2); nel programma del server il TCI va attivato.": "TCI: enter the address of the computer running AetherSDR/ExpertSDR (127.0.0.1 if it is this one) and the TCI server port (50001 for AetherSDR and ExpertSDR3, 40001 for ExpertSDR2); TCI must be enabled in the server program.",
    "Nessuno spot da esportare (controlla i filtri).": "No spots to export (check the filters).",
    "Mostra/nasconde panadapter e waterfall.": "Show/hide panadapter and waterfall.",
    "Tasto destro: apre la finestra di decodifica del segnale sotto il cursore.": "Right click: opens the decoder window for the signal under the cursor.",
    "Zoom ×": "Zoom ×", "Spot cancellati, timer azzerati": "Spots cleared, timers reset",
    "dBFS del panadapter + correzione = dBm mostrati": "panadapter dBFS + correction = dBm shown",
    "per la direzione (Dir °) in Spot DX, es. JN55": "for the bearing (Dir °) in Spot DX, e.g. JN55",
    "0 = disattivato": "0 = disabled", "quante volte va decodificato": "how many times it must be decoded",
    "Finestra di decodifica: non disponibile a questa frequenza": "Decoder window: not available at this frequency",
    "Il bandplan e' il limite massimo: nessuna modalita' decodifica fuori da esso.": "The bandplan is the maximum limit: no mode decodes outside it.",
}
PREFIX = {"Connesso · pacchetti ": "Connected · packets ", "Esportati ": "Exported ", "Trovate ": "Found ",
          "Log importato: ": "Log imported: ", "Master caricato: ": "Master loaded: ", "cty.dat caricato: ": "cty.dat loaded: ",
          "cty.dat scaricato: ": "cty.dat downloaded: ", "Guida - ": "Help - "}
_lang = "it"


def get_lang():
    return _lang


def read_install_lang():
    """Lingua scelta nell'installer: file lang.txt accanto all'exe ('it' o 'en')."""
    for d in {os.path.dirname(os.path.abspath(sys.argv[0])), os.path.dirname(os.path.abspath(sys.executable)),
              os.path.dirname(os.path.dirname(os.path.abspath(__file__)))}:
        try:
            with open(os.path.join(d, "lang.txt"), encoding="utf-8-sig") as f:
                v = f.read().strip().lower()[:2]
            if v in ("it", "en"):
                return v
        except OSError:
            continue
    return ""


def tr(s):
    if _lang != "en" or not isinstance(s, str):
        return s
    t = EN.get(s)
    if t is not None:
        return t
    for k, v in PREFIX.items():
        if s.startswith(k):
            return v + s[len(k):]
    st = s.strip()
    if st != s and st in EN:
        return s.replace(st, EN[st])
    return s


def install(lang):
    """Attiva la lingua: va chiamata prima di creare l'interfaccia."""
    global _lang
    _lang = lang if lang in ("it", "en") else "it"
    if _lang != "en" or getattr(install, "done", False):
        return
    install.done = True
    import tkinter
    from tkinter import ttk, messagebox
    orig_opts = tkinter.Misc._options

    def _options(self, cnf, kw=None):
        if kw:
            kw = {k: (tr(v) if k in ("text", "label") else v) for k, v in kw.items()}
        if cnf:
            cnf = {k: (tr(v) if k in ("text", "label") else v) for k, v in cnf.items()} if isinstance(cnf, dict) else cnf
        return orig_opts(self, cnf, kw)

    tkinter.Misc._options = _options
    orig_fmt = ttk._format_optdict

    def _fmt(optdict, script=False, ignore=None):
        optdict = {k: (tr(v) if k in ("text", "label") else v) for k, v in optdict.items()}
        return orig_fmt(optdict, script, ignore)

    ttk._format_optdict = _fmt
    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askquestion"):
        fn = getattr(messagebox, name, None)
        if fn:
            def mk(f):
                def w(title=None, message=None, **kw):
                    return f(tr(title), tr(message), **kw)
                return w
            setattr(messagebox, name, mk(fn))
