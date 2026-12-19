@echo off
cd /d "%~dp0.."
docker compose exec -T postgres psql -U flowpilot -d flowpilot -f - < scripts\db-check.sql > logs\db-check.log 2>&1
