"""Controllo release GitHub e aggiornamento (rete simulata)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from flexcw import updater as U


def rel(tag, exe=True, draft=False):
    a = [{"browser_download_url": U.ALLOWED_PREFIX + f"{tag}/Flex.MM.Dec.v.1.10.beta.exe"}] if exe else []
    return {"tag_name": tag, "draft": draft, "html_url": U.RELEASES_PAGE + "/tag/" + tag, "assets": a, "body": "note"}


def test_versions():
    assert U.parse_version("1.10 beta") == (1, 10, 0) and U.parse_version("v1.09-beta") == (1, 9, 0)
    assert U.is_newer("v1.10-beta", "1.09 beta") and not U.is_newer("v1.09-beta", "1.09 beta")
    assert not U.is_newer("v1.9-beta", "1.10 beta")          # 1.9 < 1.10 (confronto numerico, non testuale)
    assert not U.is_newer("boh", "1.09 beta")


def test_check():
    i = U.check_latest("1.0", lambda url: rel("v1.1"))
    assert i and i["version"] == "1.1" and i["url"].endswith(".exe"), i
    assert U.check_latest("1.1", lambda url: rel("v1.1")) is None
    assert U.check_latest("1.0", lambda url: rel("v1.1", draft=True)) is None
    assert U.check_latest("1.0", lambda url: rel("v1.1", exe=False))["url"] == ""
    bad = rel("v1.1"); bad["assets"][0]["browser_download_url"] = "https://evil.example/x.exe"
    assert U.check_latest("1.0", lambda url: bad)["url"] == ""      # solo asset di questo repository


def test_beta_releases_are_ignored():
    assert U.check_latest("1.0", lambda url: rel("v1.10-beta")) is None
    assert U.check_latest("1.0", lambda url: rel("v1.29-RC"))["version"] == "1.29" and U.check_latest("1.0", lambda url: rel("v1.29-RC")) is not None   # RC offerta a tutti
    assert U.check_latest("1.29", lambda url: rel("v1.29.1-RC"))["version"] == "1.29.1" and U.check_latest("1.29.1", lambda url: rel("v1.29.1-RC")) is None
    assert U.parse_version("1.29 RC") == (1, 29, 0) and U.is_newer("v1.30", "1.29 RC")
    pre = rel("v1.1"); pre["prerelease"] = True
    assert U.check_latest("1.0", lambda url: pre) is None
    assert U.check_latest("1.0", lambda url: rel("v1.1"))["version"] == "1.1"


def test_repo_name_case_and_rename():
    """Bug 1.30.11: nel programma il repository era scritto «MultiMode» e GitHub usa «Multimode»: l'installer veniva scartato
    e il pulsante Aggiorna apriva la pagina web."""
    for name in ("SDR-Multimode-decoder", "SDR-MultiMode-decoder", "sdr-multimode-decoder", "flexradio-multimode-decoder"):
        r = rel("v1.31"); r["assets"][0]["browser_download_url"] = f"https://github.com/IU4JNR/{name}/releases/download/v1.31/SDR.MM.Dec.v.1.31.exe"
        i = U.check_latest("1.30.11 RC", lambda url, r=r: r)
        assert i and i["url"].endswith("v.1.31.exe"), (name, i)
    for bad in ("http://github.com/IU4JNR/SDR-Multimode-decoder/releases/download/v1/x.exe", "https://github.com.evil.example/IU4JNR/SDR-Multimode-decoder/releases/download/v1/x.exe",
                "https://github.com/OTHER/SDR-Multimode-decoder/releases/download/v1/x.exe", "https://github.com/IU4JNR/SDR-Multimode-decoder/archive/x.exe"):
        assert not U.allowed_url(bad), bad
    assert U.is_newer("v1.31", "1.30.11 RC") and U.parse_version("1.31") == (1, 31, 0)


def test_download_refuses_foreign_url():
    try:
        U.download("https://evil.example/setup.exe")
    except ValueError:
        return
    raise AssertionError("download esterno accettato")


def test_args():
    a = U.installer_args("C:/x/setup.exe")
    assert "/UPDATE" in a and "/SILENT" in a


if __name__ == "__main__":
    for t in (test_versions, test_check, test_beta_releases_are_ignored, test_repo_name_case_and_rename, test_download_refuses_foreign_url, test_args):
        t(); print("ok ", t.__name__)
    print("OK")
