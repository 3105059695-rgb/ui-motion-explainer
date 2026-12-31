@echo off
setlocal
set "runtime=python"
python -B -X utf8 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 goto ready
set "runtime=py -3"
py -3 -B -X utf8 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 goto ready
echo Python 3.10 or newer is required. See docs\install.md.
if "%~1"=="" pause
exit /b 1

:ready
if not "%~1"=="" goto cli
echo UI Motion Fusion - install or update
echo   1  Codex + /ui
echo   2  WorkBuddy
echo   3  Both + /ui  ^(one shared package^)
echo   Q  Cancel
choice /C 123Q /N /M "Select [1, 2, 3, Q]: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto both
if errorlevel 2 goto workbuddy
if not errorlevel 1 exit /b 1
set "options=--host codex --slash"
goto selected
:both
set "options=--host both --slash"
goto selected
:workbuddy
set "options=--host workbuddy"
:selected
%runtime% -B -X utf8 "%~dp0install.py" %options% --update --brief
set "result=%errorlevel%"
if "%result%"=="0" echo Open a new session and select ui-motion-fusion. See docs\install.md for details.
pause
exit /b %result%

:cli
%runtime% -B -X utf8 "%~dp0install.py" %*
exit /b %errorlevel%
