"""Bande larghe GEN HF (0-30 MHz) e V/U/SHF (30-2000 MHz): attive solo se scelte."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flexcw.bands import (BAND_ORDER, EXTRA_PLAN, band_of, clean_plan, decode_ranges, default_dig_plan, default_plan,
                          eff_plan, pan_center_for)
from flexcw.config import Config


def test_defaults_and_validation():
    assert BAND_ORDER[-4:] == ["GEN HF", "V/U/SHF", "LF/NDB", "MW"]
    p = default_plan()
    assert p["GEN HF"] == [0.0, 30000.0] and p["V/U/SHF"] == [30000.0, 2000000.0]
    assert default_dig_plan()["GEN HF"] == [0.0, 30000.0]
    assert clean_plan({"GEN HF": [0, 20000]})["GEN HF"] == [0.0, 20000.0]


def test_only_when_selected():
    c = Config()
    fs = 192000
    # senza selezione: solo le bande ordinarie
    assert decode_ranges(c, 5_000_000.0, fs)[0] == []                 # 5 MHz: nessuna banda ordinaria
    assert band_of(5000.0, eff_plan(c, c.bandplan)) is None
    r, _ = decode_ranges(c, 14_050_000.0, fs)
    assert r and r[0][1] - r[0][0] <= 70000.0 + 1                     # limitato al bandplan 20m (14000-14070)
    # GEN HF scelto: tutta la finestra IQ, ovunque in 0-30 MHz
    c.wide_band = "GEN HF"
    r, _ = decode_ranges(c, 5_000_000.0, fs)
    assert r == [(5_000_000.0 - fs / 2, 5_000_000.0 + fs / 2)], r
    assert band_of(5000.0, eff_plan(c, c.bandplan)) == "GEN HF"
    assert band_of(14030.0, eff_plan(c, c.bandplan)) == "20m"         # le bande ordinarie hanno la precedenza
    assert decode_ranges(c, 145_000_000.0, fs)[0] == []               # V/U/SHF non e' attivo
    # V/U/SHF
    c.wide_band = "V/U/SHF"
    r, _ = decode_ranges(c, 145_000_000.0, fs)
    assert r == [(145_000_000.0 - fs / 2, 145_000_000.0 + fs / 2)]
    assert band_of(145500.0, eff_plan(c, c.bandplan)) == "V/U/SHF"
    # la banda larga non esce dai propri limiti (modificabili)
    c.bandplan["V/U/SHF"] = [145000.0, 146000.0]
    r, _ = decode_ranges(c, 145_000_000.0, fs)
    assert r == [(145_000_000.0, 145_096_000.0)], r


def test_center_and_config():
    p = default_plan()
    for b in EXTRA_PLAN:
        c = pan_center_for(b, p, 192000)
        assert p[b][0] * 1e3 <= c <= p[b][1] * 1e3
    cfg = Config()
    cfg.wide_band = "boh"
    cfg.sanitize()
    assert cfg.wide_band == ""
    cfg.mode_cw = False
    cfg.mode_rds = True
    cfg.sanitize()
    assert not cfg.mode_cw and not cfg.mode_rds          # RDS esiste solo con SDRconnect
    cfg.client = "sdrconnect"
    cfg.mode_rds = True
    cfg.sanitize()
    assert not cfg.mode_cw and cfg.mode_rds


def test_bandplan_decode_only_on_ham_bands():
    from flexcw.config import Config
    from flexcw.bands import all_ranges
    c = Config()
    cw, dig, _ = all_ranges(c, 14_050_000, 192000)
    assert cw and dig                               # banda radioamatoriale: decodifica nel bandplan
    c.wide_band = "V/U/SHF"
    cw, dig, note = all_ranges(c, 145_000_000, 192000)
    assert not cw and not dig and not note          # V/U/SHF: nessuna decodifica CW/RTTY/PSK, nessun messaggio
    c.wide_band = "GEN HF"
    cw, dig, _ = all_ranges(c, 14_050_000, 192000)
    assert cw                                       # GEN HF: tutta la finestra 0-30 MHz


TESTS = [test_bandplan_decode_only_on_ham_bands, test_defaults_and_validation, test_only_when_selected, test_center_and_config]
if __name__ == "__main__":
    for t in TESTS:
        t()
        print("ok ", t.__name__)
    print("OK")
