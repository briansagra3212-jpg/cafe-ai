@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Publica el aplicativo en internet (gratis) con Cloudflare Tunnel. Los datos quedan en este equipo.
set DJANGO_HTTPS=1
set DJANGO_PROXY=1
set DJANGO_ALLOWED_HOSTS=.trycloudflare.com,localhost,127.0.0.1
set DJANGO_CSRF_ORIGINS=https://*.trycloudflare.com
set CAFE_V4_TTA=0
".venv\Scripts\python.exe" manage.py migrate --noinput
".venv\Scripts\python.exe" manage.py collectstatic --noinput >nul
start "Servidor Cafe AI" /min ".venv\Scripts\python.exe" -m waitress --listen=127.0.0.1:8000 --threads=4 --channel-timeout=180 cafe_project.wsgi:application
echo.
echo Busca abajo la direccion https://....trycloudflare.com : ese es tu enlace publico.
echo Cierra esta ventana (y la del servidor) para dejar de publicarlo.
echo.
cloudflared tunnel --url http://127.0.0.1:8000
pause
