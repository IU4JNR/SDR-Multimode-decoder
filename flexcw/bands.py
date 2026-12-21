"""Bandplan per banda e calcolo delle finestre di decodifica.

Tutte le frequenze del bandplan sono in kHz. Le finestre di decodifica che escono da qui
sono in Hz e stanno SEMPRE dentro il bandplan: nessuna modalita' puo' superarlo.
"""

# Limiti predefiniti (kHz) della parte CW di ogni banda
DEFAULT_PLAN = {
    "160m": [1800.0, 1850.0],
    "80m": [3500.0, 3570.0],
    "40m": [7000.0, 7070.0],
    "30m": [10100.0, 10140.0],
    "20m": [14000.0, 14070.0],
    "17m": [18068.0, 18120.0],
    "15m": [21000.0, 21080.0],
    "12m": [24890.0, 24920.0],
    "10m": [28000.0, 28300.0],
}
# Intervalli "larghi" selezionabili: attivi solo se scelti (cfg.wide_band). Dentro l'intervallo si decodifica
# tutto cio' che cade nella finestra IQ attorno alla frequenza di SDRconnect.
EXTRA_PLAN = {
    "GEN HF": [0.0, 30000.0],          # 0 - 30 MHz
    "V/U/SHF": [30000.0, 2000000.0],   # 30 - 2000 MHz
    "LF/NDB": [10.0, 500.0],           # 10 - 500 kHz: radiofari (NDB) e LF, identificativi di 2-4 caratteri ripetuti
    "MW": [530.0, 1710.0],             # onde medie: ascolto in AM (filtro 8 kHz), nessun decoder
}
# Frequenza (kHz) e modo dello slice scelti dal pulsante
EXTRA_PRESET = {"GEN HF": (1503.0, "AM"), "LF/NDB": (300.0, "USB"), "MW": (1008.0, "AM")}
EXTRA_START = {"GEN HF": 1503.0, "V/U/SHF": 145000.0, "LF/NDB": 300.0, "MW": 1008.0}    # frequenza (kHz) a cui si va scegliendo l'intervallo
DEFAULT_PLAN.update({b: list(v) for b, v in EXTRA_PLAN.items()})
BAND_ORDER = list(DEFAULT_PLAN)

# Limiti predefiniti (kHz) per RTTY/PSK: sono una proposta (zone digitali usuali), modificabili
DEFAULT_DIGITAL_PLAN = {
    "160m": [1838.0, 1843.0],
    "80m": [3570.0, 3600.0],
    "40m": [7035.0, 7060.0],
    "30m": [10100.0, 10150.0],
    "20m": [14070.0, 14099.0],
    "17m": [18095.0, 18109.0],
    "15m": [21070.0, 21110.0],
    "12m": [24910.0, 24929.0],
    "10m": [28070.0, 28150.0],
}
DEFAULT_DIGITAL_PLAN.update({b: list(v) for b, v in EXTRA_PLAN.items()})

# Estremi "larghi" delle bande radioamatoriali (kHz): servono solo per assegnare la banda
# ai nominativi importati da un log ADIF.
WIDE_BANDS = {
    "160m": (1800.0, 2000.0), "80m": (3500.0, 4000.0), "60m": (5250.0, 5450.0),
    "40m": (7000.0, 7300.0), "30m": (10100.0, 10150.0), "20m": (14000.0, 14350.0),
    "17m": (18068.0, 18168.0), "15m": (21000.0, 21450.0), "12m": (24890.0, 24990.0),
    "10m": (28000.0, 29700.0), "6m": (50000.0, 54000.0),
}

MODE_BANDPLAN = "bandplan"      # tutto il bandplan della banda
MODE_SEGMENT = "segment"        # un segmento scelto dall'utente per banda (dentro il bandplan)
MODE_SLICE = "slice"            # intorno agli slice della radio (dentro il bandplan)
MODES = (MODE_BANDPLAN, MODE_SEGMENT, MODE_SLICE)
MODE_LABELS = {
    MODE_BANDPLAN: "Bandplan",
    MODE_SEGMENT: "Segmento",
    MODE_SLICE: "Intorno allo slice",
}


def default_plan():
    return {b: list(v) for b, v in DEFAULT_PLAN.items()}


def default_dig_plan():
    return {b: list(v) for b, v in DEFAULT_DIGITAL_PLAN.items()}


def clean_plan(plan, base=None):
    """Valida un bandplan {banda: [da, a]} (kHz). Le bande mancanti riprendono i valori predefiniti."""
    out = default_plan() if base is None else {b: list(v) for b, v in base.items()}
    for band, lim in (plan or {}).items():
        if band not in out:
            continue
        try:
            lo, hi = float(lim[0]), float(lim[1])
        except (TypeError, ValueError, IndexError):
            raise ValueError(f"Bandplan {band}: valori non validi")
        if not (0 <= lo < hi):
            raise ValueError(f"Bandplan {band}: 'da' deve essere minore di 'a'")
        out[band] = [lo, hi]
    return out


def eff_plan(cfg, plan):
    """Bandplan effettivo: le bande ordinarie piu' l'intervallo largo (GEN HF, V/U/SHF) solo se scelto."""
    wide = getattr(cfg, "wide_band", "")
    return {b: v for b, v in plan.items() if b not in EXTRA_PLAN or b == wide}


def decode_plan(cfg, plan):
    """Piano usato per le finestre di decodifica. Con GEN HF vale solo l'intervallo 0-30 MHz intero:
    ne' i limiti delle bande radioamatoriali ne' il piano digitale delle singole bande."""
    wide = getattr(cfg, "wide_band", "")
    if wide == "GEN HF":
        return {"GEN HF": list(EXTRA_PLAN["GEN HF"])}
    return eff_plan(cfg, plan)


def band_of(freq_khz, plan):
    """Banda del bandplan che contiene la frequenza (kHz), oppure None."""
    for band, (lo, hi) in plan.items():
        if lo <= freq_khz <= hi:
            return band
    return None


def wide_band_of(freq_khz):
    for band, (lo, hi) in WIDE_BANDS.items():
        if lo <= freq_khz <= hi:
            return band
    return None


def in_plan(freq_khz, plan):
    return band_of(freq_khz, plan) is not None


def _intersect(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return (lo, hi) if lo < hi else None


def _merge(ranges):
    out = []
    for lo, hi in sorted(ranges):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def decode_ranges(cfg, center_hz, fs, slice_freqs_hz=(), plan=None, segments=True):
    """Finestre di decodifica [(da_Hz, a_Hz)] dentro la finestra IQ e dentro il bandplan.

    Restituisce (ranges, nota). Con una lista vuota non si decodifica nulla.
    `plan` seleziona il bandplan (CW per default); per i modi digitali si passa quello digitale.
    """
    plan = decode_plan(cfg, cfg.bandplan if plan is None else plan)
    win = (center_hz - fs / 2.0, center_hz + fs / 2.0)
    mode = cfg.decode_mode
    note = ""
    parts = []
    # 1) il bandplan, sempre, e' il limite massimo
    plan_hz = {}
    for band, (lo, hi) in plan.items():
        seg = _intersect((lo * 1e3, hi * 1e3), win)
        if seg:
            plan_hz[band] = seg
    if mode == MODE_SEGMENT and segments:
        for band, seg in plan_hz.items():
            custom = cfg.segments.get(band)
            if custom:
                c = _intersect((float(custom[0]) * 1e3, float(custom[1]) * 1e3), seg)
                if c:
                    parts.append(c)
            else:
                parts.append(seg)
    elif mode == MODE_SLICE:
        span = max(0.1, float(cfg.slice_span)) * 1e3
        for f in slice_freqs_hz:
            for seg in plan_hz.values():
                c = _intersect((f - span, f + span), seg)
                if c:
                    parts.append(c)
        if not parts:
            parts = list(plan_hz.values())
            note = "nessuno slice nel bandplan: uso il bandplan"
    else:
        parts = list(plan_hz.values())
    if not parts and not plan_hz:
        note = "fuori dal bandplan: nessuna decodifica"
    return _merge(parts), note


def describe_ranges(ranges):
    if not ranges:
        return "nessuna"
    return " + ".join(f"{lo / 1e3:.1f}-{hi / 1e3:.1f} kHz" for lo, hi in ranges)


def pan_center_for(band, plan, fs_hz):
    """Centro (Hz) del panadapter per vedere il bandplan della banda con la finestra IQ data."""
    lo, hi = plan[band][0] * 1e3, plan[band][1] * 1e3
    if band in EXTRA_PLAN:
        return min(max(EXTRA_START[band] * 1e3, lo + fs_hz / 2.0), hi - fs_hz / 2.0)
    if hi - lo <= fs_hz * 0.92:
        return (lo + hi) / 2.0
    return lo + fs_hz * 0.48


def mode_on(cfg, name):
    """Modo attivo: acceso a mano oppure perche' il riconoscimento automatico li prova tutti."""
    return bool(getattr(cfg, "mode_auto", False) or getattr(cfg, "mode_" + name, name == "cw"))


def digital_on(cfg):
    return any(mode_on(cfg, k) for k in ("rtty", "psk31", "psk63", "amtor", "pactor")) or bool(getattr(cfg, "mode_dsc", False))


def wide_stale(wb, center_hz):
    """True se la banda larga memorizzata (MW, LF/NDB, V/U/SHF) non corrisponde piu' al centro del panadapter: l'utente
    ha spostato il ricevitore (dalla radio o dal VFO) senza deselezionare il preset. In tal caso va ignorata: altrimenti
    resterebbe spenta ogni decodifica (nessun nominativo in banda radioamatoriale)."""
    if not wb or not center_hz:
        return False
    if wb == "MW":
        return center_hz > 2.5e6
    if wb == "LF/NDB":
        return center_hz > 1.0e6
    if wb == "V/U/SHF":
        return center_hz < 30e6
    return False


def all_ranges(cfg, center_hz, fs, slice_freqs_hz=()):
    """(finestre CW, finestre digitali, nota). Ogni modo resta dentro il proprio bandplan.

    In V/U/SHF (e con ACARS / VDL2 / RDS) la decodifica CW/RTTY/PSK del bandplan non e' operativa: lavorano solo i
    decoder a larga banda. Il bandplan vale quando si selezionano le bande radioamatoriali (160-10 m) o GEN HF."""
    wb = getattr(cfg, "wide_band", "")
    if wide_stale(wb, center_hz):
        wb = ""                                            # preset non piu' valido (ricevitore spostato altrove)
    if wb == "V/U/SHF" or (not wb and center_hz >= 30e6):
        return [], [], ""
    if wb == "MW":                                         # onde medie: solo ascolto, nessuna decodifica
        return [], [], ""
    cw, note = [], ""
    lf = wb == "LF/NDB"
    if mode_on(cfg, "cw"):
        cw, note = decode_ranges(cfg, center_hz, fs, slice_freqs_hz)
    dig = []
    if digital_on(cfg) and not lf:                       # 10-500 kHz: solo CW (idents dei radiofari)
        dig, n2 = decode_ranges(cfg, center_hz, fs, slice_freqs_hz, plan=cfg.bandplan_dig, segments=False)
        note = note or n2
    return cw, dig, note


def active_plan(cfg):
    """Bandplan che guida la scelta della banda: CW se attivo, altrimenti quello digitale."""
    return cfg.bandplan if mode_on(cfg, "cw") or not digital_on(cfg) else cfg.bandplan_dig


def mode_plan(cfg, mode):
    return cfg.bandplan if mode == "CW" else cfg.bandplan_dig


# frequenze NAVTEX (kHz): 518 internazionale (inglese), 490 (lingua locale), 4209.5 (tropicale), 424/486 (locali) e HF
NAVTEX_KHZ = (424.0, 486.0, 490.0, 518.0, 4209.5, 4210.0, 8416.5, 12579.0, 16806.5, 19680.5, 22376.0, 26100.5)


def navtex_of(freq_hz, tol_khz=0.35):
    """Frequenza NAVTEX piu' vicina entro tol_khz (kHz) oppure None."""
    k = freq_hz / 1000.0
    for f in NAVTEX_KHZ:
        if abs(k - f) <= tol_khz:
            return f
    return None
