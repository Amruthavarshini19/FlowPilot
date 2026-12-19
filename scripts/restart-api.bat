@echo off
cd /d "%~dp0.."
echo Restarting the API, worker and scheduler (re-reads .env and applies database changes)...
docker compose up -d --force-recreate api worker beat > logs\restart-api.log 2>&1
echo Done.
timeout /t 3 >nul
