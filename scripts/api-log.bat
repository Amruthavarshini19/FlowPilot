@echo off
cd /d "%~dp0.."
echo Saving the last 800 lines of the API log...
docker compose logs --tail 800 --no-color api > logs\api.log 2>&1
echo Saved to logs\api.log
timeout /t 2 >nul
