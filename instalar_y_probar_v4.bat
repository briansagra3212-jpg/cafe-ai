@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  Instalando la IA v4 en el aplicativo (puede tardar unos minutos)
echo ============================================================
".venv\Scripts\python.exe" -m pip install "ultralytics>=8.4,<9"
if errorlevel 1 goto error
echo.
echo ---- Actualizando la base de datos (agrega 2 campos, no borra nada)
".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 goto error
echo.
echo ---- Pruebas automaticas del aplicativo
".venv\Scripts\python.exe" manage.py test diagnostico > prueba_tests.txt 2>&1
type prueba_tests.txt | findstr /R /C:"^Ran" /C:"^OK" /C:"FAILED"
echo.
echo ---- Prueba real del modelo v4 con hojas del fold bloqueado (nunca vistas)
".venv\Scripts\python.exe" manage.py probar_v4 "C:\cafe_ai\datasets\CoLeaf\boron-B\boron-B\B (16).jpg" "C:\cafe_ai\datasets\CoLeaf\calcium-Ca\calcium-Ca\Ca (111).JPG" "C:\cafe_ai\datasets\CoLeaf\iron-Fe\iron-Fe\Fe (11).jpg" "C:\cafe_ai\datasets\CoLeaf\magnesium-Mg\magnesium-Mg\Mg (18).jpg" "C:\cafe_ai\datasets\CoLeaf\manganese-Mn\manganese-Mn\Mn (19).jpg" "C:\cafe_ai\datasets\CoLeaf\nitrogen-N\nitrogen-N\N (12).jpg" "C:\cafe_ai\datasets\CoLeaf\phosphorus-P\phosphorus-P\P (11).jpg" "C:\cafe_ai\datasets\CoLeaf\potasium-K\potasium-K\K (15).jpg" "C:\cafe_ai\datasets\CoffeeLeaf-CO\images\train\SANAS_ROCOLE_80.jpg" --modo hoja --json prueba_v4_hojas.json > prueba_v4.txt 2>&1
".venv\Scripts\python.exe" manage.py probar_v4 "C:\cafe_ai\test_images\planta_01.jpg" --modo planta --json prueba_v4_planta.json >> prueba_v4.txt 2>&1
type prueba_v4.txt
echo.
echo LISTO. Ya puedes cerrar esta ventana y avisarle a Claude.
pause
exit /b 0
:error
echo.
echo Hubo un error. Copia lo que aparece arriba y enviaselo a Claude.
pause
exit /b 1
