# SDR Multimode Decoder (SDR MM Dec v. 1.31)

Multimode decoder and skimmer for radio amateurs. It reads the IQ stream of your SDR receiver and decodes many signals at the same time, drawing the callsigns right on the panadapter. Works with **FlexRadio 6000/8000 (SmartSDR API + DAX IQ)**, **AetherSDR**, **TCI** and **SDRconnect (SDRplay)**.

> **Free software.** This program is and will remain free, with no limitation. The *Buy me a coffee* button is entirely optional.
> Italian version of this file: [README_IT.md](README_IT.md). Manuals (Italian and English, PDF and HTML) are in [`docs/`](docs) and in the in-app help.

## What it does

| Area | Features |
|---|---|
| **HF digital modes** | CW, RTTY (45.45/50/75/100 baud), PSK31/63, AMTOR/SITOR (FEC and ARQ), PACTOR-I, 300-baud HF Packet, with automatic mode recognition and AFC |
| **Spots** | Callsign recognition (CQ/DE/TEST context, similar-call check, master database), country flag, bearing and distance, DXCC status, ADIF import and ADIF/CSV export, DX cluster spots, spots on the panadapter |
| **Time Signals** (new in 1.31) | **DCF77** (77.5 kHz) and **MSF** (60 kHz): the buttons tune the receiver and the *Time Signals* tab shows decoded time and date, the minute's bits, quality and the offset from the PC clock |
| **Maritime decoder** | NAVTEX, DSC (GMDSS), PACTOR, SITOR/AMTOR and HF Packet in four live boxes |
| **Aeronautical** | HFDL on shortwave (single channel or several at once, with a world map), ACARS and VDL Mode 2 (SDRconnect) |
| **WSPR** | Exact dial menu, live table and world map |
| **MW and FM** | Station names from the EiBi schedule and from MWLIST data (downloaded by the user), station chooser when several broadcasters share a frequency, RDS on FM (SDRconnect) |
| **VHF/UHF** (SDRconnect only) | Packet AX.25 / APRS 1200 baud, RDS, ACARS, VDL2, bands up to 2 GHz |
| **Interface** | Dark theme, detachable tabs and Output window, English and Italian interface and help, automatic update |

## Quick start

1. Install `SDR MM Dec v. 1.31.exe` (Windows 10/11, x64). Allow the program in the Windows firewall when the installer proposes it (needed for the DAX IQ stream).
2. On the first start a *What's new* window is shown, then choose your receiver: **SmartSDR**, **AetherSDR**, **TCI** or **SDRconnect**.
   * SmartSDR: open at least one slice, press **Search** (or type the radio's IP) and **Connect**. The DAX IQ stream is created automatically.
   * SDRconnect: start the device, enable the WebSocket API and **Full IQ**, then press **Connect**.
3. Pick a band from **Ham Band**, or use **DCF77**, **MSF**, **LF/NDB**, **MW**, **GEN HF**. The Output follows the button you press (for example DCF77 and MSF open *Time Signals*, MW opens *MW*, a ham band opens *Active channels*).

### Time signals in short
* **DCF77** (Mainflingen, Germany) and **MSF** (Anthorn, UK) send one bit per second. The transmitted time describes the minute that starts at the **next** minute mark, so the first decode needs about two minutes and the status becomes *Synchronised* after two consecutive consistent minutes.
* The PC clock offset shown in the tab is only indicative: it includes the latency of the IQ stream.
* The receiver must be able to tune 60 or 77.5 kHz (SDRconnect devices do; the FLEX-6000/8000 series start at 30 kHz). A suitable antenna is needed.

## Updates

At start the program looks for a newer release on GitHub. If there is one, the **Update** button appears: one click downloads the installer, closes the program, installs the new version silently (settings are kept) and reopens it. Windows may ask for administrator confirmation.

## Verification status (please read)

The software has been verified with **simulated radios and servers and synthetic signals** only (test suite in `tests/`), apart from what users' logs have confirmed: HFDL, NAVTEX and AMTOR-FEC decoding on real signals. **DSC, DCF77 and MSF have not been confirmed on real signals.** The EiBi download, MWLIST download, station logos, the in-app update sequence on Windows and the S-meter have not been verified against the real services/hardware. Reports from real radios are very welcome (*Report bug* button or GitHub issues).

## Not available

Olivia, Contestia, DominoEX, Thor, DSC on VHF channel 70, VARA/VARAC (proprietary), DMR/C4FM/D-STAR. Winlink only over 300-baud HF packet. With Flex, AetherSDR and TCI the VHF/UHF decoders and the FM tab are hidden (they need SDRconnect).

## Medium-wave data and licensing

* EiBi (eibispace.de) is downloaded by the program on request.
* MWLIST data are © UKW/TV-Arbeitskreis e.V., for private non-commercial use. The program never ships them: the user signs in with their own account (Settings → General) or imports their own file. Read the site's terms before using them.

## Build

`build.bat` (Python 3.10+ and Inno Setup 6) or the GitHub workflow *Build SDR Multimode Decoder*: every push to `main` with a new version in `flexcw/__init__.py` creates the release with the installer and the manuals. Tests: `python tests/test_*.py` (backend) and `tests/gui_smoke_*.py` (GUI, need a display).

## Changelog

### 1.31 (final)
* **DCF77 and MSF** time-signal decoders with their own buttons and the **Time Signals** tab.
* Bar reordered: *Decoding* and *Filter* next to *Ham Band*, then DCF77, MSF, LF/NDB, MW, GEN HF.
* **Automatic update** that starts by itself and reopens the program (a repository-name case mismatch used to send users to GitHub instead).
* *What's new* window on the first start after an installation or update.
* English README; the version is no longer a release candidate.
* Missing English translations of the bar menus.

### 1.30 series (release candidates)
* MW list: MWLIST import/download merged with EiBi, station chooser, region selection and progress bar.
* *Maritime decoder* tab (formerly HF decoder); Output follows the buttons; V/UHF tab only with SDRconnect; detachable Output with a grey arrow.
* Resizable, scrollable Settings; coffee-cup *Buy me a coffee* button; fix for presets that blocked ham-band decoding.

### Earlier
1.29 introduced the MW and FM tabs and detachable tabs; 1.26 the new GEN HF behaviour; 1.24 the EiBi calendar; 1.23 the Maritime, Aeronautical, V/UHF and WSPR tabs; 1.4–1.6 HFDL and the HFDL map; 1.3 TCI, AetherSDR, SDRconnect and the update check. See the manuals' *What's new* table for every version.

**73 de IU4JNR**
