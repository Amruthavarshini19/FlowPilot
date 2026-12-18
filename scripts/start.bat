@echo off
cd /d "%~dp0.."
if not exist .env copy .env.example .env >nul
echo Building and starting FlowPilot. The first run takes a few minutes...
echo Started %date% %time% > logs\startup.log
docker compose up --build -d >> logs\startup.log 2>&1
docker compose ps >> logs\startup.log 2>&1
echo.
echo Done. Open http://localhost:5173 (the web app may need another minute to install packages).
echo Output saved to logs\startup.log
pause
