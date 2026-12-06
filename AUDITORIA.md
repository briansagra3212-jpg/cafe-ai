# Auditoría de Café AI

Documento maestro de la auditoría: qué se auditó, con qué criterios, qué se encontró y cómo repetirla. Los resultados de la
última ejecución están en [`AUDITORIA_RESULTADOS.md`](AUDITORIA_RESULTADOS.md) (se regenera con `python manage.py auditar`).

> **Alcance honesto.** Esta auditoría es técnica y automatizable: revisa el código, la configuración y el comportamiento
> de la aplicación con ~110 pruebas. No sustituye una prueba de penetración externa, una validación agronómica por un
> ingeniero agrónomo, ni una validación del modelo con fotos nuevas de campo; esas están en la
> [lista de verificaciones manuales](#7-verificaciones-manuales-pendientes-no-automatizables).

## 1. Qué es la aplicación (y por qué importa para auditarla)

Café AI es una aplicación web Django para productores de café. Sube una foto de una hoja, dos familias de modelos de IA
(EfficientNet y YOLO11 + ensamble) la clasifican y la aplicación la convierte en un plan de nutrición basado en
Cenicafé, con precios del DANE.

| Elemento | Detalle | Riesgo principal |
|---|---|---|
| Actores | Productor (usuario autenticado), administrador (staff), visitante anónimo | Que un productor vea datos de otro |
| Datos sensibles | Fotos de cultivos, ubicación de fincas, análisis de suelo, costos y precios, credenciales | Confidencialidad y privacidad (Ley 1581 de 2012) |
| Entradas no confiables | Fotos, formularios, parámetros de URL, respuestas de servicios externos, archivos de modelos y de datos del DANE | Archivos maliciosos, inyección, cadena de suministro |
| Decisiones con consecuencias | Dosis de fertilizante y cal (dinero y daño al suelo si son erróneas) | Exactitud agronómica y honestidad de las cifras |
| Dependencias externas | DANE/datos.gov.co, Open-Meteo, proveedores de mapas y de direcciones, CDN de fuentes | Disponibilidad sin internet; fuga de datos a terceros |
| Entorno | Sirve en un equipo local y se usa también desde el celular (PWA) | Operación sin conexión, cabeceras, HTTPS |

**Fronteras de confianza:** navegador ↔ servidor Django; servidor ↔ archivos subidos y modelos en disco; servidor ↔ internet
(DANE, clima, mapas); administrador ↔ panel de administración.

## 2. Metodología y normas de referencia

| Marco | Uso en esta auditoría |
|---|---|
| **ISO/IEC 25010** (calidad del producto) | Estructura de los requisitos funcionales y no funcionales: adecuación funcional, fiabilidad, seguridad, usabilidad, eficiencia, mantenibilidad, portabilidad |
| **IEEE 830 / ISO/IEC/IEEE 29148** | Redacción de requisitos con criterio de aceptación verificable |
| **ISO/IEC/IEEE 29119** | Diseño de pruebas: caja negra (HTTP), caja blanca (análisis estático del código), basadas en propiedades (fuzz con semilla fija), mutación manual |
| **OWASP Top 10 (2021)** | A01 control de acceso · A02 criptografía · A03 inyección · A04 diseño inseguro · A05 configuración · A06 componentes · A07 autenticación · A08 integridad · A09 registro · A10 SSRF |
| **OWASP ASVS nivel 1** | Lista de controles mínimos de verificación (V2 autenticación, V3 sesiones, V4 acceso, V5 validación, V7 registro, V12 archivos, V14 configuración) |
| **WCAG 2.1 AA (básico)** | Idioma, título, etiquetas, texto alternativo, estructura de encabezados |
| **Ley 1581 de 2012 (Habeas Data)** | Privacidad: qué datos se guardan, a quién se envían y cómo se borran (no es asesoría legal) |
| **Cenicafé / FNC** | Fuente de verdad de las cifras agronómicas (ver `README.md`) |

Técnicas aplicadas:
1. **Derivación de requisitos** desde las rutas, modelos y vistas reales (no desde la intención).
2. **Pruebas de caja negra** con el cliente HTTP de Django: cada ruta con y sin sesión, con otro usuario, con entradas hostiles.
3. **Análisis estático** del código y las plantillas: construcciones peligrosas, secretos en el repositorio, archivos estáticos faltantes, variables de entorno sin documentar.
4. **Pruebas basadas en propiedades**: 60 combinaciones aleatorias de suelo, etapa, densidad y sombra comprueban invariantes (dosis ≥ 0, la mezcla cubre la dosis, sin errores).
5. **Simulación de fallos**: sin internet, servicios caídos, ZIP corrupto o gigante, modelo ausente, imagen corrupta.
6. **Mutación manual**: se rompe a propósito un control y se comprueba que la auditoría lo detecta (sección 6).
7. **Medición**: tiempo de respuesta y número de consultas SQL con datos realistas (36 lotes, 60 diagnósticos).

## 3. Requisitos funcionales

| ID | Categoría | Requisito | Criterio de aceptación | Referencia |
|---|---|---|---|---|
| RF-01 | Cuentas | Registro, inicio y cierre de sesión | Un usuario puede registrarse (si el registro está abierto), entrar, salir y queda en su panel; los errores salen en español. | ISO 25010 · Adecuación funcional |
| RF-02 | Fincas | Gestión de fincas | Crear, ver, editar y eliminar fincas con área, lotes, densidad, sombra, etapa y fecha de siembra; los datos inválidos se rechazan en el servidor. | ISO 25010 · Corrección funcional |
| RF-03 | Fincas | Gestión de lotes | Nombrar un lote y cambiar su estado (sano, enfermo, curado); estados inválidos se ignoran. | ISO 25010 · Corrección funcional |
| RF-04 | Suelo | Análisis de suelo e interpretación (Cenicafé) | Registrar análisis por lote o general; cada parámetro se clasifica con los rangos de Cenicafé; valores imposibles se rechazan. | Cenicafé LIB2022 Tabla 54 |
| RF-05 | Diagnóstico IA | Diagnóstico de hoja por IA | Subir una foto produce un diagnóstico guardado con deficiencia, confianza, segunda opción y plan; sin hoja o con archivo inválido hay un mensaje claro, nunca un error 500. | ISO 25010 · Completitud funcional |
| RF-06 | Diagnóstico IA | Calidad de la foto | El sistema avisa si la foto es borrosa, oscura, sobreexpuesta o con reflejos. | ISO 25010 · Usabilidad |
| RF-07 | Diagnóstico IA | Muestra de varias hojas | Se pueden adjuntar hojas adicionales (máximo definido) y el resultado las combina. | ISO 25010 · Completitud funcional |
| RF-08 | Historial | Historial con búsqueda y filtros | El usuario ve sólo sus diagnósticos, filtrados por texto y estado; entradas con caracteres especiales no rompen la página. | ISO 25010 · Corrección funcional |
| RF-09 | Seguimiento | Seguimiento del tratamiento | Marcar pasos del cronograma, cambiar el estado, guardar notas, responder la verificación de campo y registrar aplicaciones. | ISO 25010 · Corrección funcional |
| RF-10 | Agronomía | Plan de manejo por deficiencia | Las dosis de corrección salen de las tablas de Cenicafé, sin fertilización foliar y con el manejo del pH para Fe y Mn. | Cenicafé AT478 |
| RF-11 | Agronomía | Plan nutricional anual | Calcula dosis por lote para producción, levante y zoca, mezcla de menor costo, calendario, registro en bitácora y orden de trabajo PDF. | Cenicafé BT32/AT423/AT424 |
| RF-12 | Agronomía | Guía de nutrición desde el inicio | Muestra todas las etapas (análisis, germinador, almácigo, hoyo, levante, producción, zoca) y las calculadoras con valores correctos. | Cenicafé BT32/LIB2022 |
| RF-13 | Precios | Precios oficiales, estimados y propios | Usa precios DANE si existen, estimados si no hay conexión (y lo avisa) y respeta los precios que fija el usuario. | DANE SIPSA-I |
| RF-14 | Costos | Bitácora de aplicaciones y costos | Registrar lo aplicado, su costo real y compararlo con lo planeado. | ISO 25010 · Corrección funcional |
| RF-15 | Reportes | Reportes PDF | El PDF del diagnóstico, del plan y de la evidencia del modelo se genera y sólo para su dueño. | ISO 25010 · Completitud funcional |
| RF-16 | Explicabilidad | Mapa de calor (Grad-CAM) | El mapa de calor sólo se entrega a su dueño y no rompe la página si no se puede generar. | ISO 25010 · Transparencia |
| RF-17 | Evidencia IA | Modo demostración y evidencia del modelo | La demostración y la evidencia se muestran con datos reales y no cuentan en el panel del cultivo. | ISO 25010 · Transparencia |
| RF-18 | Panel | Panel de control | Muestra métricas del usuario (nunca de otros) y funciona sin datos. | ISO 25010 · Corrección funcional |
| RF-19 | Móvil | Uso desde el celular y sin conexión | Manifiesto de aplicación instalable, service worker y página sin conexión disponibles sin sesión. | ISO 25010 · Portabilidad |

## 4. Requisitos no funcionales

| ID | Categoría | Requisito | Criterio de aceptación | Referencia |
|---|---|---|---|---|
| RNF-01 | Seguridad | Confidencialidad: aislamiento entre usuarios y fotos privadas | Ningún usuario ve, modifica ni borra datos o fotos de otro; sin sesión nada privado es accesible. | OWASP A01 · ASVS V4 |
| RNF-02 | Seguridad | Autenticación y sesiones | Bloqueo por fuerza bruta, contraseñas robustas, cookies HttpOnly/SameSite, sesión nueva al entrar y cerrada al salir. | OWASP A07 · ASVS V2/V3 |
| RNF-03 | Seguridad | Integridad y validación de entradas | CSRF obligatorio, subidas validadas por contenido, sin inyección SQL/XSS/plantillas y sin asignación masiva de campos. | OWASP A03/A04 · ASVS V5 |
| RNF-04 | Seguridad | Protección en el navegador | CSP con nonce, anti-clickjacking, nosniff, referrer, SRI y sin CORS abierto. | OWASP A05 · ASVS V14 |
| RNF-05 | Seguridad | Configuración segura y secretos | DEBUG apagado, clave propia, hosts explícitos, sin secretos ni datos en el repositorio, despliegue sin advertencias. | OWASP A05 · ASVS V14 |
| RNF-06 | Seguridad | Cadena de suministro y componentes | Modelos verificados por SHA-256, sin deserialización insegura ni ejecución de comandos, dependencias dentro de versiones seguras. | OWASP A06/A08 |
| RNF-07 | Seguridad | Registro y trazabilidad | Los eventos de seguridad quedan registrados y cada diagnóstico guarda la huella de la foto y del modelo. | OWASP A09 · ASVS V7 |
| RNF-08 | Seguridad | Servicios externos (SSRF) y límites de uso | Las URL externas son fijas; las consultas costosas tienen límite por usuario. | OWASP A10 · ASVS V12 |
| RNF-09 | Exactitud | Exactitud agronómica y honestidad de los datos | Las cifras coinciden con Cenicafé; no hay plazos, curvas ni cifras sin fuente; lo que es criterio del sistema se rotula. | Cenicafé · decisión del proyecto |
| RNF-10 | Fiabilidad | Tolerancia a fallos y operación sin internet | Sin internet o con servicios caídos, entrada corrupta o modelo ausente, la app responde con mensajes claros y valores de respaldo. | ISO 25010 · Tolerancia a fallos |
| RNF-11 | Rendimiento | Eficiencia: tiempos y consultas | Páginas principales responden en < 3 s con datos realistas y con un número acotado de consultas (sin N+1). | ISO 25010 · Comportamiento temporal |
| RNF-12 | Usabilidad | Accesibilidad y claridad de la interfaz | HTML con idioma, título, viewport, etiquetas en campos, texto alternativo, un solo h1 y sin ids duplicados. | WCAG 2.1 AA (básico) |
| RNF-13 | Mantenibilidad | Mantenibilidad y consistencia del proyecto | Sin migraciones pendientes, todas las rutas resuelven, todos los archivos estáticos existen y la configuración está documentada. | ISO 25010 · Mantenibilidad |
| RNF-14 | Datos | Integridad de datos y borrado | Borrados en cascada coherentes, sin archivos huérfanos de fotos borradas y restricciones únicas respetadas. | ISO 25010 · Integridad · privacidad |
| RNF-15 | Localización | Localización a Colombia | Idioma español, zona horaria America/Bogota, pesos colombianos y errores del sistema en español. | ISO 25010 · Adecuación |
| RNF-16 | Privacidad | Privacidad de los datos del productor | Las fotos y datos no se exponen; se informa qué se envía a terceros; el registro puede cerrarse. | Ley 1581 de 2012 (Habeas Data) |

## 5. Restricciones

| ID | Categoría | Requisito | Criterio de aceptación | Referencia |
|---|---|---|---|---|
| RS-01 | Subidas | Imágenes: JPEG/PNG/WebP, ≤ 8 MB, 32 px–50 MP | Cualquier otra cosa se rechaza. | OWASP ASVS V12 |
| RS-02 | Subidas | Máximo de hojas por muestra | Nunca se procesan más hojas que el máximo configurado. | Diseño |
| RS-03 | Datos | Rangos válidos de finca y suelo | Área 0,05–5.000 ha, densidad 500–12.000, lotes 1–36, pH 0–14, porcentajes 0–100, cantidades y precios no negativos. | Diseño · Cenicafé |
| RS-04 | Precios | Precios entre $50 y $500.000 por kg | Valores fuera de rango se descartan. | Diseño |
| RS-05 | Uso | Límites de uso | Registro 5/h, login 5 fallos/15 min, geocodificación 60/min, precios 3/10 min. | OWASP ASVS V11 |
| RS-06 | Agronomía | Una etapa por finca y aviso de límites | El plan avisa cuando el cultivo ya salió de la etapa o falta la fecha de siembra. | Diseño |

## 6. Resultados

### 6.1 Ejecución
`python manage.py auditar` ejecuta las pruebas, relaciona cada una con los requisitos que cubre y escribe
`AUDITORIA_RESULTADOS.md` con el estado de cada requisito, los fallos y la matriz de trazabilidad (requisito → prueba).
Una prueba sin requisito o un requisito sin prueba hacen fallar la auditoría (`test_cada_requisito_tiene_al_menos_una_prueba`).

### 6.2 Hallazgos de esta auditoría

| # | Hallazgo | Severidad | Requisito | Estado |
|---|---|---|---|---|
| A-01 | **Los rangos sólo se validaban en el navegador** (atributos HTML `min`/`max`). Una petición manipulada podía crear fincas con área negativa o densidad 0, coordenadas imposibles, un suelo con pH 99, o una aplicación con cantidad negativa | Media | RF-02, RF-04, RS-03 | **Corregido**: validadores en el modelo (área 0,05–5.000 ha, densidad 500–12.000, altitud ≤ 6.000, coordenadas, pH 0–14, porcentajes 0–100, cantidades ≥ 0, topes físicos por parámetro) + migración |
| A-02 | **Fotos huérfanas**: al borrar un diagnóstico, una hoja adicional, un seguimiento o una finca, el archivo seguía en el disco (y también el mapa de calor generado). Incumple el derecho de supresión | Media | RNF-14, RNF-16 | **Corregido**: señales que borran los archivos al confirmarse la transacción; también al reemplazar la foto de una finca |
| A-03 | Los precios fuera de rango se «ajustaban» en silencio al límite (un 10 se guardaba como 50) | Baja | RS-04 | **Corregido**: se descartan y se avisa al usuario |
| A-04 | `finca_detalle` hace ≈ 1,5 consultas por diagnóstico activo distinto (lote × deficiencia): con 36 lotes y 60 diagnósticos, ≈ 106 consultas (sigue < 3 s) | Baja | RNF-11 | **Observado, no corregido**: acotado por lotes × 8 deficiencias; presupuesto de 130 consultas en la prueba |
| A-05 | Los validadores de contraseña de Django aceptan contraseñas largas pero repetitivas (`aaaaaaaaaaaa`) | Baja | RNF-02 | **Riesgo aceptado**: mitigado por el bloqueo de intentos; se recomienda un gestor de contraseñas o 2FA |
| A-06 | Las primeras versiones de varias pruebas daban falsos positivos (p. ej. `model.eval()` de PyTorch detectado como `eval`, etiquetas envolventes de campos, ruta de admin) | — | — | **Corregido en las pruebas** para que la auditoría no dé falsas alarmas |

Controles que se verificaron **y estaban bien** (se conservan como pruebas de regresión): aislamiento entre usuarios en
las 17 rutas privadas (GET y POST), fotos privadas incluidas hojas adicionales y seguimientos, CSRF obligatorio, XSS
almacenado escapado en 12 páginas, inyección SQL inerte, redirección abierta y cabeceras inyectadas, bloqueo por fuerza
bruta, cabeceras y CSP con nonce, SRI, clave y DEBUG, ausencia de secretos y datos en el repositorio, modelos con
huella SHA-256, y operación sin internet.

### 6.3 Mutación manual: ¿la auditoría detecta un control roto?
Se rompió a propósito cada uno de estos controles y se ejecutaron las pruebas correspondientes. Un control «roto y no
detectado» sería una prueba que da falsa tranquilidad.

- IDOR en el detalle de un diagnóstico (se quita el filtro por usuario): DETECTADA ✅
- Fuerza bruta (el bloqueo nunca se activa): DETECTADA ✅
- Subidas (la validación de imagen no hace nada): DETECTADA ✅
- CSP (se permiten scripts en línea): DETECTADA ✅
- Borrado (las fotos quedan en disco): DETECTADA ✅
- Validación de finca (se quita el rango de la densidad): DETECTADA ✅
- Media privada (cualquiera con sesión ve cualquier foto): DETECTADA ✅
- Configuración (DEBUG encendido por defecto): **no detectada en la primera pasada** (el ejecutor de pruebas fuerza `DEBUG=False`); se añadió `test_debug_esta_apagado_por_defecto`, que arranca un proceso limpio, y ahora: DETECTADA ✅
- Dosis (el factor de sombra deja de aplicarse): DETECTADA ✅
- Precios (el precio propio se ignora): DETECTADA ✅

## 7. Verificaciones manuales pendientes (no automatizables)

| Verificación | Quién | Por qué no se automatiza |
|---|---|---|
| Prueba de penetración externa (fuzzing de red, escaneo con ZAP/Burp) antes de publicar en internet | Equipo de seguridad | Requiere un servidor desplegado y herramientas externas |
| Validar las dosis y el plan con un ingeniero agrónomo del Servicio de Extensión (3–5 casos reales de fincas) | Agrónomo | La exactitud frente a las tablas está automatizada; la pertinencia para una finca concreta no |
| Evaluar el modelo con fotos nuevas de campo de la región (matriz de confusión propia) | Autor del modelo | Las métricas del README salen del entrenamiento (≈ 78 % en deficiencias); no son una garantía en otras fincas |
| Pruebas de usabilidad con 3–5 caficultores reales (¿entienden el plan? ¿pueden tomar la foto?) | Equipo | Requiere personas |
| Accesibilidad con lector de pantalla (NVDA/TalkBack) y contraste en pleno sol | Equipo | Las pruebas automáticas cubren sólo la estructura |
| Compatibilidad: Chrome, Firefox, Safari iOS, Android de gama baja, red 3G | Equipo | Requiere dispositivos |
| Carga: 20 usuarios simultáneos con inferencia en CPU (los modelos YOLO son lentos sin GPU) | Equipo | Depende del hardware de despliegue |
| Copia de seguridad y restauración de `db.sqlite3` y `media/` (simulacro) | Administrador | Procedimiento operativo |
| Instalación limpia en un equipo nuevo siguiendo el README | Equipo | Valida la documentación |
| Revisión legal de la política de datos (Ley 1581): autorización del titular, finalidad, terceros | Asesor legal | No es una prueba técnica |

## 8. Criterios de salida (cuándo se considera aprobada)

1. `python manage.py auditar` termina sin fallos y con **todos los requisitos en «cumple»**.
2. `python manage.py check --deploy` sin advertencias con las variables de producción.
3. Ninguna mutación de la sección 6.3 queda sin detectar.
4. Los hallazgos de severidad Alta o Media están corregidos; los demás, corregidos o aceptados por escrito.
5. Las verificaciones manuales de la sección 7 tienen responsable y fecha antes de un despliegue público.

## 9. Cómo repetir y ampliar la auditoría

```powershell
python manage.py auditar                                   # informe completo en AUDITORIA_RESULTADOS.md
python manage.py test diagnostico.tests_auditoria -v 2     # sólo las pruebas, con detalle
python manage.py test diagnostico                          # toda la batería del proyecto
```

Para agregar un requisito: añádelo en `diagnostico/auditoria.py` (`REQUISITOS`), escribe una prueba decorada con
`@cubre("RF-xx")` en `diagnostico/tests_auditoria.py` y vuelve a ejecutar `auditar`.
