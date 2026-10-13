@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Ejecutando las pruebas automaticas del aplicativo...
".venv\Scripts\python.exe" manage.py test diagnostico -v 2 > prueba_tests.txt 2>&1
type prueba_tests.txt | findstr /R /C:"^Ran" /C:"^OK" /C:"FAILED"
echo.
echo LISTO. Ya puedes cerrar esta ventana.
pause
