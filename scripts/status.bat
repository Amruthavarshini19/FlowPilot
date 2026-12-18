@echo off
cd /d "%~dp0.."
echo Status %date% %time% > logs\status.log
docker version --format "Docker {{.Server.Version}}" >> logs\status.log 2>&1
docker compose ps -a >> logs\status.log 2>&1
docker compose logs --tail 60 --no-color >> logs\status.log 2>&1
echo Saved to logs\status.log
timeout /t 3 >nul
