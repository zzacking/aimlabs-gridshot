@echo off
setlocal
chcp 65001 >nul
"D:\my_python_training\.venv\Scripts\python.exe" -X utf8 "%~dp0main.py" -- %*
pause
