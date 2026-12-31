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
echo UI Motion Fusion - FredTalk - install or update
echo   1  Codex + /ui
echo   2  WorkBuddy
echo   3  Both + /ui  ^(one shared package^)
echo.
echo Optional solo tools only - no changes to host registration
echo   4  Offline check: real word timestamps ^(--words JSON^)
echo   5  Offline check: TXT or sentence SRT with local speech recognition
echo   6  Prepare missing tools for real word timestamps ^(asks first^)
echo   7  Prepare missing tools for TXT or sentence SRT ^(asks first^)
echo   Q  Cancel
choice /C 1234567Q /N /M "Select [1-7, Q]: "
if errorlevel 8 exit /b 0
if errorlevel 4 goto tools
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
if "%result%"=="0" echo To check video tools, reopen this menu and select 4 or 5.
pause
exit /b %result%

:tools
set "selection=%errorlevel%"
if "%selection%"=="4" set "options=check --no-asr"
if "%selection%"=="5" set "options=check"
if "%selection%"=="6" set "options=install --no-asr"
if "%selection%"=="7" set "options=install"
%runtime% -B -X utf8 "%~dp0scripts\solo_runtime.py" %options%
set "result=%errorlevel%"
pause
exit /b %result%

:cli
%runtime% -B -X utf8 "%~dp0install.py" %*
exit /b %errorlevel%
