@echo off
REM Compila SDR Multimode Decoder e crea l'installer Windows.
REM Requisiti: Python 3.10+ (con tkinter, incluso nell'installer ufficiale) e Inno Setup 6.
setlocal
cd /d "%~dp0"

where python >nul 2>nul || (echo Python non trovato nel PATH. & exit /b 1)

if not exist .venv (
    python -m venv .venv || exit /b 1
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt || exit /b 1

echo.
echo === Test del motore DSP ===
python tests\test_dsp.py || (echo Test falliti. & exit /b 1)

echo.
echo === PyInstaller ===
if exist build rmdir /s /q build
if exist dist\SDRMultimodeDecoder rmdir /s /q dist\SDRMultimodeDecoder
pyinstaller --noconfirm --windowed --name SDRMultimodeDecoder --icon assets\icon.ico --collect-submodules flexcw SDRMultimodeDecoder.py || exit /b 1

echo.
echo === Inno Setup ===
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe
if "%ISCC%"=="" (
    echo Inno Setup 6 non trovato. Installalo da https://jrsoftware.org/isdl.php e rilancia.
    echo L'app portabile e' comunque in dist\SDRMultimodeDecoder\
    exit /b 1
)
"%ISCC%" installer\SDRMultimodeDecoder.iss || exit /b 1

echo.
echo Fatto: "dist\SDR MM Dec v. 1.30.10 RC.exe"
endlocal
