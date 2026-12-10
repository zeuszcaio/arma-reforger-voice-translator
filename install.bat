@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Installing what Reforger Voice Translator needs ===
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% --version
if errorlevel 1 (
  echo.
  echo Python was not found. Install Python 3.12 from python.org
  echo and tick "Add python.exe to PATH" on the first screen.
  pause
  exit /b 1
)
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installation ERROR. Check the messages above.
  pause
  exit /b 1
)
echo.
echo Installing the extra speech detector (optional; if it fails the program still works)...
%PY% -m pip install --only-binary :all: webrtcvad-wheels >nul 2>nul
if errorlevel 1 (echo Extra detector not available for your Python. That's fine, the program uses the built-in detector.) else (echo Extra detector installed.)
echo.
echo Done! Now paste your key into groq_key.txt and open "Start Translator.bat".
pause
