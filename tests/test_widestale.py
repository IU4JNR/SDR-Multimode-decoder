"""Preset a banda larga (MW, LF/NDB, V/U/SHF) rimasto memorizzato dopo che il ricevitore e' stato spostato: va ignorato,
altrimenti non si decodificano piu' i nominativi in banda radioamatoriale."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["APPDATA"] = tempfile.mkdtemp()
from flexcw.config import Config
from flexcw import bands


def main():
    cfg = Config()
    cfg.mode_cw = True
    cfg.wide_band = ""
    cw, dig, _ = bands.all_ranges(cfg, 14_040_000.0, 192000.0, [14_040_000.0])
    assert cw, "20 m senza preset: il CW si decodifica"
    for wb in ("MW", "LF/NDB", "V/U/SHF"):
        cfg.wide_band = wb
        cw2, _, _ = bands.all_ranges(cfg, 14_040_000.0, 192000.0, [14_040_000.0])
        assert cw2 == cw, (wb, cw2, cw)                              # preset scaduto: stesso risultato che senza preset
    cfg.wide_band = "MW"
    assert bands.all_ranges(cfg, 1_008_000.0, 192000.0, [1_008_000.0]) == ([], [], "")           # in MW davvero: nessun decoder
    cfg.wide_band = "V/U/SHF"
    assert bands.all_ranges(cfg, 144_800_000.0, 192000.0, []) == ([], [], "")
    assert bands.wide_stale("MW", 14e6) and not bands.wide_stale("MW", 1.008e6) and not bands.wide_stale("GEN HF", 14e6)
    assert bands.wide_stale("LF/NDB", 14e6) and not bands.wide_stale("LF/NDB", 300e3) and bands.wide_stale("V/U/SHF", 14e6)
    assert not bands.wide_stale("", 14e6) and not bands.wide_stale("MW", 0)
    print("OK")


main()
