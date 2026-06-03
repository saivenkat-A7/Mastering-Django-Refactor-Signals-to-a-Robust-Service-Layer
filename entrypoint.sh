#!/bin/sh
set -e

echo "Waiting for database to be ready..."
# The depends_on condition: service_healthy in docker-compose already handles
# this, but we add a belt-and-suspenders retry loop for robustness.
until python manage.py check --database default 2>/dev/null; do
  echo "Database not ready — retrying in 2 s..."
  sleep 2
done

echo "Running database migrations..."
python manage.py migrate --noinput

echo "Starting application server..."
exec gunicorn signal_project.wsgi:application \
  --bind 0.0.0.0:8000 \
  --workers 2 \
  --timeout 120
