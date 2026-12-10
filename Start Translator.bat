@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (set "PY=py -3" & set "PYW=pyw -3") || (set "PY=python" & set "PYW=pythonw")
%PY% -c "import numpy, pyaudiowpatch, requests, deep_translator" >nul 2>nul
if errorlevel 1 (
  echo Some libraries are missing. Installing them now, only this once...
  call install.bat
)
rem Starts without a console window. The translator icon shows up next to the clock.
start "" %PYW% translator.py
