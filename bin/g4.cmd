@echo off
rem Launcher of the "g4" manager: finds Python 3.10+ and runs scripts\managers\run.py g4.
rem Usage: g4 [args...]   (see "g4 --help")
set "RUN=%~dp0..\scripts\managers\run.py"
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepython
echo g4: Python 3.10+ not found; install it with: winget install Python.Python.3.12 1>&2
exit /b 2
:usepy
py -3 -I "%RUN%" g4 %*
exit /b %errorlevel%
:usepython
python -I "%RUN%" g4 %*
exit /b %errorlevel%
