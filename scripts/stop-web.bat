@echo off
cd /d "%~dp0.."
echo Stopping the web container so its files can be updated...
docker compose stop web > logs\stop-web.log 2>&1
echo Done.
timeout /t 3 >nul
