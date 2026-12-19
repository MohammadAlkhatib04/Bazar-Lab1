@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" tools\publish_owner.py --include-integration
) else (
  python tools\publish_owner.py --include-integration
)
if errorlevel 1 (
  echo Publication stopped. No success is claimed. Review the output above.
) else (
  echo Owner publication finished and verified.
)
pause
