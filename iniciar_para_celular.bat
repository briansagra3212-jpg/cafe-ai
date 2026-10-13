@echo off
chcp 65001 >nul
cd /d "%~dp0"
for /f "usebackq delims=" %%i in (`".venv\Scripts\python.exe" manage.py ip_local`) do set IP_LOCAL=%%i
if "%IP_LOCAL%"=="" set IP_LOCAL=127.0.0.1
set DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,%IP_LOCAL%
echo ============================================================
echo  CAFE AI PARA EL CELULAR
echo.
echo  1. Conecta el celular a la MISMA red Wi-Fi que este computador.
echo  2. En el navegador del celular abre:
echo.
echo        http://%IP_LOCAL%:8000
echo.
echo  3. Si Windows pregunta por el firewall, permite el acceso en
echo     redes privadas.
echo.
echo  No hace falta internet para diagnosticar: la IA corre en este
echo  computador. Sin internet no cargan los mapas satelitales, el
echo  clima ni los precios del DANE.
echo.
echo  Cierra esta ventana para detener el aplicativo.
echo ============================================================
".venv\Scripts\python.exe" manage.py runserver 0.0.0.0:8000
pause
