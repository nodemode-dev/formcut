@echo off
cd /d "%~dp0"
set "FITS=import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)"
set "PY="
for %%C in ("py -3.13" "py -3.12" "py -3.11" "python") do if not defined PY %%~C -c "%FITS%" >nul 2>&1 && set "PY=%%~C"
if not defined PY (
  echo formcut needs Python 3.11, 3.12 or 3.13. Install one of them and run this again.
  exit /b 1
)
set "CLEAR="
if exist venv\Scripts\python.exe venv\Scripts\python.exe -c "%FITS%" >nul 2>&1 || set "CLEAR=--clear"
%PY% -m venv %CLEAR% venv || exit /b 1
call venv\Scripts\activate.bat || exit /b 1
python -m pip install --upgrade pip || exit /b 1
pip install -r requirements.txt || exit /b 1
python ..\setup\formsync.py || echo WARNING: formsync is not installed; everything but lining clips up by their sound works. Run python setup\formsync.py later.
exit /b 0
