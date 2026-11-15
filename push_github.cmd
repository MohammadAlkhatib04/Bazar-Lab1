@echo off
setlocal
cd /d "%~dp0"
set "LAB_GIT=C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1112-737-0_26.1112.737.0_x64__3k8sg7r9htsxt\dependencies\native\git\cmd\git.exe"
if not exist "%LAB_GIT%" (
  echo Git runtime not found. Install Git for Windows or update LAB_GIT in this file.
  pause
  exit /b 1
)
echo Uploading Bazar-Lab1 with all existing commits...
echo Complete the GitHub sign-in in Chrome if prompted.
"%LAB_GIT%" push -u origin main > docs\github_push.txt 2>&1
if errorlevel 1 goto failed
type docs\github_push.txt
"%LAB_GIT%" add docs/github_push.txt
"%LAB_GIT%" diff --cached --quiet -- docs/github_push.txt
if errorlevel 1 (
  "%LAB_GIT%" commit -m "Record successful GitHub publication"
  if errorlevel 1 goto failed
  "%LAB_GIT%" push origin main
  if errorlevel 1 goto failed
)
echo.
echo SUCCESS: https://github.com/MohammadAlkhatib04/Bazar-Lab1
pause
exit /b 0
:failed
type docs\github_push.txt
echo Upload did not complete. Keep this window open for review.
pause
exit /b 1
