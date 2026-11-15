@echo off
cd /d "%~dp0"
echo Checking Docker Desktop...
docker version
if errorlevel 1 goto docker_missing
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
