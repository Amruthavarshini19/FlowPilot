@echo off
cd /d "%~dp0.."
echo Restarting the web container...
docker compose up -d --force-recreate web > logs\restart-web.log 2>&1
echo Done.
timeout /t 3 >nul
