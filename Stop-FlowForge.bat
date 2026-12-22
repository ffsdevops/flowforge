@echo off
cd /d "%~dp0"
echo Stopping FlowForge and any optional monitoring services...
docker compose -f compose.yaml -f compose.monitoring.yaml stop
if errorlevel 1 (
 echo Could not stop all services. Check that the Docker engine is running.
 pause
 exit /b 1
)
echo Services stopped. Data volumes were preserved.
pause
