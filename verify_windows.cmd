@echo off
cd /d "%~dp0"
rem A new installation may not yet be on Explorer's inherited PATH.
set "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%ProgramFiles%\Docker\Docker\resources\bin;%PATH%"
echo Checking Docker Desktop...
docker version > docs\docker_environment.txt 2>&1
if errorlevel 1 goto docker_missing
type docs\docker_environment.txt
echo Building the three Linux services. The first download can take several minutes...
docker compose up --build -d --wait
if errorlevel 1 goto failed
docker compose ps > docs\docker_status.txt
python client.py search "distributed systems" > docs\docker_client_output.txt 2>&1
if errorlevel 1 goto failed
python client.py info 2 >> docs\docker_client_output.txt 2>&1
if errorlevel 1 goto failed
python client.py purchase 2 >> docs\docker_client_output.txt 2>&1
if errorlevel 1 goto failed
python client.py info 2 >> docs\docker_client_output.txt 2>&1
if errorlevel 1 goto failed
docker compose logs --no-color > docs\docker_output.txt 2>&1
echo Docker demonstration completed. Evidence is in docs.
pause
exit /b 0
:docker_missing
echo Start Docker Desktop with Linux containers and reopen this file.
pause
exit /b 1
:failed
echo Verification failed. Review the error above before submitting.
pause
exit /b 1
