@echo off
setlocal
set "RESULT=1"
cd /d "%~dp0" || goto wrong
if not exist compose.yaml goto wrong
if not exist api\main.py goto wrong

echo Checking the Docker engine...
docker info --format "{{.ServerVersion}}"
if errorlevel 1 goto dockerfail

echo.
echo Service status
docker compose ps -a
if errorlevel 1 goto composefail

set "PORT="
for /f "tokens=2 delims=:" %%P in ('docker compose port api 8000 2^>nul') do set "PORT=%%P"
if not defined PORT goto unmapped
set "URL=http://127.0.0.1:%PORT%"
echo Checking %URL%/api/v1/health ...
curl.exe --noproxy "*" -fsS --max-time 5 "%URL%/api/v1/health" | findstr /i "ok" >nul
if errorlevel 1 goto failed
echo The API is ready. If your browser does not open, visit %URL%
set "RESULT=0"
start "" "%URL%"
goto end

:unmapped
echo The API has no published port yet.
echo If no services are listed, check the original build window for progress or errors.
goto logs

:failed
echo The API did not return a healthy response.

:logs
echo Recent logs for each service
docker compose logs --no-color --tail 12 api db broker worker
echo Remove any credentials or private data before sharing these logs.
goto end

:wrong
echo Place this file next to Start-FlowForge.bat in the extracted project folder.
goto end

:dockerfail
echo Start Docker Desktop or Rancher Desktop with dockerd enabled.
echo Wait for the Docker engine to start, then run this check again.
goto end

:composefail
echo Check that Docker Compose v2 is installed and review the error above.

:end
echo.
echo Press any key to close this window.
pause >nul
exit /b %RESULT%
