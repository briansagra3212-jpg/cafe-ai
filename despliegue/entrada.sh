#!/bin/sh
# Arranque en Hugging Face Spaces: prepara la base de datos y lanza gunicorn.
set -e
python manage.py migrate --noinput
python manage.py collectstatic --noinput

# Cuenta de administrador opcional (variables secretas del Space)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" || true
fi

exec gunicorn cafe_project.wsgi:application --bind 0.0.0.0:7860 --workers 1 --threads 4 --timeout 180
