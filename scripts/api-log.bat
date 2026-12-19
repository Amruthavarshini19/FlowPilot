@echo off
cd /d "%~dp0.."
echo Saving the last lines of the API and worker logs...
docker compose logs --tail 800 --no-color api worker > logs\api.log 2>&1
echo Saved to logs\api.log
timeout /t 2 >nul
