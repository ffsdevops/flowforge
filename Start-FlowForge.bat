@echo off
cd /d "%~dp0"
if not exist .env (
 powershell.exe -NoProfile -Command "$t=Get-Content -Raw .env.example; foreach($k in 'local-development-only','local-demo-password','local-broker','local-monitor'){$t=$t.Replace($k,[guid]::NewGuid().ToString('N'))}; Set-Content -Path .env -Value $t -Encoding ascii"
 if errorlevel 1 goto failed
)
docker compose up -d --build --scale worker=2
if errorlevel 1 goto failed
for /L %%i in (1,1,60) do (
 curl.exe -fsS http://127.0.0.1:8000/api/v1/health >nul 2>nul && goto ready
 timeout /t 2 /nobreak >nul
)
:failed
echo Check Docker Desktop and docker compose logs.
pause
exit /b 1
:ready
start "" http://127.0.0.1:8000
