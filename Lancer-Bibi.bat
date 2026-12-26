@echo off
cd /d "%~dp0"
if not exist ".bibi-venv\Scripts\python.exe" (
  py -3.12 -m venv .bibi-venv
  if errorlevel 1 goto :error
)
.bibi-venv\Scripts\python.exe -m pip install -r requirements-terminal.txt
if errorlevel 1 goto :error
.bibi-venv\Scripts\python.exe bibi.py
goto :end
:error
echo Installation impossible. Verifier que Python 3.12 est installe.
pause
:end
