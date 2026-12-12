@echo off
setlocal
cd /d "%~dp0"
set "LAB_PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not exist "%LAB_PYTHON%" set "LAB_PYTHON=python"
"%LAB_PYTHON%" tools\run_docker_experiments.py --leave-running
if errorlevel 1 (
  echo Docker measurements did not finish. Read the result path above.
) else (
  set "LAB_REPORT_PYTHON=C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1210-742-0_26.1210.742.0_x64__3k8sg7r9htsxt\dependencies\python\python.exe"
  call :reports
  echo SUCCESS: retain the results for the final report.
)
pause
exit /b
:reports
if exist "%LAB_REPORT_PYTHON%" (
  "%LAB_REPORT_PYTHON%" tools\build_lab2_reports.py
) else (
  echo Raw results saved. Generate the reports with tools\build_lab2_reports.py using ReportLab.
)
exit /b
