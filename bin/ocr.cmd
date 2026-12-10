@echo off
rem Launcher of the "ocr" manager: finds Python 3.10+ and runs scripts\managers\run.py ocr.
rem Usage: ocr [args...]   (see "ocr --help")
set "RUN=%~dp0..\scripts\managers\run.py"
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepython
echo ocr: Python 3.10+ not found; install it with: winget install Python.Python.3.12 1>&2
exit /b 2
:usepy
py -3 -I "%RUN%" ocr %*
exit /b %errorlevel%
:usepython
python -I "%RUN%" ocr %*
exit /b %errorlevel%
