# Diagnóstico Nutricional del Café

Aplicación web (Django) que clasifica hojas de café con el **modelo de IA v4** (detector de hojas YOLO11m + ensamble de 5 clasificadores YOLO11m-cls, carpeta `modelos_v4/`) y, como respaldo, con los modelos anteriores (`cafe_ai_efficientnet_b0_v3_best.pth` y `cafe_ai_efficientnet_b2_campo_pro_best.pth`), guarda cada resultado por usuario y lo convierte en un **plan de nutrición del suelo y de la planta basado en los documentos técnicos oficiales de Cenicafé / Federación Nacional de Cafeteros**, con precios de insumos del DANE.

**Contenido:** [Puesta en marcha](#puesta-en-marcha) · [Configuración](#configuración-env) · [Funciones](#funciones) · [Base técnica](#base-técnica-cenicafé) · [Precios](#precios-de-insumos) · [**Seguridad**](#seguridad) · [Pruebas](#pruebas) · [Estructura](#estructura-del-proyecto) · [Límites](#límites)

---

## Puesta en marcha

Requisitos: Python 3.11 o superior.

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser      # usa una contraseña larga y única
python manage.py runserver
```

Abre `http://127.0.0.1:8000/login/` y usa `Crear usuario` para registrar tu cuenta. Si ya tenías datos, `migrate` sólo agrega campos y tablas nuevas; no borra nada.

La primera vez se crea solo el archivo `.secret_key` (clave de firma de sesiones). Si lo borras, las sesiones abiertas se cierran; no pasa nada más.

> `runserver` es para uso local. Para publicar en internet lee [Despliegue seguro](#despliegue-seguro-en-producción).

## Usar desde el celular

1. En el computador, doble clic en `iniciar_para_celular.bat`: muestra la dirección (por ejemplo `http://192.168.1.3:8000`).
2. Conecta el celular a la **misma red Wi-Fi** y abre esa dirección en el navegador. La primera vez Windows puede pedir
   permiso en el firewall: permítelo en redes privadas.
3. En «Nueva hoja», el botón **Tomar foto** abre la cámara trasera; las fotos grandes se reducen a 2.560 px antes de
   enviarse (suben rápido con datos móviles y nunca superan el límite de 8 MB).

**Sin internet:** el diagnóstico funciona, porque la IA corre en el computador, no en la nube. Basta con que el celular
y el computador estén en la misma red (un router o el punto de acceso del propio computador, sin internet). Chart.js y
Leaflet van incluidos en `static/vendor`. Lo único que necesita internet es el mapa satelital, el clima (Open-Meteo) y los
precios del DANE; si no hay, la app lo avisa y usa las épocas de Cenicafé (AT424).

**Instalarla como aplicación:** el navegador ofrece «Agregar a la pantalla de inicio» (manifiesto e íconos incluidos).
El modo aplicación completo con service worker (abre aunque se caiga la red y muestra la página «sin conexión») exige
HTTPS o `localhost`: en la red local por `http://` funciona igual pero como página web.

**Foto sin hoja:** si el detector de v4 no encuentra ninguna hoja (o con EfficientNet la foto no tiene ningún tono de
hoja), no se inventa un diagnóstico: aparece el aviso «No se detectó una hoja» y se puede probar con otra foto.

## Modelo de IA v4

Desde octubre de 2026 el diagnóstico usa por defecto el sistema v4 entrenado en `C:\cafe_ai\v4` (ver su `RESULTADOS.md`):

1. **Detector de hojas** (`modelos_v4/leaf_detector.pt`, YOLO11m): encuentra cada hoja de la foto (hoja suelta o mata completa).
2. **Clasificador** (`modelos_v4/cls/s1_f0..f4.pt`, 5 × YOLO11m-cls a 448 px): ensamble de los cinco modelos y promedio de 8 vistas (TTA).
3. **Nivel de confianza calibrado**: `alta` (prob ≥ 0,999; 157 de 158 aciertos en hojas nunca vistas), `media` (0,95–0,999; 86–92 %) y `baja` (< 0,95; ~60 %).
4. **Modo planta**: con varias hojas, el diagnóstico de la planta es la media geométrica de sus probabilidades; la página del diagnóstico dibuja la caja de cada hoja.

Exactitud honesta (validación agrupada por hoja física): **86,6 %** en 9 clases y **78,4 %** en deficiencias.

Cómo leer las cifras (todas salen de hojas fotografiadas en condiciones controladas, no de fincas reales):

- **78,4 %** es la validación cruzada: 475 de 606 fotos con deficiencia. **78,0 %** (96 de 123) es el fold bloqueado, un conjunto aparte; en el fold bloqueado, además, 89 de 90 hojas sanas y 185 de 213 en las nueve clases (86,9 %). Los «78,1 %» y «90 de 90» de versiones anteriores eran un error de redondeo y de transcripción; el archivo `reports/locked_nat.csv` es la fuente.
- **157 de 158** es el nivel `alta` sumando tres conjuntos del fold bloqueado: hojas naturales (21 de 21), composiciones (33 de 34) y escenas sintéticas (103 de 103). Solo los 21 de 21 son fotos reales de hojas.
- Los intervalos de confianza del libro son bootstrap agrupado por hoja; `generar_evidencia_ia` usa intervalos de Wilson, más estrechos.

Las versiones EfficientNet reportaban 85–94 %, pero esas cifras estaban infladas por fuga de datos.

**Instalación** (una sola vez): doble clic en `instalar_y_probar_v4.bat`, o bien

```powershell
python -m pip install -r requirements.txt   # agrega ultralytics
python manage.py migrate                    # agrega los campos nivel_confianza y detalle_ia
python manage.py probar_v4 foto.jpg --modo hoja
```

- Si `ultralytics` o la carpeta `modelos_v4` no están, la app sigue funcionando con los modelos EfficientNet (respaldo automático).
- Usa la GPU si PyTorch tiene CUDA; si no, la CPU. En CPU cada hoja tarda unos segundos; `CAFE_V4_TTA=0` en `.env` apaga el TTA (más rápido; los niveles se calibraron con TTA).
- `CAFE_V4_DIR` permite apuntar a otra carpeta de pesos. Cada `.pt` se verifica contra `modelos.sha256` antes de cargarse (Ultralytics usa pickle).
- Limitación: la exactitud en fotos reales de campo con deficiencia confirmada aún no se ha medido.


## Configuración (`.env`)

Copia `.env.example` como `.env`. Todo es opcional en tu equipo; en producción define al menos las marcadas con ★.

| Variable | Por defecto | Qué hace |
|---|---|---|
| `DJANGO_SECRET_KEY` ★ | se genera en `.secret_key` | Clave secreta (≥ 40 caracteres aleatorios) |
| `DJANGO_DEBUG` | `0` | `1` sólo para depurar en tu equipo |
| `DJANGO_ALLOWED_HOSTS` ★ | `localhost,127.0.0.1` | Dominios que puede servir la app |
| `DJANGO_HTTPS` ★ | `0` | `1` detrás de HTTPS: cookies seguras, redirección y HSTS |
| `DJANGO_CSRF_ORIGINS` | vacío | Orígenes HTTPS de confianza (`https://cafe.midominio.co`) |
| `DJANGO_PROXY` | `0` | `1` sólo si un proxy propio añade `X-Forwarded-*` |
| `DJANGO_REGISTRO_ABIERTO` ★ | `1` | `0` cierra el registro público |
| `DJANGO_ADMIN_URL` ★ | `admin/` | Ruta del panel de administración |
| `DJANGO_SESION_HORAS` | `12` | Duración de la sesión |
| `GOOGLE_MAPS_API_KEY`, `ARCGIS_API_KEY`, `GEOCODER_PAIS` | vacío / `CO` | Búsqueda de direcciones (opcional) |

## Funciones

- **Guía de nutrición desde el inicio** (`/guia/`): análisis de suelo, germinador, almácigo (sustrato, fósforo, calculadora de bolsas), hoyo de siembra (cal ajustada al tamaño del hoyo y materia orgánica), levante por edad (gramos por planta a los 2, 6, 10, 14 y 18 meses con fechas), paso a producción, producción, zoca, síntomas y análisis foliar, y una lista de lo que Cenicafé no ha podido demostrar. Se personaliza con el suelo, la densidad y la fecha de siembra de la finca.
- **Plan nutricional anual** (`/fincas/<id>/nutricion/`): dosis por lote tomadas de las tablas de Cenicafé según el análisis de suelo y ajustadas por densidad y sombra (producción) o por edad (levante y zoca); mezcla de fertilizantes simples al menor costo; calendario según la lluvia histórica; ventana de aplicación de 7 días; registro en bitácora; orden de trabajo en PDF.
- **Análisis de suelo**: interpretación con los rangos de Cenicafé (pH, materia orgánica, P, S, K, Ca, Mg, Al, B, Fe, Mn, Zn, CICE y saturación de aluminio), relaciones entre bases y encalado por pH y calcio.
- **Diagnóstico de hojas con IA**: confianza, segunda posibilidad, severidad, causa probable y plan de corrección con dosis oficiales (sin fertilización foliar, que Cenicafé no respalda). Estados *En proceso*, *Tratamiento insuficiente* y *Problema resuelto*, fotos de seguimiento y reporte PDF.
- **Modo agrónomo**: el agrónomo confirma, corrige o descarta cada diagnóstico. `python manage.py exportar_validaciones` los exporta a CSV (sin fotos ni datos personales: solo altitud, variedad, etapa y un identificador anónimo de la finca) para armar una base validada por zona y variedad.
- **Fincas**: ubicación en mapa, lotes, variedad, altitud, densidad, sombra, etapa y fecha de siembra.
- **Mis precios**: precios oficiales del DANE o estimados, que cada usuario puede cambiar por insumo.

Rutas: `/panel/`, `/subir/`, `/historial/`, `/fincas/`, `/nutricion/`, `/guia/`, `/media/…` (fotos privadas) y el panel de administración (`/admin/` por defecto).

## Base técnica (Cenicafé)

En Colombia no existe una norma legal que fije dosis de fertilizante para café; la referencia técnica oficial es la que publica Cenicafé. Todas las cifras salen de:

| Clave | Documento |
|---|---|
| BT32 | Boletín Técnico 32 · *Fertilidad del suelo y nutrición del café en Colombia* (Sadeghian, 2008) |
| MC2013 | *Manual del cafetero colombiano*, tomo 2, cap. «Nutrición de cafetales» (2013) |
| LIB2022 | *Nutrición del café. Consideraciones para el manejo de la fertilidad del suelo* (2022) |
| AT423 / AT424 | Avances Técnicos 423 y 424 · fertilización en levante y en producción (2012) |
| AT466 | Avance Técnico 466 · la acidez del suelo (2016) |
| AT478 | Avance Técnico 478 · síntomas de deficiencias nutricionales (2017) |
| REV71 / REV73 | Revista Cenicafé 71(1) y 73(1) · corrección de la acidez y calidad de enmiendas |
| VAL | Boletín Técnico 1 · deficiencias minerales en el cafeto (Valencia) |

Todo vive en [`diagnostico/cenicafe.py`](diagnostico/cenicafe.py): rangos del análisis de suelo, dosis por etapa, tablas de cal y factores de sombra y densidad; cada tabla cita su documento. [`diagnostico/tests.py`](diagnostico/tests.py) verifica los valores contra las tablas publicadas.

## Precios de insumos

Salen del **DANE · SIPSA-I** (precios de insumos agropecuarios, publicados en datos.gov.co): la app toma la mediana nacional por kilo de los últimos 3 meses publicados y la guarda en la base de datos.

- **Con internet**: se actualizan solos al abrir el plan cuando tienen más de 30 días, con el botón «Actualizar precios ahora» o con `python manage.py actualizar_precios`.
- **Sin internet**: se muestran estimados (SIPSA-I 2025, oct–dic) y el plan avisa que se actualizarán cuando haya conexión.
- **Mis precios**: cada usuario puede fijar el precio por kg de cada insumo; vacío = referencia. Sus precios no se tocan al actualizar los del DANE.
- El DANE publica con meses de rezago y no reporta kieserita, sulfato de potasio ni bórax (esos usan un estimado). Son medianas nacionales, sin flete.

---

## Seguridad

> **Ninguna aplicación es «100 % segura».** Lo que sí se puede hacer, y se hizo aquí, es cerrar las vías de ataque conocidas, verificarlas con pruebas automáticas y documentar con honestidad lo que queda. Esta sección es el resultado de una auditoría completa del código (rutas, vistas, formularios, plantillas, subidas, configuración, dependencias y modelos de IA).

### Modelo de amenazas

| Quién | Qué intenta | Defensa principal |
|---|---|---|
| Visitante sin cuenta | Ver páginas o fotos privadas | Todas las rutas exigen sesión; `/media/` también |
| Usuario autenticado | Ver o modificar datos de **otro** usuario (IDOR) | Cada consulta filtra por dueño; ajeno = 404 |
| Atacante externo | Adivinar contraseñas, registrar cuentas en masa | Bloqueo tras 5 fallos, límite de registros, validadores de contraseña |
| Usuario malicioso | Subir un archivo que no es imagen (web shell, SVG con script, bomba de descompresión) | Validación del contenido real con Pillow, límites, nombre aleatorio |
| Página de terceros | Forzar acciones con tu sesión (CSRF), incrustar la app (clickjacking) | Token CSRF, `SameSite`, `X-Frame-Options: DENY` |
| Inyección de contenido | XSS desde nombres, notas o fotos | Escape automático de plantillas, CSP con nonce, sin `\|safe` |
| Cadena de suministro | Librería JS o modelo `.pth` alterado | Chart.js y Leaflet incluidos en `static/vendor` (verificados con su SHA-384 oficial), SHA-256 y `weights_only=True` en modelos |

### Controles implementados

**Autenticación y sesión**
- Contraseñas con los 4 validadores de Django y mínimo de 10 caracteres; almacenadas con PBKDF2.
- Inicio de sesión con **bloqueo temporal**: 5 fallos por usuario+IP (o 20 por IP) bloquean 15 minutos, incluso con la clave correcta (HTTP 429). Un acceso correcto reinicia el contador.
- Registro público con límite de 5 por hora y por IP, y **cerrable** con `DJANGO_REGISTRO_ABIERTO=0`.
- Cerrar sesión sólo por `POST`. Sesión de 12 h (configurable), cookies `HttpOnly` y `SameSite=Lax`; `Secure` y HSTS con `DJANGO_HTTPS=1`.
- Redirecciones `next` validadas por Django (sin redirección abierta).

**Control de acceso**
- Todas las vistas, salvo inicio de sesión y registro, llevan `@login_required` y consultan siempre con el usuario de la sesión (`get_object_or_404(..., usuario=request.user)`). Un recurso de otro usuario responde 404, igual que uno inexistente, para no revelar que existe.
- Los formularios sólo ofrecen fincas y lotes del propio usuario (no se puede asociar un diagnóstico a la finca de otro).
- El panel de administración exige `is_staff`; su ruta es configurable.
- **Fotos privadas**: `/media/…` ya no es público. Una vista verifica sesión y propiedad (diagnóstico, seguimiento o finca), bloquea rutas con `..`, sólo sirve imágenes y añade `Content-Security-Policy: sandbox`. Los archivos nuevos se guardan con nombre aleatorio (UUID), no adivinable.

**Entrada de datos**
- Imágenes: se valida el **contenido**, no el tipo que declara el navegador. Sólo JPEG/PNG/WebP, máximo 8 MB y 50 megapíxeles, mínimo 32 px, integridad verificada, y límite de Pillow contra bombas de descompresión.
- Todo acceso a datos usa el ORM (sin SQL crudo, `eval`, `exec`, `pickle` ni `subprocess` en el código de la app).
- Límites de petición: 2 MB de cuerpo, 500 campos.
- Límites de uso: 60 búsquedas de direcciones por minuto y usuario; 3 actualizaciones de precios cada 10 minutos.

**Navegador**
- `Content-Security-Policy` con **nonce** por petición: sin `unsafe-eval` ni `unsafe-inline` en scripts; `object-src 'none'`, `frame-ancestors 'none'`, `form-action 'self'`, `connect-src 'self'`.
- Chart.js y Leaflet se sirven desde `static/vendor` (copias idénticas a las oficiales, verificadas con su SHA-384): sin scripts de terceros y la app funciona sin internet.
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy` (sin cámara, micrófono ni geolocalización) y `Cache-Control: no-store` en páginas con sesión.
- CSRF activo en todos los formularios y en las llamadas `fetch`.

**Configuración y secretos**
- Sin clave secreta en el código: variable de entorno o archivo `.secret_key` generado al azar. La app **se niega a arrancar** con una clave corta o la antigua `django-insecure-…`.
- `DEBUG` apagado por defecto; `ALLOWED_HOSTS` explícito. `.env`, `.secret_key`, `db.sqlite3`, `media/` y `logs/` están en `.gitignore`.
- Archivos estáticos servidos con WhiteNoise, por lo que la app funciona sin `DEBUG`.

**Modelos de IA**
- `torch.load(..., weights_only=True)`: un `.pth` manipulado no puede ejecutar código al cargarse (antes usaba `pickle` completo).
- `modelos.sha256` registra el SHA-256 de cada modelo; si un archivo no coincide, no se carga. Si reentrenas, actualiza esa lista con `sha256sum archivo.pth`.

**Servicios externos**
- Las URL externas son fijas (DANE, Open-Meteo, proveedores de mapas); ninguna se construye con texto del usuario, lo que descarta SSRF. La descarga del DANE tiene tope de 100 MB comprimido y 600 MB descomprimido.

**Registro de eventos**
- `logs/seguridad.log` (rotativo) anota inicios de sesión correctos y fallidos, bloqueos, registros, accesos a fotos denegados, modelos alterados y borrados de fincas y diagnósticos.

### Hallazgos de la auditoría

| # | Hallazgo | Gravedad | Estado |
|---|---|---|---|
| 1 | Clave secreta fija en el código fuente (`django-insecure-…`) | Alta | Corregido |
| 2 | `DEBUG = True` permanente (revela código, variables y rutas en los errores) | Alta | Corregido |
| 3 | Fotos de usuarios accesibles **sin sesión** por URL (`/media/…`), con el nombre original del archivo | Alta | Corregido |
| 4 | Subidas validadas sólo por el `content-type` que declara el cliente; sin límites de dimensiones | Media | Corregido |
| 5 | `torch.load(weights_only=False)`: ejecución de código si el `.pth` se altera | Media | Corregido |
| 6 | Sin validadores de contraseña (`AUTH_PASSWORD_VALIDATORS = []`) | Media | Corregido |
| 7 | Sin límite de intentos de inicio de sesión (fuerza bruta) ni de registros | Media | Corregido |
| 8 | Sin `Content-Security-Policy`; scripts de CDN sin integridad; script en línea sin nonce | Media | Corregido |
| 9 | Registro de usuarios siempre abierto y panel de administración en ruta fija | Baja | Corregido (configurable) |
| 10 | Endpoints costosos (geocodificación, descarga del DANE) sin límite de uso | Baja | Corregido |
| 11 | Descarga del DANE sin tope de tamaño (ZIP gigante) | Baja | Corregido |
| 12 | Sin registro de eventos de seguridad | Baja | Corregido |
| 13 | Control de acceso por usuario en las vistas, CSRF, escape de plantillas, ORM sin SQL crudo, `logout` por POST | — | Revisado: **correcto**; ahora cubierto por pruebas |
| 14 | `pip` 24.3 (herramienta de instalación) con vulnerabilidades conocidas; las librerías de la app no tienen ninguna según `pip-audit` | Baja | Actualiza con `python -m pip install --upgrade pip` |

### Riesgos residuales (lo que NO está cubierto)

Es importante saberlo para decidir cómo publicar la app:

- **Sin segundo factor (2FA) ni recuperación de contraseña por correo.** Un administrador cambia contraseñas desde el panel de administración.
- **SQLite y fotos sin cifrar en disco.** Quien tenga acceso al equipo o a las copias de seguridad lee todo. Usa cifrado de disco (BitLocker) y protege las copias.
- **Las fotos subidas antes de esta auditoría conservan su nombre original** (siguen siendo privadas, pero con un nombre más fácil de adivinar). Sólo las nuevas llevan nombre aleatorio.
- **Los límites de intentos viven en la memoria del proceso.** Con varios procesos o servidores no se comparten; para producción multiproceso configura una caché compartida (Redis).
- **Terceros.** Los navegadores cargan Chart.js y Leaflet desde `cdnjs.cloudflare.com`, la tipografía desde Google Fonts (sin SRI: las hojas de fuentes cambian) y los mosaicos del mapa desde ArcGIS; esos servicios ven la IP del usuario. Al buscar una dirección, el texto se envía a Esri, Photon, Nominatim (o Google si pones clave); las coordenadas de la finca van a Open-Meteo. Si eso es un problema de privacidad, aloja las librerías localmente y desactiva el mapa.
- **La CSP permite estilos en línea** (`style-src 'unsafe-inline'`) porque la interfaz usa atributos `style`. Los scripts sí están restringidos.
- Un **superusuario** puede ver todas las fotos y datos (es lo esperable de un administrador).
- La IA clasifica imágenes; no se defiende de «imágenes adversarias» diseñadas para engañar al modelo.
- Los registros de seguridad no se envían a ningún sistema de alertas.

### Despliegue seguro (en producción)

1. Sirve la app con un servidor real detrás de **HTTPS** (por ejemplo Waitress o Gunicorn con Nginx o Caddy), nunca con `runserver`.
2. En `.env` o en el entorno del servidor:
   ```
   DJANGO_SECRET_KEY=<clave aleatoria de 64+ caracteres>
   DJANGO_DEBUG=0
   DJANGO_ALLOWED_HOSTS=cafe.midominio.co
   DJANGO_CSRF_ORIGINS=https://cafe.midominio.co
   DJANGO_HTTPS=1
   DJANGO_PROXY=1            # sólo si el proxy añade X-Forwarded-For y X-Forwarded-Proto
   DJANGO_REGISTRO_ABIERTO=0 # cuando ya estén creadas las cuentas
   DJANGO_ADMIN_URL=gestion-x7k2q/
   ```
3. `python manage.py collectstatic --noinput` y `python manage.py check --deploy` (debe terminar sin advertencias).
4. Permisos: la carpeta del proyecto, `db.sqlite3`, `media/`, `.env` y `.secret_key` legibles sólo por el usuario del servicio; haz copias de seguridad cifradas de `db.sqlite3` y `media/`.
5. Actualiza dependencias con regularidad y revisa vulnerabilidades: `python -m pip install pip-audit` y luego `python -m pip_audit`.
6. Revisa `logs/seguridad.log`: muchos «login bloqueado» o «acceso a media denegado» indican un intento de ataque.

### Cómo verificar la seguridad tú mismo

```powershell
python manage.py test diagnostico.tests_seguridad -v 2   # pruebas de ataque simulado
python manage.py check --deploy                          # con las variables de producción puestas
```

Las pruebas de [`diagnostico/tests_seguridad.py`](diagnostico/tests_seguridad.py) comprueban, entre otras cosas: que **cada ruta privada** redirige al login sin sesión; que un usuario recibe 404 en **todas** las rutas de otro (GET y POST); que las fotos sólo las ve su dueño y que `../` no sale de la carpeta; que se rechazan PHP, SVG, ejecutables y archivos truncados disfrazados de imagen; el bloqueo de fuerza bruta; la CSP, el nonce y el SRI; que el CSRF es obligatorio; que un `<script>` en el nombre de una finca se escapa; y que un modelo alterado no se carga. Además se comprobó que las pruebas fallan si se desactiva el control de dueño.

### ¿Encontraste una vulnerabilidad?

No la publiques en un lugar abierto: avisa a quien administre la instalación, rota `DJANGO_SECRET_KEY` si sospechas que se filtró (cierra todas las sesiones) y revisa `logs/seguridad.log`.

---

## Pruebas y auditoría

```powershell
python manage.py test diagnostico    # toda la batería (240 pruebas)
python manage.py auditar             # auditoría con informe por requisito → AUDITORIA_RESULTADOS.md
```

Las pruebas cubren las tablas de Cenicafé (producción, levante, zoca, encalado), el plan nutricional, la guía, los precios y la seguridad.

**Auditoría completa** ([AUDITORIA.md](AUDITORIA.md)): 41 requisitos (19 funcionales, 16 no funcionales, 6 restricciones) derivados de la aplicación, con criterio de aceptación y norma de referencia (ISO/IEC 25010, OWASP Top 10 / ASVS, WCAG 2.1 AA, Ley 1581 de 2012, Cenicafé). 111 pruebas automáticas (`diagnostico/tests_auditoria.py`) cubren seguridad, funcionalidad, restricciones, fiabilidad sin internet, rendimiento, accesibilidad, exactitud agronómica, privacidad y mantenibilidad; cada una declara qué requisito verifica y el informe incluye la matriz de trazabilidad. Resultado de la última ejecución: [AUDITORIA_RESULTADOS.md](AUDITORIA_RESULTADOS.md) (111/111, 41/41 requisitos).

Hallazgos corregidos: rangos validados sólo en el navegador (ahora también en el servidor), fotos que quedaban en disco al borrar registros, precios fuera de rango ajustados en silencio. Además se hizo mutación manual (se rompieron 10 controles a propósito y la auditoría los detecta). Lo que **no** se puede automatizar (pentest externo, validación por un agrónomo, modelo con fotos nuevas, usabilidad con caficultores) está listado en la sección 7 de AUDITORIA.md.

Tras actualizar el código, aplica la migración nueva: `python manage.py migrate`.

## Estructura del proyecto

```
cafe_project/            configuración de Django (settings, urls)
diagnostico/
  cenicafe.py            tablas y reglas oficiales de Cenicafé (única fuente de cifras)
  agronomia.py           interpretación de suelo, encalado y corrección de deficiencias
  nutricion.py           plan anual: dosis, mezcla de menor costo, calendario, clima
  ciclo.py               contenido y cálculos de la guía desde el inicio
  precios.py             precios DANE SIPSA-I con respaldo estimado
  seguridad.py           CSP, límites de intentos, login seguro, medios privados, integridad de modelos
  subidas.py             validación y nombres seguros de imágenes
  inference.py           modelos de IA: despacho entre v4 y EfficientNet
  ia_v4.py               motor v4 (detector + ensamble YOLO11, TTA, niveles de confianza)
  views.py / urls.py     vistas y rutas
  auditoria.py           requisitos (RF/RNF/RS) y decorador @cubre
  limpieza.py            borra las fotos del disco al borrar registros
  tests.py, tests_seguridad.py, tests_auditoria.py
templates/, static/      interfaz
modelos_v4/              pesos del modelo v4 y final_config.json
modelos.sha256           huellas SHA-256 de los modelos (.pth y .pt)
```

## Límites

Las recomendaciones son orientativas y no reemplazan a un ingeniero agrónomo; confirma siempre una deficiencia con análisis de suelo y de tejido antes de aplicar. El plan calcula una etapa por finca: si renuevas por quintas, registra cada lote renovado como una finca aparte o ajusta la etapa con tu extensionista.
