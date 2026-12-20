# Note di sviluppo - SDR Multimode Decoder

Derivato da SDRConnect MM Decoder 1.9.2 (IU4JNR/MMSKM): stessi motori (`dsp.py`, `wide.py`, `wspr.py`, `packet.py`, `helpwin.py`, ...) ma
con il controller Flex (`flexcw/app.py`, `flexapi.py`, `vita.py`) al posto del client WebSocket SDRconnect.

## Architettura
- `flexapi.FlexRadio`: canale comandi TCP 4992 (`sub pan/slice all`, `stream create type=dax_iq`, `display pan set`, `slice tune/set`, `spot add`).
- `flexapi.IQReceiver` + `vita.py`: pacchetti VITA-49 UDP -> IQ complesso (big/little endian automatico).
- `app.Controller`: `SkimmerEngine` (CW/RTTY/PSK/AMTOR/PACTOR) e `WideEngine` (WSPR, Packet HF) alimentati dallo stesso flusso IQ.
- Preset: `go_band` (pan + slice, CW; GEN HF -> USB), `preset_wspr`, `preset_navtex` (pan e slice sulla frequenza, USB).
- Nessun decoder VHF: la Flex riceve solo HF + 6 m e il DAX IQ e' limitato a 192 kHz.

## Test (da lanciare da una cartella diversa, `PYTHONPATH=<repo>`)
`test_dsp`, `test_digital`, `test_api` (radio SmartSDR simulata), `test_features`, `test_rbn`, `test_bands_wide`, `test_wide`, `test_afc`,
`test_qrn`, `test_master_similar`, `test_spur`, `test_wspr`, `test_hfpacket`, `test_navtex`; GUI: `xvfb-run python tests/gui_smoke_flex.py`.
Tutto e' sintetico: serve la verifica su una radio reale.

## Guida e manuali
HTML in `docs/` -> `python tools/make_help.py` rigenera `flexcw/helpdata.py` e `helpdata_en.py`; i PDF si generano con Chrome headless.

## Versioni
X.Y = release maggiore, X.Y.n = piccole modifiche. 1.0 = prima versione.

## Da fare per la 1.11
- HFDL multicanale: tolto il messaggio fuorviante "0 canali in ascolto contemporaneo; N fuori dalla banda IQ" che precede la ricentratura del pan (resta solo il messaggio finale con N canali).
- HFDL multicanale: ridurre gli scarti di blocchi IQ sotto carico (log 1.10: 3 scartati alle 15:39:52, 258 in 30 s alle 15:42:52, con 3 frame FCS errato). Idee: coda IQ piu' ampia di 60, meno lavoro grafico (mappa, tabella) mentre la coda e' piena.
- Confermato su segnale reale (SmartSDR 192 kS/s, 1.10): HFDL multicanale a 300/600 bit/s, 0 FCS errati senza scarti. QPSK 1200 e 8PSK 1800 ancora mai visti su segnale reale.

## 1.10
- NAVTEX attiva RTTY + AMTOR con riconoscimento automatico; mappa HFDL solo con HFDL; scheda "Decodifiche"; scheda Spot RBN nascosta (rbn_enabled sempre False).
- Anti-fantasma AMTOR/NAVTEX in `dsp.py` (`_periodic`, `_ghost`): testo periodico o poche lettere plausibili -> canale scartato e ±6 bin ignorati 60 s; l'annuncio "Riconosciuto" solo dopo 8 caratteri.
- DSC MF/HF (`flexcw/dsc.py`): simbolo 10 bit (7 info LSB first + n. di zeri MSB first), fasatura DX125/RX111..104, diversita' RX = DX+5 posizioni, formato x2, EOS x3, ECC = XOR da formato (una volta) a EOS. Tono basso = Y = 1. Dial USB = frequenza assegnata - 1,7 kHz. Solo segnali sintetici (`encode_call`). `mode_dsc` e' esplicito, non fa parte del riconoscimento automatico.

## 1.9
hfdl.HfdlChannelizer (overlap-save, NC=1024/OC=256, taper a coseno rialzato 2,3-4,3 kHz, fase continua per blocco), HfdlChannel.feed_bb/_post, stats ferr e rates; WideEngine: hfdl_cz/hfdl_order, contatore dropped. Mappa in PanedWindow orizzontale. Test: test_channelizer.

## 1.8
Spot DX: rimossi dal pannello filtri il combobox Banda e il check Solo nuovi (f_band/f_new restano variabili neutre, salvate come Tutte/False in view_band/view_only_new).

## 1.7
RttyDecoder.scope()/_scope_feed (inviluppi mark/space, spettro, off), FskMulti.scope, snapshot()['channels'][i]['scope']; gui.RttyScope nel DecoderWindow; flexcw/modeid.classify (euristica: bin di ~47 Hz, regioni occupate a -18 dB e a rumore+7 dB); gui._sig_update; menu: option_add *Menu.*. Test: test_rtty_scope, test_modeid.

## 1.6
GUI: HfdlMap (mappa con worldmap.LAND da Natural Earth 1:110m semplificato, stazioni da hfdl_systable.SYSTABLE v52 di dumphfdl), VFO Entry (App.parse_freq_khz, tune(force=True)), PALETTES/PAN_COLORS, scala dBm in SpectrumView._draw_spec, barra di stato in basso, Report bug. HFDL: diagnosi ogni 30 s (_hfdl_diag), gemello con I/Q invertiti, IqRecorder + request_hfdl_rec, find_position, campo gs. Test: test_systable_and_position, test_inverted_iq_and_recording, catena SDRconnect.

## 1.5
HFDL multicanale: cfg.hfdl_chans, hfdl_windows()/parse_chans() in hfdl.py, WideEngine._hfdl con dict di HfdlChannel (uno per canale, stessa banda IQ), preset_hfdl_multi nei controller, menu con postcommand (finestre secondo la banda IQ). Test: test_multichannel.

## 1.4.1
Scheda larga rinominata ACARS/RDS/PACKET/HFDL (PACKET HF/HFDL senza SDRconnect).

## 1.4
HFDL (flexcw/hfdl.py, canale singolo): porting concettuale di dumphfdl (GPL-3); front end in wide.py (_hfdl), preset_hfdl nei controller, menu HFDL nella barra. Fix Resampler per rapporti > 2. Test: test_hfdl (sintetico, tests/hfdl_synth.py). Mai provato con segnali reali.

## 1.3
SDRconnect (flexcw/sdrconnect.py, wsclient.py, vfoddc.py, audioiq.py) e decoder VHF visibili solo con client "sdrconnect" (Config.sanitize salva/ripristina vhf_saved; gui._apply_client_ui). Test: test_sdrconnect, test_vfo_wide, gui_smoke_sdrconnect.
