@echo off
setlocal
cd /d "%~dp0"
set "LAB_PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not exist "%LAB_PYTHON%" set "LAB_PYTHON=python"
"%LAB_PYTHON%" tools\check_integrated.py --http --output tmp\final-integrated-check.txt
set "LAB_TEST_RESULT=%ERRORLEVEL%"
type tmp\final-integrated-check.txt
if not "%LAB_TEST_RESULT%"=="0" (
  echo Checks failed. Child HTTP logs are in tmp\cluster-http.
  pause
  exit /b 1
)
echo SUCCESS: in-process and five-process HTTP checks passed.
echo Docker and measured cache-on/off benchmarks remain separate validation steps.
pause
