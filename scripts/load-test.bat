@echo off
cd /d "%~dp0.."
echo Running the FlowPilot load test (about a minute). Results go to logs\load-test.log
docker compose exec -T api python -m app.tools.loadtest --events 1000 --workflows 5 --concurrency 40 > logs\load-test.log 2>&1
echo Done.
