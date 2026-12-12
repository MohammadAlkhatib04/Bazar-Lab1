@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" tools\publish_mosab.py --include-integration
) else (
  python tools\publish_mosab.py --include-integration
)
if errorlevel 1 (
  echo Publication stopped. No success is claimed. Review the output above.
) else (
  echo Mosab publication finished and verified.
)
pause
