@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" tools\push_lab2.py
) else (
  python tools\push_lab2.py
)
if errorlevel 1 (
  echo Publication stopped. Review the output above.
) else (
  echo Lab 2 feature branch publication completed and verified.
)
pause
