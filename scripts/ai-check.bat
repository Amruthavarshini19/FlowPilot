@echo off
cd /d "%~dp0.."
docker compose exec -T api python -c "import json; from app.services import ai; print(json.dumps(ai.check()))" > logs\ai-check.log 2>&1
