#!/bin/bash
# Se ejecuta cada vez que el Codespace se enciende: deja la app sirviendo en el puerto 8000.
cd "$(dirname "$0")/.."
DOM="${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
export DJANGO_ALLOWED_HOSTS="$DOM,localhost,127.0.0.1"
export DJANGO_CSRF_ORIGINS="https://$DOM,http://localhost:8000,http://127.0.0.1:8000"
export DJANGO_HTTPS=1 DJANGO_PROXY=1 CAFE_V4_TTA=0
mkdir -p logs
python manage.py migrate --noinput >> logs/codespace.log 2>&1
python manage.py collectstatic --noinput >> logs/codespace.log 2>&1
pkill -f "gunicorn cafe_project" 2>/dev/null
nohup gunicorn cafe_project.wsgi:application --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 180 >> logs/codespace.log 2>&1 &
sleep 4
gh codespace ports visibility 8000:public -c "$CODESPACE_NAME" >> logs/codespace.log 2>&1 || true
echo "Cafe AI listo: https://$DOM"
