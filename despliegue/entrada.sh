#!/bin/sh
# Arranque en Hugging Face Spaces: prepara la base de datos y lanza gunicorn.
set -e
# Hugging Face define SPACE_HOST (usuario-space.hf.space): se usa como dominio permitido.
if [ -n "$SPACE_HOST" ]; then
    export DJANGO_ALLOWED_HOSTS="${DJANGO_ALLOWED_HOSTS:-$SPACE_HOST,localhost,127.0.0.1}"
    export DJANGO_CSRF_ORIGINS="${DJANGO_CSRF_ORIGINS:-https://$SPACE_HOST}"
fi
python manage.py migrate --noinput
python manage.py collectstatic --noinput

# Cuenta de administrador opcional (variables secretas del Space)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" || true
fi

exec gunicorn cafe_project.wsgi:application --bind 0.0.0.0:7860 --workers 1 --threads 4 --timeout 180
