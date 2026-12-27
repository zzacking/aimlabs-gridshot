@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PROJECT_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PROJECT_PYTHON%" (
    echo Project Python environment is missing. Follow the install steps in README.md.
    pause
    exit /b 1
)
"%PROJECT_PYTHON%" -X utf8 "%~dp0main.py" --practice %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
