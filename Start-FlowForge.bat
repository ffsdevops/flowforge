@echo off
cd /d "%~dp0"
echo Checking Docker...
docker info --format "{{.ServerVersion}}"
if errorlevel 1 (
 echo Start Docker Desktop or Rancher Desktop with dockerd enabled, then retry.
 pause
 exit /b 1
)
if not exist .env (
 powershell.exe -NoProfile -Command "$t=Get-Content -Raw .env.example; foreach($k in 'local-development-only','local-demo-password','local-broker','local-monitor','local-worker','local-metrics'){$t=$t.Replace($k,[guid]::NewGuid().ToString('N'))}; Set-Content -Path .env -Value $t -Encoding ascii"
 if errorlevel 1 goto failed
)
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; foreach($name in 'WORKER_TOKEN','METRICS_TOKEN'){if(-not (Select-String -Quiet -Path .env -Pattern ('^\s*'+$name+'\s*='))){Add-Content -Path .env -Value ([Environment]::NewLine+$name+'='+[guid]::NewGuid().ToString('N')) -Encoding ascii}}"
if errorlevel 1 goto failed
echo Building FlowForge. The first run may take several minutes after image downloads.
docker compose --progress plain up -d --build --scale worker=2
if errorlevel 1 goto failed
echo Waiting for the API at http://127.0.0.1:8000 ...
for /L %%i in (1,1,60) do (
 curl.exe --noproxy "*" --max-time 2 -fsS http://127.0.0.1:8000/api/v1/health >nul 2>nul && goto ready
 timeout /t 2 /nobreak >nul
)
:failed
echo FlowForge could not start. Check the build output above and service status below.
docker compose ps -a
echo For more details run docker compose logs --tail 30 api db broker worker
pause
exit /b 1
:ready
echo Opening http://127.0.0.1:8000
start "" http://127.0.0.1:8000
