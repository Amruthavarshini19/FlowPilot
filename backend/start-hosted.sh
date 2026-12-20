#!/bin/sh
# Runs FlowPilot's whole backend in ONE container: for free hosting plans that offer a single web service
# (Render's free plan has no background workers). Locally, docker-compose runs these as separate services.
#   1. apply database migrations
#   2. the Celery worker with the scheduler built in (-B), using threads to stay within 512 MB of memory
#   3. the API on $PORT, trusting the proxy's forwarded headers (Vercel -> Render) for client IPs and HTTPS
# If either long-running process stops, the container exits and the host restarts it. Runs that were
# in progress are picked up again by the sweeper, because every step is saved in the database.
set -e
alembic upgrade head

celery -A app.worker.celery_app worker -B --pool threads --concurrency "${WORKER_CONCURRENCY:-4}" \
  --loglevel info --schedule /tmp/celerybeat-schedule &
WORKER=$!

uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*' \
  --timeout-graceful-shutdown 10 &
API=$!

trap 'kill -TERM $API $WORKER 2>/dev/null' TERM INT
# Exit as soon as either process exits.
while kill -0 $API 2>/dev/null && kill -0 $WORKER 2>/dev/null; do sleep 5; done
echo "A FlowPilot process stopped; exiting so the host restarts the service." >&2
kill -TERM $API $WORKER 2>/dev/null
wait
exit 1
