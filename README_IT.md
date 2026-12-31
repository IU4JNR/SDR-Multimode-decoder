# SDR Multimode Decoder (SDR MM Dec v. 1.31)

> **English README: [README.md](README.md).**

Decodificatore multimodo e skimmer per radio **FlexRadio serie 6000/8000**, tramite **SmartSDR API** (TCP 4992) e flusso **DAX IQ** (VITA-49 su UDP, fino a 192 kHz). Riceve in HF e 6 m.
È la versione per Flex di [SDRConnect MM Decoder](https://github.com/IU4JNR/MMSKM).

> **Software gratuito.** Questo programma è e resterà gratuito; la donazione (pulsante *Buy me a coffee*) è del tutto volontaria e serve solo a incentivare lo sviluppo.
> *This software is and will always remain free; donating is voluntary and only encourages development.*

Manuale e guida in linea in **italiano e inglese** (`docs/Manuale_SDR_Multimode_Decoder.pdf`, `docs/Manual_SDR_Multimode_Decoder_EN.pdf`).

## Cosa fa

- Decodifica in parallelo molti segnali: **CW**, **RTTY** (45.45/50/75/100 baud), **PSK31/63**, **AMTOR/SITOR** (FEC e ARQ), **PACTOR-I**, con **riconoscimento automatico del modo** (attivo di default).
- **WSPR** (menu con i dial esatti, scheda dedicata), **Packet HF 300 baud**, **NAVTEX** (SITOR-B, menu Marittimo).
- Riconosce i nominativi (conferme, contesto CQ/DE/TEST, verifica dei call simili, database master) e li mostra in **Spot DX** con bandiera, Modo, Paese, **direzione (Dir °)**, stato DXCC/lavorato (import ADIF) ed export CSV/ADIF.
- Gli spot vanno anche sul **panadapter di SmartSDR** (`spot add`) e nel cluster telnet locale (porta 7300). **Spot RBN** con filtri.
- Panadapter/waterfall con zoom, AFC, Autotune, filtro CW regolabile, finestre di decodifica personalizzabili, bande 160–10 m dal menu a tendina e **GEN HF**; cambiando banda lo slice va in CW (GEN HF in USB).
- Guida in linea in stile Windows (sommario, indice, ricerca) e pulsante «Buy me a coffee».

## Uso

1. Avvia SmartSDR (o Maestro) con almeno uno slice aperto.
2. Avvia SDR Multimode Decoder, premi **Cerca** (o scrivi l'IP della radio) e **Connetti**. Il flusso DAX IQ viene creato in automatico.
3. Consenti l'app nel firewall di Windows (UDP in ingresso): l'installer lo propone.

## Non disponibile (rispetto a SDRConnect MM Decoder)

Con una Flex (HF + 6 m, max 192 kHz) **non** sono presenti ACARS, VDL2, RDS, Packet VHF e le bande V/U/SHF. Non implementati: DSC in VHF, Olivia, Contestia, DominoEX, Thor. VARA HF non è decodificabile; Winlink solo se su AX.25; DV/DMR/C4FM/D-STAR non realizzabili.

## Stato di verifica

Il percorso radio è provato con una radio SmartSDR **simulata** (TCP + VITA-49) e con segnali sintetici; WSPR, Packet HF e NAVTEX sono provati solo con segnali sintetici. Non è ancora stato verificato su una radio reale: segnala eventuali problemi allegando il Log.

## Compilazione

`build.bat` (Python 3.10+ e Inno Setup 6) oppure il workflow GitHub *Build SDR Multimode Decoder* (Actions → Run workflow, tag `v1.10-beta`), che crea la release con l'installer e i manuali.

---

# English

Multimode decoder and skimmer for **FlexRadio 6000/8000** radios over the **SmartSDR API** and **DAX IQ** stream (HF and 6 m, up to 192 kHz): CW, RTTY, PSK31/63, AMTOR/SITOR/NAVTEX, PACTOR-I, WSPR and 300-baud HF Packet, with automatic mode recognition, Spot DX table with flags and bearings, spots on the radio panadapter, Italian/English help and manuals. Not available on a Flex: ACARS, VDL2, RDS, VHF Packet. Untested on a real radio so far (simulated radio and synthetic signals only).

**Free software, voluntary donation** — this software is and will remain free; the *Buy me a coffee* button is entirely optional.

## Collegamento e aggiornamenti (v. 1.3)
- All'avvio un popup (nella lingua dell'installazione) chiede se collegarsi con **SmartSDR**, **AetherSDR** o **TCI**.
- All'avvio il programma cerca su GitHub una release più recente: se c'è compare il pulsante **Aggiorna**, che scarica l'installer, disinstalla la versione precedente e installa la nuova (impostazioni conservate).
- Il collegamento TCI è provato solo con un server simulato, non con un AetherSDR reale.

## Registrazione volontaria / Voluntary registration
- **IT** – Il programma è **gratuito e senza alcuna limitazione**. La registrazione è del tutto **volontaria**: pulsante *Registrazione…* → si apre l'email già pronta per l'autore (nominativo e nome facoltativi), solo per sapere chi usa il programma.
- **EN** – The program is **free with no limitation**. Registration is entirely **voluntary**: *Registration…* button → an email to the author opens ready to send (callsign and name optional), only to know who uses the program.

## HFDL (v. 1.4, più canali dalla 1.5)
**Dalla 1.5** il menu HFDL ha la voce *Tutti insieme* per banda: ascolto simultaneo di tutti i canali che stanno nella banda IQ (finestre di circa 190 kHz con SDRconnect). Decoder **HFDL** (ACARS aeronautico in HF) a un canale per volta: menu **HFDL** nella barra, bande 3–21 MHz, USB sulla frequenza assegnata (portante +1440 Hz); BPSK 300/600, QPSK 1200, 8PSK 1800 bit/s. Verificato solo con segnali sintetici (mai con HFDL reale). Dalla 1.6: elenco frequenze e stazioni dalla tabella ufficiale v52 di dumphfdl (GPL-3), mappa del mondo con stazioni di terra e aerei, diagnosi nel Log ogni 30 s, ascolto anche con I/Q invertiti, registrazione di 60 s del segnale per l'analisi.

## Novità 1.31 (versione finale)

- **DCF77 e MSF**: due pulsanti (dopo Filtro nella barra) portano il ricevitore su 77,5 kHz e 60 kHz in AM; la nuova scheda **Time Signals** (prima di Maritime decoder) mostra ora e data decodificate, i bit del minuto, la qualità e lo scarto dall'orologio del PC (indicativo). Il tempo trasmesso descrive il minuto che inizia al segnale di minuto successivo: servono circa due minuti.
- **Barra**: Decodifica e Filtro accanto a Ham Band, poi DCF77, MSF, LF/NDB, MW e GEN HF; il resto invariato.
- **Aggiornamento automatico**: il pulsante Aggiorna scarica l'installer, lo avvia e riapre il programma da solo. Prima un errore di maiuscole nel nome del repository («MultiMode» invece di «Multimode») faceva scartare l'installer e il pulsante apriva GitHub.
- **Novità al primo avvio** dopo l'installazione o l'aggiornamento; **README in inglese**; **versione finale** (non più RC); traduzioni inglesi dei menu della barra.

## Novità 1.30.11 RC

- **«Buy me a coffee» con la tazzina**: al centro della barra superiore ora c'è una tazzina fumante con la scritta sotto, al posto del logo PayPal. Un clic apre il link PayPal.me `https://paypal.me/vitoMassimilano?locale.x=it_IT&country.x=IT`; si usa anche da tastiera (Tab, Invio o Spazio). La barra è più alta di qualche pixel per far stare la scritta.

## Novità 1.30.10 RC

- **Correzione**: nella 1.30.9 la scheda «V/UHF decoder» era diventata per errore «V/UMaritime decoder» (effetto collaterale della rinomina in «Maritime decoder»). Ripristinato il nome corretto, anche in inglese, nell'aiuto e nei manuali; i test ora verificano il nome della scheda.

## Novità 1.30.9 RC

- **Nominativi in banda radioamatoriale (correzione)**: se restava memorizzato un preset a banda larga (MW, LF/NDB o V/U/SHF) ma il ricevitore era stato spostato altrove (per esempio dalla radio o con il VFO), il programma non decodificava più nulla, nemmeno su 20 m. Ora un preset non più valido, perché il centro del panadapter è fuori dal suo intervallo, viene ignorato e deselezionato (messaggio nel Log).
- **Scheda «HF decoder» rinominata «Maritime decoder».**
- **Finestra Impostazioni per monitor piccoli**: Salva e Annulla sono sempre visibili in basso, la finestra non supera lo schermo e le schede scorrono con la rotella o la barra.

## Novità 1.30.8 RC

- **L'Output segue i pulsanti**: le bande Ham, GEN HF e LF/NDB portano l'Output su **Canali attivi**; **MW** sulla scheda MW; **FM** sulla scheda FM; **V/U/SHF** su **V/UHF decoder**; **ACARS, VDL2 e HFDL** su **Aeronautical**; le bande **WSPR** su **WSPR**; **DSC e Marittimo** su **Maritime decoder**. Se la scheda è staccata si porta in primo piano la sua finestra.
- **Con SmartSDR, AetherSDR e TCI la scheda V/UHF decoder è nascosta** (come la scheda FM): compare solo con SDRconnect.

## Novità 1.30.7 RC

- **Accesso a MWLIST corretto, verificato sul sito reale.** fmscan.org ha due moduli (account FMLIST e account MWLIST), usa il metodo GET e vuole l'**email** dell'account (non un nome utente); il programma usava il modulo sbagliato. Ora prova prima l'account MWLIST, poi FMLIST. Nelle Impostazioni il campo è «email dell'account».
- **Causa dell'«accesso rifiutato» sul tuo account**: fmscan.org risponde «La tua login è corretta, ma l'account è in verifica (24-48 ore)». Il programma ora mostra questo messaggio. Finché MWLIST/FMLIST non conferma l'account (email da italia@fmlist.org) il download non può funzionare; l'importazione manuale del file resta disponibile.
- **Da verificare**: la pagina di download dopo l'accesso non ho potuto vederla (account non ancora verificato): la ricerca del download in `perseus.php` resta provata solo con un sito simulato.
- **Condizioni d'uso verificate** (www.fmlist.org, informativa legale): i dati sono © UKW/TV-Arbeitskreis e.V., solo uso privato non commerciale, vietati pubblicazione elettronica e scripts di scraping (accesso bloccato). Per questo i dati non sono inclusi nel programma e il download va usato solo per sé e con poca frequenza.

## Novità 1.30.6 RC

- **Correzione: nominativi non più mostrati sul panadapter.** Il preset MW spegne tutti i decoder (solo ascolto); un secondo clic su MW (deselezione) o lasciare la MW dalla radio non li riaccendeva, quindi non si decodificava più nulla. Ora il secondo clic su MW, LF/NDB o V/U/SHF ripristina i modi HF con riconoscimento automatico, e lo stesso avviene quando si lascia la MW per un'altra frequenza. Se i nominativi mancano ancora, scegli una banda dal menu Ham Band e controlla nel menu Modi che CW/RTTY/PSK siano spuntati; se non basta mandami il Log.

## Novità 1.30.5 RC

- **Finestra Output meglio definita**: bordo sottile, intestazione con il titolo «OUTPUT» e un filetto sotto i filtri. La **freccetta grigia** (più piccola, 14 px) si trova ora **in alto a destra dentro la finestra Output** (in basso a sinistra = stacca, in alto a destra = riaggancia), non più nella barra principale; resta al suo posto anche con l'Output staccato.

## Novità 1.30.4 RC

- **Scheda MW: scelta della stazione quando sulla stessa frequenza ce n'è più d'una.** Sopra il logo c'è il menu **Stazione** con tutte le stazioni (EiBi e MWLIST unite) entro 0,6 kHz dal VFO: nome, località, lingua, orario e se è in onda. Di default è scelta quella in onda (e, se hai selezionato delle regioni, una di quelle regioni); scegliendone un'altra cambiano logo, informazioni e rapporto di ascolto. La scelta vale finché non cambi frequenza.

## Novità 1.30.3 RC

- **Importazione MWLIST: riconosciuto il formato dell'esportazione di mwlist.org** (`Regione;kHz;Banda;Paese ITU;Programma;Orario e lingua;Sito trasmittente;kW;Note;Distanza km;Azimut`, campi tra virgolette, orari multipli come «0025-0515, 0700-1000», «24h», lingua, entità HTML nei nomi). Provato sul file reale `MWLIST_Mondo.csv` (11.315 stazioni, import in meno di 0,1 s). La regione di ascolto si ricava dal codice paese ITU e dalla regione del file; nelle informazioni compaiono distanza e azimut, località, potenza e note. Il formato `userlist1.csv` di fmscan.org resta supportato. Il filtro per regioni del download funziona anche con questo formato.

## Novità 1.30.2 RC

- **Finestra Impostazioni ridimensionabile.**
- **Scarica MWLIST ora**: scelta delle **regioni di interesse** (EU, NA, SA, AF, ME, AS, OC; nessuna = tutte; si tengono nel file solo le stazioni di quelle regioni), **barra di avanzamento** con il passo in corso e indicazione del **percorso del file** (`%APPDATA%\SDRMultimodeDecoder\mwlist\userlist.csv`) con il pulsante «Apri la cartella». Alla fine l'elenco della scheda MW si aggiorna da solo. Il percorso compare anche nel Log.

## Novità 1.30.1 RC

- **Credenziali MWLIST nelle Impostazioni** (Generale): utente e password di fmlist.org / fmscan.org, pulsante **Scarica MWLIST ora** e casella per rinnovare l'elenco da solo ogni 30 giorni. Il programma accede al sito, cerca nella pagina `perseus.php` il download LW/MW/SW e conserva il file come con l'importazione. La password è salvata **in chiaro** in `config.json`. Da verificare: il modulo di accesso reale di fmscan.org non è stato provato (solo un sito simulato); se l'accesso fallisce il Log dice perché e la pagina ricevuta è in `%APPDATA%\SDRMultimodeDecoder\mwlist\debug.html` (senza password): mandamela per adattare il codice. L'importazione manuale resta disponibile.

## Novità 1.30 RC

- **Elenco MWLIST per le onde medie** (oltre a EiBi, che per le MW è incompleto): MWLIST (mwlist.org) è il database LW/MW più completo. Non si può scaricare in automatico (serve la registrazione gratuita su fmlist.org e il file è «per uso personale, non per pubblicazione»), quindi lo importi tu: su fmscan.org accedi, imposta la posizione, *Tools → Userlist for Perseus / ELAD / Winradio / SDR Console → LW/MW/SW (0-30 MHz) → CSV → DOWNLOAD userlist1.csv*, poi nella scheda MW premi **Importa MWLIST…**. Una copia resta in `%APPDATA%\SDRMultimodeDecoder\mwlist` e si usa ai riavvii. L'elenco MW unisce MWLIST ed EiBi (colonna *Fonte*: la stessa stazione trovata in entrambi compare una volta sola) e le informazioni mostrano località e potenza del trasmettitore.
- **Freccetta grigia al posto del tasto Stacca**, in alto a destra della finestra Output: in basso a sinistra stacca, in alto a destra riaggancia.
- **Da verificare**: il parser è stato provato solo con file sintetici nel formato documentato (khz / paese / lingua / programma / modulazione / località / lat / lon / potenza / … / destinazione / orari / giorni / offset / ID), non con un file reale di fmscan.org; è tollerante, ma se il tuo file non viene riconosciuto mandami le prime righe.

## Novità 1.29.1 RC

- **Contratto di licenza nell'installer** (italiano e inglese, secondo la lingua scelta): va **accettato per proseguire** l'installazione. Contenuto: licenza d'uso gratuita; il software **può essere copiato e ridistribuito citando l'autore (IU4JNR)**; prodotto **indipendente, senza endorsement né sponsorizzazione** dei marchi citati (FlexRadio, SmartSDR, Maestro, DAX, SDRplay, SDRconnect, AetherSDR, ExpertSDR/TCI, Microsoft/Windows, GitHub, Wikipedia, dati EiBi, cty.dat, dumphfdl, emittenti radio); servizi di terzi; uso conforme alla legge; **disclaimer e warranty**; limitazione di responsabilità. I testi sono in `installer/License_IT.txt` e `License_EN.txt` e vengono copiati anche nella cartella del programma. Durante gli aggiornamenti automatici (installazione silenziosa) la pagina non compare.
- **La RC è offerta a tutti**: l'aggiornamento automatico la propone anche agli utenti delle versioni precedenti (restano escluse solo le beta).

## Novità 1.29 RC

- **Pulsanti MW e FM.** **MW** (subito dopo LF/NDB) porta il ricevitore sulle onde medie in **AM con filtro 8 kHz**. **FM** (l'ex pulsante RDS, solo SDRconnect, subito dopo MW) porta sulla banda FM con la decodifica RDS.
- **Schede MW e FM** subito dopo HF decoder, divise in due metà. **MW**: a sinistra le stazioni EiBi con scelta della **regione di ascolto** (EU/NA/SA/AF/ME/AS/OC, selezione multipla); a destra **logo** (cercato su Internet, con segnaposto), informazioni, **S-meter**, **S/N** e **SINPO** editabile; **Registra 20 s e invia rapporto**: audio in **MP3** e bozza email (l'MP3 va trascinato nella bozza dalla cartella che si apre). **FM**: stesso schema senza pulsanti di rapporto e con la **decodifica RDS** in basso.
- **Finestre di decodifica**: **linea di soglia trascinabile** (il traffico con segnale sotto la linea non viene mostrato: toglie i caratteri spuri) e casella **AFC** (CW e RTTY) dentro la finestra.
- **Autotune eliminato.**
- **Schede e Output staccabili**: tasto destro sul titolo di una scheda → *Stacca*; la **freccetta grigia** in alto a destra dell'Output (in basso a sinistra = stacca, in alto a destra = riaggancia) porta tutta la finestra Output in una finestra a sé.
- Limiti: loghi, bozza email, registrazione e S-meter provati solo con servizi/radio/segnali simulati.

## Novità 1.26

- **Mappa WSPR zoomabile**: la rotella del mouse ingrandisce e riduce (fino a ×24) con il **centro nel punto sotto il cursore** (il punto puntato resta fermo); trascinando con il tasto sinistro si sposta la vista. Pulsante **Reset** in alto a destra: torna alla mappa intera. Il testo in alto indica il fattore di zoom.
- **Pulsante GEN HF, nuovo comportamento.** Se il ricevitore è già in HF (sotto 30 MHz) con un altro modo (es. DSC, NAVTEX), la **frequenza e il modo restano** e si abilitano **tutti i modi HF con riconoscimento automatico** (il canale fisso DSC/NAVTEX viene lasciato). Solo con **SDRconnect**, se il ricevitore è **sopra 30 MHz**, oltre ai modi porta anche la frequenza su **8200 kHz USB**. Con SmartSDR/TCI sopra 30 MHz, o senza frequenza nota, resta il preset di prima (1503 kHz AM). Un secondo clic deseleziona come sempre.

## Novità 1.25

- **Tasto destro su un canale attivo** (scheda Canali attivi): menu con *Apri finestra di decodifica* (come prima) e, per i **soli segnali HF** (sotto 30 MHz), **Invia a HF decoder → Riquadro 1…4** (nel menu si vede cosa contiene ora ogni riquadro). Il segnale inviato resta nel riquadro scelto (non viene scalzato da segnali più forti), segue la deriva del canale e funziona con qualsiasi modo (anche RTTY, PSK, CW), non solo con i modi automatici della scheda.
- **Riquadri liberati dopo 60 secondi senza nuovo testo**: vale per tutti i riquadri, anche quelli inviati a mano. Se il testo riprende, il segnale ricompare (in un riquadro libero); un riquadro vuoto da 60 s dalla comparsa del segnale viene liberato lo stesso.

## Novità 1.24

- **EiBi (calendario delle emittenti broadcast in onde corte, eibispace.de).** Il file della stagione (`sked-b26.csv`, `sked-a27.csv`, …) si **scarica da solo** all'avvio, si **conserva** in `%APPDATA%\SDRMultimodeDecoder\eibi` e si usa anche offline; si riscarica se manca quello della stagione corrente (se la nuova stagione non è ancora pubblicata usa la precedente) o ha più di 2 settimane, al massimo ogni 6 ore. Restano i 2 file più recenti. Pulsante «Aggiorna il calendario EiBi ora» nelle Impostazioni.
- Dove compare il nome della stazione (nome, lingua, destinazione): accanto alla **frequenza del cursore** e a **Segnale** (sotto il VFO), sul **panadapter** (etichette azzurre sopra lo spettro, quando la banda visibile è stretta, fino a 600 kHz), nella nuova colonna **Stazione (EiBi)** dei Canali attivi.
- **Impostazioni → Generale**: mostra EiBi sì/no; **emissioni mostrate «attive» (solo quelle in onda ora, UTC) o «tutte»** (anche le altre, con l'orario); scarto delle portanti fantasma.
- **Filtro antifalsi**: le portanti PSK/RTTY rilevate entro 1 kHz da un'emissione broadcast in onda non diventano canali. Non tocca i canali fissi NAVTEX/DSC né quelli aperti a mano.
- Il formato è stato scritto dalla documentazione che conosco del file EiBi (campi separati da `;`, `HHMM-HHMM`, giorni `1245`/`Mo-Fr`): le date di inizio/fine ambigue (es. `0301`) vengono ignorate. Non ho potuto scaricare il file vero da dove lavoro, quindi il primo scaricamento reale va controllato nel Log («EiBi: scaricato …»).

## Novità 1.23

- **Nuova scheda «HF decoder»**: quattro riquadri con i testi dei **4 segnali più forti** decodificati in NAVTEX, DSC, PACTOR, SITOR/AMTOR e Packet HF. Ogni riquadro ha l'intestazione (modo, frequenza, dB); un segnale resta nel suo riquadro finché è tra i 4 più forti, poi viene sostituito; un segnale non più ricevuto resta visibile 3 minuti. Il Packet HF non ha una misura di segnale: ha un valore nominale (compare se c'è un riquadro libero o più debole).
- **La scheda «ACARS/VDL2/Packet/RDS» si chiama «Aeronautical»** e mantiene la stessa configurazione (tabella e mappa HFDL); contiene ACARS, VDL2 e HFDL.
- **Nuova scheda «V/UHF decoder»** per **Packet** (AX.25/APRS V/U/SHF) e **RDS**.
- **WSPR diviso in due**: a sinistra le stazioni decodificate, a destra una **mappa sintetica** del mondo con le stazioni (colore = segnale, cerchio = ultimo ciclo di 2 minuti, linee dalla propria stazione, descrizione al passaggio del mouse con la distanza).

## Novità 1.22

- **Canali attivi: strisce di testo più lunghe.** Il testo decodificato mostrava solo gli ultimi 48 caratteri; ora il motore ne conserva 600 e la colonna mostra gli ultimi che stanno nella larghezza disponibile (colonna più larga, si allarga con la finestra).

## Novità 1.21

- La scheda **Decodifiche** si chiama ora **ACARS/VDL2/Packet/RDS** (in italiano e in inglese).

## Novità 1.20

- **NAVTEX / SITOR-B / AMTOR: testo finalmente corretto.** Il decoder si agganciava (FEC, 100% di caratteri validi, +40 dB) ma il testo era un miscuglio di lettere e simboli. Causa: l'ordine dei bit del carattere a 7 bit era invertito. Secondo ITU-R M.476 il primo bit trasmesso è il meno significativo del valore esadecimale (la A è `BBBYYYB`, α `BBBBYYY`, LTRS `YBYBBYB`, FIGS `YBBYBBY`); il decoder lo leggeva come più significativo. Tutti i codici 4:3 restano validi anche specchiati, quindi aggancio e validità non lo rivelavano, e i test usavano lo stesso errore nell'encoder. Ora il test `itu_bit_order` controlla i pattern B/Y della raccomandazione, indipendenti dall'encoder. Vale anche per l'AMTOR ARQ.

## Novità 1.19

- **NAVTEX: il canale fisso restava aperto solo 2 secondi.** Nel log della 1.18 la riga «Canale fisso NAVTEX … aperto» compariva ogni ~2 s: a ogni ricalcolo delle zone valide il canale veniva scartato e ricreato, quindi il decoder non accumulava mai bit e non poteva agganciarsi. Ora il canale fisso non viene più rimosso dal ricalcolo e si apre una volta sola; riprodotto in un test (senza la correzione fallisce).
- **NAVTEX: dial a frequenza assegnata − 1,7 kHz** (come il DSC), in USB, su SDRconnect e Flex/TCI: i due toni (±85 Hz) non cadono più sullo spike centrale dell'IQ.

## Novità 1.18

- NAVTEX e DSC: scegliendo la frequenza dal menu il programma apre un canale FSK fisso, indipendente dal rilevamento, e ogni 15 s scrive nel Log il livello e lo stato del decodificatore. Il preset NAVTEX non attiva più i falsi PSK31/PSK63.

## Novità 1.17

- HFDL multicanale: centro IQ spostato di 3 kHz in alto (a 192 kS/s, banda 8 MHz: 8905,4 kHz), così il canale superiore (8977 kHz) sta più all'interno della banda.

## Novità 1.16

- HFDL a 192 kHz (SmartSDR, AetherSDR, TCI): la banda 8 MHz ascolta ora 15 canali, compreso 8977 kHz (Reykjavik): parte utile della banda IQ dall'80% all'85%.

## Novità 1.15

- NAVTEX: i canali vicini a una frequenza NAVTEX non vengono più scartati come «RTTY senza testo» prima che si agganci la fase SITOR-B (log utente a 8416.5 kHz).

## Novità 1.14

- HFDL: canali con portanti simmetriche rispetto al centro (es. 8825 e 8977 kHz) non producono più lo stesso messaggio su due frequenze né un falso avviso «I/Q INVERTITI».
- Verificato con segnali HFDL reali su SmartSDR, AetherSDR, TCI e SDRconnect (300, 600, 1200 bit/s).

## Novità 1.13

- HFDL: il rilevamento non dipende più dal livello assoluto del flusso IQ (i server TCI normalizzati, RMS ~5e-4, non venivano rilevati).

## Novità 1.12

- «Registra 60 s del segnale HFDL» funziona (WAV in %APPDATA%\SDRMultimodeDecoder).
- TCI: il modo richiesto (USB) viene verificato e reinviato se il server lo cambia dopo il cambio di frequenza; il Log mostra i comandi TCI inviati.

## Novità 1.11

- HFDL multicanale confermato con SmartSDR su segnali reali (300 e 600 bit/s). Coda IQ più ampia; niente più messaggio «0 canali» durante la ricentratura.
- NAVTEX: canali più tollerati con segnale debole; il Log spiega perché un canale digitale viene scartato.

## Novità 1.10

- **GMDSS / DSC** in MF/HF (ITU-R M.493, 100 baud / 170 Hz) con menu a tendina **DSC** sulle frequenze assegnate (2187,5 – 16804,5 kHz). Provato solo con segnali sintetici.
- NAVTEX attiva anche RTTY (baud automatico) e il riconoscimento automatico del modo.
- La mappa HFDL compare solo con HFDL selezionato; la scheda si chiamava **Decodifiche** (dalla 1.21 **ACARS/VDL2/Packet/RDS**); eliminata la scheda Spot RBN.
- Meno segnali fantasma AMTOR/SITOR/NAVTEX (testo periodico o poche lettere plausibili: canale scartato).

## Novità 1.9
HFDL multicanale con canalizzatore FFT (circa 5 volte meno CPU), diagnostica per velocità e scostamento portante, mappa HFDL a destra della tabella.

## Novità 1.8
Spot DX: tolti il filtro *Banda* e la casella *Solo nuovi*.

## Novità 1.7
HFDL multicanale: due barre rosse sottili per ogni canale pubblicato sul panadapter e sul waterfall. Oscilloscopio RTTY (croce XY, spettro dei toni, indicatore di accordo) nella finestra di decodifica; etichetta *Segnale* con il tipo di emissione sotto il VFO (stima euristica); menu a tendina con colori leggibili.

## Novità 1.6 (interfaccia)
VFO modificabile in alto a destra, scala dBm e palette del panadapter/waterfall, pulsante Report bug, barra di stato con *by IU4JNR*, *Ham Band*, locatore predefinito JN64CD.

## SDRconnect e decoder VHF/UHF (v. 1.3)
Oltre a SmartSDR, AetherSDR e TCI, il ricevitore può essere **SDRconnect** (WebSocket API, di solito `127.0.0.1:5454`, con Full IQ abilitato). Solo con SDRconnect sono attivi e visibili ACARS, VDL2, RDS, Packet VHF e le bande V/U/SHF. Verificato soltanto con un server SDRconnect simulato, non con un ricevitore reale.
