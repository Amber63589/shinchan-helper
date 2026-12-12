@echo off
cd /d "%~dp0"
set "PYW=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe"
if exist "%PYW%" (
    start "" "%PYW%" "web_ui.py" %*
    exit /b 0
)
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "web_ui.py" %*
    exit /b 0
)
start "" python "web_ui.py" %*
exit /b 0
