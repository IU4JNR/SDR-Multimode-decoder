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

## 1.31 (finale)

- `flexcw/timesig.py`: `LfDownconverter` (mix + boxcar a 1 kHz), `TimeSigDecoder` (media mobile 8 ms, fase del secondo per ripiegamento a 100 bin, durata dell'impulso -> bit; DCF77 una sola portante, MSF A/B), `parse_dcf77`/`parse_msf` con parita' e coerenza giorno/data. Emette eventi tick/decoded/bad. Il tempo decodificato vale per il minuto SUCCESSIVO; lo scarto dal PC e' indicativo (latenza IQ).
- `wide.py`: flag `mode_dcf77`/`mode_msf`, `_timesig()` (portante fuori banda IQ -> avviso una volta). `gui.py`: pulsanti DCF77/MSF (`_timesig_pick`, `preset_timesig` nei controller Flex/TCI/Aether e SDRconnect), scheda `timegui.TimeSignalsPanel`, barra riordinata (Decodifica+Modi, Filtro, DCF77, MSF, LF/NDB, MW, GEN HF, poi FM/V/U/SHF/ACARS/VDL2).
- Aggiornamento: causa del rinvio a GitHub = confronto con `SDR-MultiMode-decoder` (M maiuscola) mentre gli asset usano `SDR-Multimode-decoder`; `updater.allowed_url` ora e' case-insensitive e accetta i due nomi. `_do_update` non chiede piu' conferma e avvia da solo; l'installer rilancia l'app (`Check: UpdateInProgress`). Mai provato su Windows reale; l'installer chiede UAC.
- `changelog.py`: finestra «Novità» una volta per versione (`cfg.seen_version`), dopo la scelta del ricevitore; `FMD_NO_STARTUP_DIALOG`/`FMD_NO_CHANGELOG` la disattivano.
- README in inglese (`README.md`), italiano in `README_IT.md`. Versione finale senza RC (il tag e' `v1.31`).
- Test: `test_timesig` (frame, rumore, MSF BST, integrazione WideEngine), `gui_timesig` (pulsanti, ordine barra, IT/EN, SDRconnect 77500/60000 AM, changelog), `test_update` (maiuscole del repo).

## 1.30.11 RC

- `CoffeeButton` (gui.py): `tk.Canvas` 108x46 con tazzina disegnata e scritta sotto, hover/pressione/focus; sostituisce il pulsante col logo PayPal (`paypal_icon.py` rimosso). `DONATE_URL` e `cfg.donate_url`: il vecchio valore salvato viene sostituito con quello nuovo. Frame spaziatore di 48 px nella barra superiore. Test in `gui_smoke_flex/sdrconnect` (clic apre l'URL).

## 1.30.10 RC

- Correzione: la rinomina 1.30.9 con `replace("HF decoder", ...)` aveva colpito anche "V/UHF decoder" -> "V/UMaritime decoder". Ripristinato ovunque (gui, i18n, helpdata, manuali, test). Lezione: nelle rinomine usare parole intere.

## 1.30.9 RC

- `bands.wide_stale(wb, center_hz)`: MW se centro > 2,5 MHz, LF/NDB > 1 MHz, V/U/SHF < 30 MHz; `all_ranges` ignora il preset scaduto e `_update_band_buttons` lo azzera (dopo 8 s da una scelta, per la corsa col controller: `_wb_set_t`, `_mw_off_t`). Test: `tests/test_widestale.py`.
- Tab `HF decoder` -> `Maritime decoder` (stringhe, EN, test, manuali; le righe storiche delle versioni restano).
- `SettingsDialog`: barra Salva/Annulla impacchettata per prima (`side="bottom"`), `_tab()` crea schede con `Canvas` scorrevole (altezza <= schermo - 260), geometria limitata allo schermo, rotella su tutti i comandi.

## 1.30.8 RC

- `App._goto_tab(tab)`: seleziona la scheda dell'Output (o porta in primo piano la finestra se staccata; ignora le schede nascoste). Chiamata da `_band` (MW, V/U/SHF, altrimenti Canali attivi), `_wide_mode` (RDS -> FM, ACARS/VDL2 -> Aeronautical), `_hfdl_pick(_multi)`, `_wspr_pick`, `_dsc_pick`/`_navtex_pick` (HF decoder). `_apply_client_ui` nasconde `_vuhf_tab` se il ricevitore non e' SDRconnect (riaggancia prima se staccata).

## 1.30.7 RC

- `mwlist.fetch_with_login`: login reale `fmscan_login.php?accountwhere=MWLIST|FMLIST&lgn=<email>&pwd=...` (GET), riconosce «being verified» (account in verifica) e il modulo ancora presente (rifiutato). `debug.html` oscura password e `lgn` anche nell'URL. Rimosso il vecchio login generico (`LOGIN_URLS`). Download in `perseus.php` ancora non verificato.

## 1.30.6 RC

- Causa probabile (non riprodotta su segnali reali): `_auto_modes("MW")` azzera i modi; la deselezione (`_band` 2° clic) e l'uscita dalla MW non li ripristinavano. Fix: `_set_modes(HF_MODES, auto=True)` alla deselezione di MW/LF-NDB/V-U-SHF e in `_update_band_buttons` quando `wide_band != "MW"` (flag `_modes_off_for_mw`, ritardo 8 s per la corsa col controller).

## 1.30.5 RC

- `ArrowButton` 14 px (tratto 1,5), creata in `flt` (intestazione dell'Output) invece che nella barra principale; `self.bottom` con `highlightthickness=1` e `LINE`; etichetta «OUTPUT» e filetto di 1 px sotto `flt`.

## 1.30.4 RC

- `BroadcastPanel.candidates` (stations_all su ±0,6 kHz, ordine: regioni scelte, in onda, vicinanza), `cand_label`, `pick_box` (Combobox), scelta memorizzata per (stazione, localita') in `_pick` e azzerata al cambio di frequenza (`_pick_khz`). `stations()` ora riporta anche `itu`.

## 1.30.3 RC

- `mwlist.parse` sceglie il formato dalla prima riga: con intestazione (`parse_named`, modulo `csv`, colonne per nome, orari multipli in `Entry.times`, `region_from_itu` da codice ITU + regione del file, `html.unescape`) oppure posizionale (`parse_positional`, userlist fmscan). `Entry` ha ora `times note dist az`; `is_active` considera tutti gli intervalli. Fixture sintetica (stazioni inventate) nello stesso formato: `tests/data_mwlist_sample.csv`. Mappa regioni ITU approssimata (insiemi `_OC/_SA/_ME/_AF`; il resto segue la regione del file).

## 1.30.2 RC

- `SettingsDialog` ridimensionabile (`resizable(True, True)`, `minsize`). Sezione MWLIST: regioni (`cfg.mwlist_region`, `mwlist.parse_regions`/`filter_regions`), `ttk.Progressbar` pilotata da `app.mwl_progress`/`mwl_busy` (poll 200 ms), percorso del file e «Apri la cartella». `mwlist.download(..., regions, progress)`; i file filtrati possono avere meno di 20 stazioni (`min_entries`). Messaggio coda `mwlist_reload` aggiorna la scheda MW.

## 1.30.1 RC

- `mwlist.fetch_with_login`/`download`/`needs_refresh`: accesso generico (modulo con campo password + campi nascosti + cookie), poi ricerca del download in `perseus.php` (collegamenti o moduli con download/userlist/csv). Non verificato sul sito reale; in caso di errore salva `mwlist/debug.html` senza password. Config: `mwlist_user`, `mwlist_pass` (in chiaro), `mwlist_auto`; `_mwlist_start` in `gui.py`; Impostazioni → Generale.
- Test: sito simulato in `tests/test_mwlist.py`, impostazioni in `gui_smoke_flex.py`.

## 1.30 RC

- `flexcw/mwlist.py`: parser tollerante del CSV userlist di fmscan.org (separatore `;`, tab o `,`; banner ignorato; righe tra 100 e 1800 kHz), `MwDB`, `region_of` (destinazione, altrimenti lat/lon), `import_file` (copia in `mwlist/userlist.csv`), `load_saved`, `remove_saved`. Nessun download automatico: il file richiede registrazione ed e' per uso personale, non e' mai incluso ne' ridistribuito.
- `bcview.stations_all`: unisce EiBi e MWLIST (stessa frequenza entro 0,5 kHz e nomi compatibili = stessa stazione; si tiene MWLIST con le note EiBi). Chiave `src`.
- `bcgui`: pulsante «Importa MWLIST…», colonna Fonte, riga di stato, info con localita'/potenza.
- `gui.ArrowButton`: freccetta grigia per staccare/riagganciare l'Output (sostituisce il pulsante Stacca/Aggancia).
- Test: `tests/test_mwlist.py` (nuovo), sezione MWLIST in `gui_smoke_flex.py`. Colonne reali del file non verificate.

## 1.29.1 RC

- Installer: `LicenseFile` per lingua (`License_IT.txt` / `License_EN.txt`, UTF-8 con BOM): la pagina di Inno Setup richiede l'accettazione per proseguire; con `/SILENT` (aggiornamento automatico) non compare. I file vengono installati anche in `{app}`.
- Le RC non sono piu' escluse dal controllo aggiornamenti (restano le beta) e la CI le pubblica come release normali (prerelease solo per le beta). Versione portata a 1.29.1 per far partire la CI e far risultare la nuova build piu' recente della prima 1.29 RC.

## 1.29 RC

- Nuovi moduli: `flexcw/bcview.py` (regioni EiBi -> EU/NA/SA/AF/ME/AS/OC, `stations`, `measure` S-meter e S/N dallo spettro, `s_units`, `sinpo_suggest`, `AmRecorder` demodulazione AM dal flusso IQ a 16 kHz, `save_mp3` con lameenc, `report_texts`, `mailto_url`, `LogoCache` da Wikipedia con cache PNG in `logos`) e `flexcw/bcgui.py` (`BroadcastPanel` MW/FM, `SMeter`).
- `bands.py`: `MW` in `EXTRA_PLAN` (530-1710 kHz, preset 1008 kHz AM), nessuna decodifica in `all_ranges`. `go_band("MW")` (Flex: `slice set filter_lo=-4000 filter_hi=4000`; SDRconnect: `filter_bandwidth 8000`).
- gui.py: tasto FM (ex RDS) dopo MW; scheda FM nascosta senza SDRconnect (`nb.tab(state="hidden")`); registrazione con `SkimmerEngine.iq_tap` (callback sul flusso IQ), bozza email via `mailto:` e cartella `reports`; `LevelStrip` (soglia trascinabile, `cfg.dec_thr`, scarto in `DecoderWindow.refresh`); AFC in `DecoderWindow` (variabile `v_afc` condivisa); Autotune e `cfg.autotune` rimossi.
- Schede e Output staccabili con `wm manage` / `wm forget` (richiede `tk.Frame`, non `ttk.Frame`): `_detach_tab/_attach_tab` (riaggancio nella posizione originale, `_tab_order`), `_detach_output/_attach_output`.
- Versione "1.29 RC": la CI normalizza il tag (`v1.29-RC`).
- Dipendenze nuove: `lameenc` (MP3), `pillow` (conversione logo in PNG).

## 1.26

- gui.py `WsprMap`: `zoom` (1..`ZMAX`=24) e `vc` (lon, lat del centro vista); `_zoom_at(ex, ey, f)` mantiene fermo il punto sotto il cursore; rotella `<MouseWheel>` (Windows/macOS) e `<Button-4/5>` (Linux); trascinamento `_press/_move`; `reset_btn` con `place()` in alto a destra. `_geo` ora deriva da zoom e centro.
- GEN HF: `_band` chiama `_genhf_action()` (VFO < 30 MHz -> `genhf_keep`; >= 30 MHz e client sdrconnect -> `genhf_8200`; altrimenti preset classico `go_band`). `genhf_keep` in app.py (Flex/TCI: solo `wide_band` e range) e sdrconnect.py (banda IQ GEN HF, centro/VFO/modo invariati). `genhf_8200`: `go_band` + USB, centro e VFO a 8200 kHz. `_auto_modes` abilita tutti i modi HF con riconoscimento automatico e azzera `fixed_fsk`.
- Test: gui_smoke_flex (zoom sul punto, rotella, trascinamento, reset, GEN HF dopo DSC), gui_smoke_sdrconnect (GEN HF invariato, 1503 AM da `go_band`, 8200 USB da 145,5 MHz).

## 1.25

- `hfview.HfStreams`: `text_t` (ultimo testo NUOVO; il raw identico a quello precedente non conta), `FREE_S = 60`, `send(slot, ch, now)` (flusso `("manual", id)` che segue il canale per id, escluso dalla sostituzione automatica), `select` libera i riquadri scaduti e sostituisce solo flussi automatici piu' deboli.
- gui.py: `_ch_ctx` costruisce un `tk.Menu` (apri finestra / invia a HF decoder se f < 30 MHz); `_ch_ids` riga -> id del canale; `_hf_send`; `_hf_idle` ogni 5 s per liberare i riquadri anche senza snapshot. Il test sostituisce `tk.Menu.tk_popup` per non bloccarsi.

## 1.24

- `flexcw/eibi.py`: `parse` (CSV a `;`, tollerante), `EibiDB` (ricerca per frequenza con bisect, `is_active` con giorni, ore, mezzanotte e date non ambigue), `season_tag`/`prev_season_tag`, `download` (http poi https, verifica >= 1000 righe, scrittura atomica, ritenzione 2 file <= stagione corrente, fallback sulla stagione precedente), `needs_download` (stagione corrente assente o > 14 giorni, mai prima di 6 h dall'ultimo tentativo; stato in `eibi/meta.json`). `DB` condiviso.
- gui.py: `_eibi_start` (thread; `FMD_NO_UPDATE_CHECK` disattiva il download), `_eibi_text`, `_eibi_marks`, `View.eibi_fn` (marcatori sul panadapter), colonna `eibi` nei Canali attivi, Impostazioni (`eibi_enabled`, `eibi_mode`, `eibi_filter`).
- dsp.py: `_eibi_block` in `_detect_dig` (candidati entro 1 kHz da un'emissione in onda).
- Il formato e l'URL (`http://www.eibispace.de/dx/sked-b26.csv`) NON sono stati verificati su un file reale (rete del sandbox limitata): `tests/test_eibi.py` usa dati sintetici nel formato descritto.

## 1.23

- `flexcw/hfview.py` (`HfStreams`, senza GUI): flussi per (modo, frequenza al decimo di kHz) dai canali dello snapshot (NAVTEX/DSC/PACTOR/AMTOR/SITOR) e dai messaggi `PktHF`; 4 riquadri stabili, scadenza 180 s, Packet HF con punteggio nominale 10. Test `tests/test_hfview.py`.
- gui.py: `_build_hf_tab`, `_build_vuhf_tab`, `WsprMap` (canvas equirettangolare come `HfdlMap`), WSPR in `PanedWindow`; `_wide_item` smista PktHF -> HF decoder, Packet/RDS -> V/UHF decoder, il resto -> Aeronautical. `_wide_tab` ora si chiama "Aeronautical".

## 1.22

- `Channel.text` 160 -> 600 caratteri, snapshot 48 -> 600; `_fill_channels` mostra la coda lunga quanto la colonna (larghezza/7 caratteri), colonna "Testo decodificato" 900 px.

## 1.21

- Scheda "Decodifiche" rinominata "ACARS/VDL2/Packet/RDS" (gui.py in due punti, i18n.py, test GUI).

## 1.20

- CCIR 476: `_POW7 = 1 << arange(7)` (LSB per primo, ITU-R M.476: A = BBBYYYB, alpha BBBBYYY, beta BBYYBBY, RQ YBBYYBB, LTRS YBYBBYB, FIGS YBBYBBY). Prima era MSB per primo: ogni carattere era specchiato (4 bit a 1 restano 4, quindi validita' e aggancio FEC non cambiavano) e il testo era sbagliato. `tests/digi_synth.py::code_bits` allineato; nuovo `itu_bit_order` in `test_navtex`. Lezione: un encoder di test che condivide l'errore del decoder non lo scopre; i pattern vanno presi dalla specifica.

## 1.19

- `SkimmerEngine._rebuild_valid` rimuoveva ogni canale digitale non nelle zone valide, compreso quello fisso (`fixed`): l'app richiama `set_ranges` ogni ~2 s, quindi `_ensure_fixed` lo ricreava continuamente e il decoder AMTOR/DSC ripartiva da zero (nessun aggancio, nessuna riga di stato ogni 15 s). Ora i canali `fixed` sono esclusi. Test `fixed_channel` (NAVTEX) e `test_engine_fixed_channel` (DSC): `set_ranges` durante l'elaborazione e una sola riga «aperto».
- `preset_navtex` (app.py, sdrconnect.py): dial = frequenza − `DSC_DIAL_OFFSET_KHZ`, USB.

## 1.18
- `cfg.fixed_fsk` ("NAVTEX:4209.5" / "DSC:4207.5"): `SkimmerEngine._ensure_fixed` apre un canale RTTY-mode `fixed`/`pinned` (FskMulti con solo AMTOR o solo DSC) a toni f+-85 Hz, senza AFC sui bin; log di stato ogni 15 s (`diag()` in AmtorDecoder e DscDecoder). Azzerato da `_set_modes`. NAVTEX: auto=False (niente PSK).
- Motivo: log utente 1.17 con NAVTEX 4209.5 e DSC "molto solidi" (KiwiSDR conferma) senza alcun canale FSK nel Log; PSK63 a 4209.42 = tono basso. Causa del mancato rilevamento della coppia NON accertata (candidati: soglie, dip tra i toni, `_confirm`, MAX_DIG=16 affollato da falsi PSK). Struttura DSC verificata su ITU-R M.493-16 (6 DX 125, RX 111..104, formato 2x, EOS 3x DX, ECC).

## 1.17
- `hfdl_windows`: `HFDL_CENTER_SHIFT_HZ` = 3000 Hz verso l'alto per le finestre con piu' canali (limitato a rate/2 - 7500 - meta' span). 192 kS/s, 8 MHz: centro 8905,44 kHz; 8977 a +73,0 kHz, 8825 a -79,0 kHz. Le portanti 8825/8977 non sono piu' simmetriche (il dedupe 1.14 resta per gli altri casi).

## 1.16
- `hfdl_windows`: span = 0.85*rate - 6400 Hz (era 0.8). A 192 kS/s la banda 8 MHz (8825-8977, 152 kHz) ora e' una sola finestra da 15 canali, centro 8902,44 kHz (carrier 8825/8977 simmetriche: gestite dal dedupe 1.14). Confronto utente su tre ricevitori (stessa antenna, splitter): Flex/TCI 14 canali, SDRconnect 250 kS/s 15; sui canali comuni le differenze sono frame deboli (SNR 2-6 dB). Da verificare con segnale reale: il bordo del filtro IQ di Flex/ExpertSDR3 a +/-79 kHz.

## 1.15
- `_check_dig`: canali RTTY entro 0,7 kHz da una frequenza NAVTEX (con `mode_amtor`) trattati come `nav` (prova 120 s, esenti da `_ghost`) anche prima dell'aggancio SITOR-B. Causa: log utente 1.13, "Scartato RTTY a 8416.50 kHz: nessun testo in 12 s". Test `tests/test_navtex.py::late_lock`.
- Aperto: falsi PSK63/PSK31 su spur fissi (4164, 4179.11, 4229.00, 4260-4263 kHz; 8409-8411, 8464-8466 kHz) nel log SDRconnect/TCI: da trattare se richiesto.

## 1.14
- HFDL multicanale: `hfdl_mirror` (canali con portanti simmetriche, |o1+o2| < 1,5 kHz) e `_hfdl_pol` in `_hfdl_msg`: i gemelli a I/Q invertiti dei canali ambigui sono scartati salvo polarita' invertita dimostrata da >=2 decodifiche non ambigue e 0 normali. Log utente SDRconnect: Reykjavik su 8825 e 8977 kHz con centro 8902,4 kHz. Avviso "0 canali" dopo 12 s.
- SDRconnect, sessioni 17:21-17:23 dell'utente: solo audio (Compact) finche' SDRconnect non e' stato riavviato (WinError 10061 -> poi IQ ok): IQ non inviato da SDRconnect, non dal programma.

## 1.13
- HFDL `_search`: epsilon relativa (`1e-9*mean(ad)`) al posto di 1e-12 assoluto (energia ~ ampiezza^4: sotto ampiezza ~1e-3 il picco di correlazione crollava). Test `test_amplitude_independent`. Log utente TCI/ExpertSDR3 (SunSDR2DX, porta 40001): IQ float RMS 5e-4.

## 1.12
- Registrazione HFDL: `_hfdl_record` usa `ctl.wide` (WideEngine), non `ctl.engine`.
- TCI: `_ensure_mode` (rinvia il modo fino a 3 volte), log "TCI -> ..." dei comandi vfo/dds/modulation. Test: `test_mode_survives_band_memory_of_server`, `test_tci_hfdl_multichannel` (segnale sintetico a 192 kS/s: il sintetizzatore vuole multipli di 5400, quindi 216 kS/s + resample 8/9). Segnalazione utente non risolta: frequenza errata all'inizio (WSPR 30 m -> 10098 kHz, HFDL 8942 -> 8952 kHz) con TCI: servono i log "TCI -> ".

## 1.11
- SDRconnect: dopo il ripiego automatico su Compact, se arrivano 20 pacchetti IQ si torna a IQ completo (`_auto_fb`). Segnalazione utente 1.10: "Nessun IQ ricevuto ma arriva audio" subito dopo la connessione.
- HFDL: messaggio "0 canali" ritardato di 4 s; coda IQ 200 blocchi. Confermato su segnale reale con SmartSDR (300/600 bit/s). QPSK/8PSK ancora mai visti su segnale reale.
- NAVTEX: `_drop_info` scrive nel Log i motivi di scarto dei canali digitali; i canali "NAVTEX" sono esenti da `_ghost`, timeout 120 s, soglia pl 0.35. Segnalazione utente: NAVTEX 4209.5 riconosciuto ma nessun testo; causa non accertata (test sintetici identici a 1.9).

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
