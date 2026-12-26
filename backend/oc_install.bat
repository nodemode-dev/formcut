@echo off
cd /d "%~dp0"
python -m venv venv
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || exit /b 1
python ..\setup\formsync.py || echo WARNING: formsync is not installed; everything but lining clips up by their sound works. Run python setup\formsync.py later.
exit /b 0
