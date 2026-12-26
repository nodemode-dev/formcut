@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
python ..\setup\formsync.py --check
uvicorn app.main:app --reload --host 127.0.0.1 --port 8040 --timeout-graceful-shutdown 3
