# Informe de auditoría · Café AI

Generado el 14/10/2026 15:52 · `python manage.py auditar` · 125 s

## Resumen

- **Pruebas ejecutadas:** 111 · aprobadas 111 · fallidas 0 · omitidas 0
- **Requisitos:** 41 · cumplen 41 · no cumplen 0 · sin pruebas 0
- **Veredicto:** APROBADA: todos los requisitos verificados cumplen.

## Estado por requisito

| ID | Tipo | Categoría | Requisito | Pruebas | Estado |
|---|---|---|---|---:|---|
| RF-01 | Funcional | Cuentas | Registro, inicio y cierre de sesión | 3 | ✅ cumple |
| RF-02 | Funcional | Fincas | Gestión de fincas | 3 | ✅ cumple |
| RF-03 | Funcional | Fincas | Gestión de lotes | 2 | ✅ cumple |
| RF-04 | Funcional | Suelo | Análisis de suelo e interpretación (Cenicafé) | 3 | ✅ cumple |
| RF-05 | Funcional | Diagnóstico IA | Diagnóstico de hoja por IA | 4 | ✅ cumple |
| RF-06 | Funcional | Diagnóstico IA | Calidad de la foto | 1 | ✅ cumple |
| RF-07 | Funcional | Diagnóstico IA | Muestra de varias hojas | 2 | ✅ cumple |
| RF-08 | Funcional | Historial | Historial con búsqueda y filtros | 2 | ✅ cumple |
| RF-09 | Funcional | Seguimiento | Seguimiento del tratamiento | 4 | ✅ cumple |
| RF-10 | Funcional | Agronomía | Plan de manejo por deficiencia | 1 | ✅ cumple |
| RF-11 | Funcional | Agronomía | Plan nutricional anual | 2 | ✅ cumple |
| RF-12 | Funcional | Agronomía | Guía de nutrición desde el inicio | 2 | ✅ cumple |
| RF-13 | Funcional | Precios | Precios oficiales, estimados y propios | 3 | ✅ cumple |
| RF-14 | Funcional | Costos | Bitácora de aplicaciones y costos | 2 | ✅ cumple |
| RF-15 | Funcional | Reportes | Reportes PDF | 2 | ✅ cumple |
| RF-16 | Funcional | Explicabilidad | Mapa de calor (Grad-CAM) | 1 | ✅ cumple |
| RF-17 | Funcional | Evidencia IA | Modo demostración y evidencia del modelo | 3 | ✅ cumple |
| RF-18 | Funcional | Panel | Panel de control | 2 | ✅ cumple |
| RF-19 | Funcional | Móvil | Uso desde el celular y sin conexión | 2 | ✅ cumple |
| RNF-01 | No funcional | Seguridad | Confidencialidad: aislamiento entre usuarios y fotos privadas | 9 | ✅ cumple |
| RNF-02 | No funcional | Seguridad | Autenticación y sesiones | 8 | ✅ cumple |
| RNF-03 | No funcional | Seguridad | Integridad y validación de entradas | 13 | ✅ cumple |
| RNF-04 | No funcional | Seguridad | Protección en el navegador | 5 | ✅ cumple |
| RNF-05 | No funcional | Seguridad | Configuración segura y secretos | 7 | ✅ cumple |
| RNF-06 | No funcional | Seguridad | Cadena de suministro y componentes | 3 | ✅ cumple |
| RNF-07 | No funcional | Seguridad | Registro y trazabilidad | 2 | ✅ cumple |
| RNF-08 | No funcional | Seguridad | Servicios externos (SSRF) y límites de uso | 2 | ✅ cumple |
| RNF-09 | No funcional | Exactitud | Exactitud agronómica y honestidad de los datos | 7 | ✅ cumple |
| RNF-10 | No funcional | Fiabilidad | Tolerancia a fallos y operación sin internet | 10 | ✅ cumple |
| RNF-11 | No funcional | Rendimiento | Eficiencia: tiempos y consultas | 4 | ✅ cumple |
| RNF-12 | No funcional | Usabilidad | Accesibilidad y claridad de la interfaz | 4 | ✅ cumple |
| RNF-13 | No funcional | Mantenibilidad | Mantenibilidad y consistencia del proyecto | 7 | ✅ cumple |
| RNF-14 | No funcional | Datos | Integridad de datos y borrado | 5 | ✅ cumple |
| RNF-15 | No funcional | Localización | Localización a Colombia | 5 | ✅ cumple |
| RNF-16 | No funcional | Privacidad | Privacidad de los datos del productor | 3 | ✅ cumple |
| RS-01 | Restricción | Subidas | Imágenes: JPEG/PNG/WebP, ≤ 8 MB, 32 px–50 MP | 3 | ✅ cumple |
| RS-02 | Restricción | Subidas | Máximo de hojas por muestra | 1 | ✅ cumple |
| RS-03 | Restricción | Datos | Rangos válidos de finca y suelo | 5 | ✅ cumple |
| RS-04 | Restricción | Precios | Precios entre $50 y $500.000 por kg | 1 | ✅ cumple |
| RS-05 | Restricción | Uso | Límites de uso | 4 | ✅ cumple |
| RS-06 | Restricción | Agronomía | Una etapa por finca y aviso de límites | 2 | ✅ cumple |

## Criterios de aceptación

- **RF-01 · Registro, inicio y cierre de sesión** — Un usuario puede registrarse (si el registro está abierto), entrar, salir y queda en su panel; los errores salen en español. _(Ref.: ISO 25010 · Adecuación funcional)_
- **RF-02 · Gestión de fincas** — Crear, ver, editar y eliminar fincas con área, lotes, densidad, sombra, etapa y fecha de siembra; los datos inválidos se rechazan en el servidor. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-03 · Gestión de lotes** — Nombrar un lote y cambiar su estado (sano, enfermo, curado); estados inválidos se ignoran. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-04 · Análisis de suelo e interpretación (Cenicafé)** — Registrar análisis por lote o general; cada parámetro se clasifica con los rangos de Cenicafé; valores imposibles se rechazan. _(Ref.: Cenicafé LIB2022 Tabla 54)_
- **RF-05 · Diagnóstico de hoja por IA** — Subir una foto produce un diagnóstico guardado con deficiencia, confianza, segunda opción y plan; sin hoja o con archivo inválido hay un mensaje claro, nunca un error 500. _(Ref.: ISO 25010 · Completitud funcional)_
- **RF-06 · Calidad de la foto** — El sistema avisa si la foto es borrosa, oscura, sobreexpuesta o con reflejos. _(Ref.: ISO 25010 · Usabilidad)_
- **RF-07 · Muestra de varias hojas** — Se pueden adjuntar hojas adicionales (máximo definido) y el resultado las combina. _(Ref.: ISO 25010 · Completitud funcional)_
- **RF-08 · Historial con búsqueda y filtros** — El usuario ve sólo sus diagnósticos, filtrados por texto y estado; entradas con caracteres especiales no rompen la página. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-09 · Seguimiento del tratamiento** — Marcar pasos del cronograma, cambiar el estado, guardar notas, responder la verificación de campo y registrar aplicaciones. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-10 · Plan de manejo por deficiencia** — Las dosis de corrección salen de las tablas de Cenicafé, sin fertilización foliar y con el manejo del pH para Fe y Mn. _(Ref.: Cenicafé AT478)_
- **RF-11 · Plan nutricional anual** — Calcula dosis por lote para producción, levante y zoca, mezcla de menor costo, calendario, registro en bitácora y orden de trabajo PDF. _(Ref.: Cenicafé BT32/AT423/AT424)_
- **RF-12 · Guía de nutrición desde el inicio** — Muestra todas las etapas (análisis, germinador, almácigo, hoyo, levante, producción, zoca) y las calculadoras con valores correctos. _(Ref.: Cenicafé BT32/LIB2022)_
- **RF-13 · Precios oficiales, estimados y propios** — Usa precios DANE si existen, estimados si no hay conexión (y lo avisa) y respeta los precios que fija el usuario. _(Ref.: DANE SIPSA-I)_
- **RF-14 · Bitácora de aplicaciones y costos** — Registrar lo aplicado, su costo real y compararlo con lo planeado. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-15 · Reportes PDF** — El PDF del diagnóstico, del plan y de la evidencia del modelo se genera y sólo para su dueño. _(Ref.: ISO 25010 · Completitud funcional)_
- **RF-16 · Mapa de calor (Grad-CAM)** — El mapa de calor sólo se entrega a su dueño y no rompe la página si no se puede generar. _(Ref.: ISO 25010 · Transparencia)_
- **RF-17 · Modo demostración y evidencia del modelo** — La demostración y la evidencia se muestran con datos reales y no cuentan en el panel del cultivo. _(Ref.: ISO 25010 · Transparencia)_
- **RF-18 · Panel de control** — Muestra métricas del usuario (nunca de otros) y funciona sin datos. _(Ref.: ISO 25010 · Corrección funcional)_
- **RF-19 · Uso desde el celular y sin conexión** — Manifiesto de aplicación instalable, service worker y página sin conexión disponibles sin sesión. _(Ref.: ISO 25010 · Portabilidad)_
- **RNF-01 · Confidencialidad: aislamiento entre usuarios y fotos privadas** — Ningún usuario ve, modifica ni borra datos o fotos de otro; sin sesión nada privado es accesible. _(Ref.: OWASP A01 · ASVS V4)_
- **RNF-02 · Autenticación y sesiones** — Bloqueo por fuerza bruta, contraseñas robustas, cookies HttpOnly/SameSite, sesión nueva al entrar y cerrada al salir. _(Ref.: OWASP A07 · ASVS V2/V3)_
- **RNF-03 · Integridad y validación de entradas** — CSRF obligatorio, subidas validadas por contenido, sin inyección SQL/XSS/plantillas y sin asignación masiva de campos. _(Ref.: OWASP A03/A04 · ASVS V5)_
- **RNF-04 · Protección en el navegador** — CSP con nonce, anti-clickjacking, nosniff, referrer, SRI y sin CORS abierto. _(Ref.: OWASP A05 · ASVS V14)_
- **RNF-05 · Configuración segura y secretos** — DEBUG apagado, clave propia, hosts explícitos, sin secretos ni datos en el repositorio, despliegue sin advertencias. _(Ref.: OWASP A05 · ASVS V14)_
- **RNF-06 · Cadena de suministro y componentes** — Modelos verificados por SHA-256, sin deserialización insegura ni ejecución de comandos, dependencias dentro de versiones seguras. _(Ref.: OWASP A06/A08)_
- **RNF-07 · Registro y trazabilidad** — Los eventos de seguridad quedan registrados y cada diagnóstico guarda la huella de la foto y del modelo. _(Ref.: OWASP A09 · ASVS V7)_
- **RNF-08 · Servicios externos (SSRF) y límites de uso** — Las URL externas son fijas; las consultas costosas tienen límite por usuario. _(Ref.: OWASP A10 · ASVS V12)_
- **RNF-09 · Exactitud agronómica y honestidad de los datos** — Las cifras coinciden con Cenicafé; no hay plazos, curvas ni cifras sin fuente; lo que es criterio del sistema se rotula. _(Ref.: Cenicafé · decisión del proyecto)_
- **RNF-10 · Tolerancia a fallos y operación sin internet** — Sin internet o con servicios caídos, entrada corrupta o modelo ausente, la app responde con mensajes claros y valores de respaldo. _(Ref.: ISO 25010 · Tolerancia a fallos)_
- **RNF-11 · Eficiencia: tiempos y consultas** — Páginas principales responden en < 3 s con datos realistas y con un número acotado de consultas (sin N+1). _(Ref.: ISO 25010 · Comportamiento temporal)_
- **RNF-12 · Accesibilidad y claridad de la interfaz** — HTML con idioma, título, viewport, etiquetas en campos, texto alternativo, un solo h1 y sin ids duplicados. _(Ref.: WCAG 2.1 AA (básico))_
- **RNF-13 · Mantenibilidad y consistencia del proyecto** — Sin migraciones pendientes, todas las rutas resuelven, todos los archivos estáticos existen y la configuración está documentada. _(Ref.: ISO 25010 · Mantenibilidad)_
- **RNF-14 · Integridad de datos y borrado** — Borrados en cascada coherentes, sin archivos huérfanos de fotos borradas y restricciones únicas respetadas. _(Ref.: ISO 25010 · Integridad · privacidad)_
- **RNF-15 · Localización a Colombia** — Idioma español, zona horaria America/Bogota, pesos colombianos y errores del sistema en español. _(Ref.: ISO 25010 · Adecuación)_
- **RNF-16 · Privacidad de los datos del productor** — Las fotos y datos no se exponen; se informa qué se envía a terceros; el registro puede cerrarse. _(Ref.: Ley 1581 de 2012 (Habeas Data))_
- **RS-01 · Imágenes: JPEG/PNG/WebP, ≤ 8 MB, 32 px–50 MP** — Cualquier otra cosa se rechaza. _(Ref.: OWASP ASVS V12)_
- **RS-02 · Máximo de hojas por muestra** — Nunca se procesan más hojas que el máximo configurado. _(Ref.: Diseño)_
- **RS-03 · Rangos válidos de finca y suelo** — Área 0,05–5.000 ha, densidad 500–12.000, lotes 1–36, pH 0–14, porcentajes 0–100, cantidades y precios no negativos. _(Ref.: Diseño · Cenicafé)_
- **RS-04 · Precios entre $50 y $500.000 por kg** — Valores fuera de rango se descartan. _(Ref.: Diseño)_
- **RS-05 · Límites de uso** — Registro 5/h, login 5 fallos/15 min, geocodificación 60/min, precios 3/10 min. _(Ref.: OWASP ASVS V11)_
- **RS-06 · Una etapa por finca y aviso de límites** — El plan avisa cuando el cultivo ya salió de la etapa o falta la fecha de siembra. _(Ref.: Diseño)_

## Matriz de trazabilidad (requisito → pruebas)

| Requisito | Prueba | Resultado | s |
|---|---|---|---:|
| RF-01 | `FuncionalCuentas.test_cerrar_sesion_invalida_la_sesion_anterior` | ✅ | 0.86 |
| RF-01 | `FuncionalCuentas.test_login_logout_y_mensajes_en_espanol` | ✅ | 1.12 |
| RF-01 | `FuncionalCuentas.test_registro_crea_usuario_entra_y_redirige` | ✅ | 0.84 |
| RF-02 | `FuncionalFincas.test_coordenadas_validas` | ✅ | 0.85 |
| RF-02 | `FuncionalFincas.test_crud_de_finca` | ✅ | 0.86 |
| RF-02 | `FuncionalFincas.test_el_servidor_rechaza_datos_imposibles_de_finca` | ✅ | 0.89 |
| RF-03 | `FuncionalFincas.test_lote_inexistente_da_404` | ✅ | 0.84 |
| RF-03 | `FuncionalFincas.test_lote_se_renombra_y_cambia_de_estado` | ✅ | 0.85 |
| RF-04 | `FuncionalSuelo.test_analisis_con_lote_de_otra_finca_se_rechaza` | ✅ | 0.85 |
| RF-04 | `FuncionalSuelo.test_registrar_y_clasificar_con_rangos_de_cenicafe` | ✅ | 0.84 |
| RF-04 | `FuncionalSuelo.test_valores_imposibles_de_suelo_se_rechazan` | ✅ | 0.89 |
| RF-05 | `FuncionalDiagnostico.test_archivos_que_no_son_imagen_no_llegan_al_modelo` | ✅ | 1.72 |
| RF-05 | `FuncionalDiagnostico.test_diagnostico_asociado_a_finca_ajena_se_rechaza` | ✅ | 0.85 |
| RF-05 | `FuncionalDiagnostico.test_sin_hoja_o_falla_del_modelo_nunca_es_500` | ✅ | 1.43 |
| RF-05 | `FuncionalDiagnostico.test_subir_hoja_crea_diagnostico_completo` | ✅ | 0.86 |
| RF-06 | `FuncionalDiagnostico.test_calidad_de_foto_detecta_borrosa_oscura_y_clara` | ✅ | 0.64 |
| RF-07 | `FuncionalDiagnostico.test_combinar_hojas_conserva_probabilidades_validas` | ✅ | 0.56 |
| RF-07 | `FuncionalDiagnostico.test_hojas_adicionales_se_limitan_al_maximo` | ✅ | 0.87 |
| RF-08 | `FuncionalHistorialYSeguimiento.test_filtro_por_estado` | ✅ | 0.85 |
| RF-08 | `FuncionalHistorialYSeguimiento.test_historial_filtra_y_resiste_entradas_hostiles` | ✅ | 1.06 |
| RF-09 | `FuncionalHistorialYSeguimiento.test_acciones_de_seguimiento` | ✅ | 0.85 |
| RF-09 | `FuncionalHistorialYSeguimiento.test_aplicacion_con_cantidad_o_costo_negativos_se_rechaza` | ✅ | 0.84 |
| RF-09 | `FuncionalHistorialYSeguimiento.test_pasos_invalidos_no_rompen` | ✅ | 0.85 |
| RF-09 | `FuncionalHistorialYSeguimiento.test_registrar_y_eliminar_aplicacion_con_valores_validos` | ✅ | 0.84 |
| RF-10 | `FuncionalAgronomia.test_correccion_sin_foliares_y_con_manejo_de_ph` | ✅ | 0.61 |
| RF-11 | `FuncionalAgronomia.test_plan_para_cada_etapa` | ✅ | 0.57 |
| RF-11 | `FuncionalAgronomia.test_registrar_fraccion_es_idempotente_y_reversible` | ✅ | 0.87 |
| RF-12 | `FuncionalAgronomia.test_calculadoras_de_la_guia_resisten_valores_absurdos` | ✅ | 1.36 |
| RF-12 | `FuncionalAgronomia.test_guia_muestra_todas_las_etapas` | ✅ | 0.85 |
| RF-13 | `FuncionalPrecios.test_precio_oficial_reemplaza_al_estimado_y_el_propio_manda` | ✅ | 0.56 |
| RF-13 | `FuncionalPrecios.test_precios_propios_validos_y_fuera_de_rango` | ✅ | 0.85 |
| RF-13 | `FuncionalPrecios.test_sin_internet_muestra_estimados_y_avisa` | ✅ | 0.85 |
| RF-14 | `FuncionalHistorialYSeguimiento.test_registrar_y_eliminar_aplicacion_con_valores_validos` | ✅ | 0.84 |
| RF-14 | `FuncionalReportesYPaneles.test_costos_reales_se_guardan_con_limpieza_de_texto` | ✅ | 1.15 |
| RF-15 | `FuncionalReportesYPaneles.test_evidencia_del_modelo` | ✅ | 1.27 |
| RF-15 | `FuncionalReportesYPaneles.test_pdfs_se_generan_y_son_privados` | ✅ | 1.78 |
| RF-16 | `FuncionalReportesYPaneles.test_mapa_de_calor_solo_para_el_dueno_y_sin_500` | ✅ | 1.26 |
| RF-17 | `FuncionalReportesYPaneles.test_demo_y_sus_fotos` | ✅ | 1.15 |
| RF-17 | `FuncionalReportesYPaneles.test_evidencia_del_modelo` | ✅ | 1.27 |
| RF-17 | `FuncionalReportesYPaneles.test_los_analisis_de_demostracion_no_cuentan_en_el_panel` | ✅ | 0.85 |
| RF-18 | `FuncionalReportesYPaneles.test_los_analisis_de_demostracion_no_cuentan_en_el_panel` | ✅ | 0.85 |
| RF-18 | `FuncionalReportesYPaneles.test_panel_vacio_y_aislado` | ✅ | 1.19 |
| RF-19 | `FuncionalMovil.test_app_instalable_y_sin_conexion` | ✅ | 0.57 |
| RF-19 | `FuncionalMovil.test_el_service_worker_no_guarda_datos_privados` | ✅ | 0.55 |
| RNF-01 | `FuncionalCuentas.test_cerrar_sesion_invalida_la_sesion_anterior` | ✅ | 0.86 |
| RNF-01 | `FuncionalMovil.test_el_service_worker_no_guarda_datos_privados` | ✅ | 0.55 |
| RNF-01 | `FuncionalReportesYPaneles.test_mapa_de_calor_solo_para_el_dueno_y_sin_500` | ✅ | 1.26 |
| RNF-01 | `FuncionalReportesYPaneles.test_panel_vacio_y_aislado` | ✅ | 1.19 |
| RNF-01 | `FuncionalSuelo.test_analisis_con_lote_de_otra_finca_se_rechaza` | ✅ | 0.85 |
| RNF-01 | `SeguridadControlDeAcceso.test_asignacion_masiva_los_campos_protegidos_no_se_pueden_forzar` | ✅ | 1.04 |
| RNF-01 | `SeguridadControlDeAcceso.test_fotos_privadas_incluyendo_hojas_adicionales_y_seguimientos` | ✅ | 1.62 |
| RNF-01 | `SeguridadControlDeAcceso.test_ningun_usuario_toca_datos_de_otro_en_ninguna_ruta` | ✅ | 1.24 |
| RNF-01 | `SeguridadControlDeAcceso.test_toda_ruta_de_la_aplicacion_exige_sesion_salvo_las_publicas` | ✅ | 0.68 |
| RNF-02 | `SeguridadAutenticacion.test_bloqueo_por_fuerza_bruta_y_por_ip` | ✅ | 12.19 |
| RNF-02 | `SeguridadAutenticacion.test_contrasenas_debiles_y_registro_con_nombres_raros` | ✅ | 0.94 |
| RNF-02 | `SeguridadAutenticacion.test_cookies_y_rotacion_de_sesion` | ✅ | 1.29 |
| RNF-02 | `SeguridadAutenticacion.test_el_admin_exige_staff_y_su_ruta_es_configurable` | ✅ | 0.94 |
| RNF-02 | `SeguridadAutenticacion.test_el_mensaje_de_login_no_revela_si_el_usuario_existe` | ✅ | 1.12 |
| RNF-02 | `SeguridadAutenticacion.test_hash_de_contrasenas_robusto_y_validadores` | ✅ | 0.55 |
| RNF-02 | `SeguridadAutenticacion.test_registro_tiene_limite_y_se_puede_cerrar` | ✅ | 1.95 |
| RNF-02 | `SeguridadAutenticacion.test_sin_redireccion_abierta_ni_inyeccion_de_cabeceras` | ✅ | 2.00 |
| RNF-03 | `FuncionalDiagnostico.test_diagnostico_asociado_a_finca_ajena_se_rechaza` | ✅ | 0.85 |
| RNF-03 | `FuncionalHistorialYSeguimiento.test_historial_filtra_y_resiste_entradas_hostiles` | ✅ | 1.06 |
| RNF-03 | `FuncionalReportesYPaneles.test_demo_y_sus_fotos` | ✅ | 1.15 |
| RNF-03 | `SeguridadAutenticacion.test_sin_redireccion_abierta_ni_inyeccion_de_cabeceras` | ✅ | 2.00 |
| RNF-03 | `SeguridadControlDeAcceso.test_asignacion_masiva_los_campos_protegidos_no_se_pueden_forzar` | ✅ | 1.04 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_bomba_de_descompresion_y_dimensiones` | ✅ | 0.94 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_csrf_obligatorio_en_todas_las_rutas_que_modifican` | ✅ | 1.23 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_inyeccion_sql_no_altera_consultas` | ✅ | 1.33 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_metodos_http_inesperados` | ✅ | 1.31 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_nombres_de_archivo_no_controlan_la_ruta` | ✅ | 0.84 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_peticiones_gigantes_se_rechazan` | ✅ | 1.28 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_subidas_maliciosas` | ✅ | 1.28 |
| RNF-03 | `SeguridadInyeccionEIntegridad.test_xss_almacenado_se_escapa_en_todas_las_paginas` | ✅ | 1.40 |
| RNF-04 | `DatosYPrivacidad.test_errores_del_sistema_en_espanol` | ✅ | 0.66 |
| RNF-04 | `SeguridadNavegadorYConfiguracion.test_cabeceras_en_todas_las_paginas_principales` | ✅ | 1.38 |
| RNF-04 | `SeguridadNavegadorYConfiguracion.test_paginas_de_error_no_filtran_informacion` | ✅ | 0.84 |
| RNF-04 | `SeguridadNavegadorYConfiguracion.test_todo_script_en_linea_lleva_nonce` | ✅ | 0.86 |
| RNF-04 | `SeguridadNavegadorYConfiguracion.test_todo_script_o_estilo_externo_lleva_integridad` | ✅ | 0.92 |
| RNF-05 | `SeguridadAutenticacion.test_hash_de_contrasenas_robusto_y_validadores` | ✅ | 0.55 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_arranque_se_niega_con_clave_insegura` | ✅ | 1.03 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_check_deploy_con_variables_de_produccion_no_da_advertencias` | ✅ | 3.80 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_configuracion_de_produccion_segura` | ✅ | 0.55 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_debug_esta_apagado_por_defecto` | ✅ | 0.99 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_el_repositorio_no_contiene_secretos_ni_datos` | ✅ | 0.63 |
| RNF-05 | `SeguridadNavegadorYConfiguracion.test_paginas_de_error_no_filtran_informacion` | ✅ | 0.84 |
| RNF-06 | `SeguridadComponentes.test_codigo_sin_deserializacion_ni_ejecucion_insegura` | ✅ | 0.60 |
| RNF-06 | `SeguridadComponentes.test_modelos_coinciden_con_sus_huellas_sha256` | ✅ | 0.81 |
| RNF-06 | `SeguridadComponentes.test_versiones_de_dependencias_clave` | ✅ | 0.68 |
| RNF-07 | `SeguridadComponentes.test_cada_diagnostico_guarda_huella_de_foto_y_de_modelo` | ✅ | 0.85 |
| RNF-07 | `SeguridadComponentes.test_eventos_de_seguridad_quedan_registrados` | ✅ | 1.49 |
| RNF-08 | `SeguridadComponentes.test_consultas_costosas_tienen_limite_por_usuario` | ✅ | 0.91 |
| RNF-08 | `SeguridadComponentes.test_urls_externas_son_fijas` | ✅ | 0.73 |
| RNF-09 | `ExactitudAgronomica.test_avisos_de_etapa_y_fecha_de_siembra` | ✅ | 0.71 |
| RNF-09 | `ExactitudAgronomica.test_la_severidad_no_sale_de_la_confianza_del_modelo` | ✅ | 0.73 |
| RNF-09 | `ExactitudAgronomica.test_levante_y_cal_valores_publicados` | ✅ | 0.78 |
| RNF-09 | `ExactitudAgronomica.test_ninguna_cifra_sin_fuente_en_la_interfaz` | ✅ | 1.30 |
| RNF-09 | `ExactitudAgronomica.test_propiedades_del_plan_con_suelos_aleatorios` | ✅ | 0.96 |
| RNF-09 | `ExactitudAgronomica.test_tablas_de_cenicafe_producion_valores_publicados` | ✅ | 0.85 |
| RNF-09 | `FuncionalAgronomia.test_correccion_sin_foliares_y_con_manejo_de_ph` | ✅ | 0.61 |
| RNF-10 | `Fiabilidad.test_descarga_del_dane_corrupta_o_gigante_no_rompe` | ✅ | 0.79 |
| RNF-10 | `Fiabilidad.test_doble_envio_de_formularios_no_duplica` | ✅ | 1.38 |
| RNF-10 | `Fiabilidad.test_el_clima_sin_internet_usa_las_epocas_de_cenicafe` | ✅ | 0.90 |
| RNF-10 | `Fiabilidad.test_geocodificacion_con_proveedores_caidos` | ✅ | 1.32 |
| RNF-10 | `Fiabilidad.test_imagen_corrupta_y_seguimiento_con_modelo_caido` | ✅ | 1.31 |
| RNF-10 | `Fiabilidad.test_modelo_v4_ausente_degrada_a_efficientnet` | ✅ | 1.72 |
| RNF-10 | `Fiabilidad.test_sin_internet_el_plan_sigue_funcionando` | ✅ | 3.53 |
| RNF-10 | `FuncionalDiagnostico.test_sin_hoja_o_falla_del_modelo_nunca_es_500` | ✅ | 1.43 |
| RNF-10 | `FuncionalHistorialYSeguimiento.test_pasos_invalidos_no_rompen` | ✅ | 0.85 |
| RNF-10 | `FuncionalPrecios.test_sin_internet_muestra_estimados_y_avisa` | ✅ | 0.85 |
| RNF-11 | `Rendimiento.test_el_formulador_resuelve_en_tiempo_acotado` | ✅ | 0.71 |
| RNF-11 | `Rendimiento.test_las_consultas_no_crecen_con_el_numero_de_diagnosticos` | ✅ | 1.11 |
| RNF-11 | `Rendimiento.test_paginas_con_datos_realistas_responden_rapido_y_sin_n_mas_1` | ✅ | 1.50 |
| RNF-11 | `Rendimiento.test_validacion_de_imagen_no_carga_todo_en_memoria_de_mas` | ✅ | 1.17 |
| RNF-12 | `Accesibilidad.test_campos_de_formulario_tienen_etiqueta` | ✅ | 0.96 |
| RNF-12 | `Accesibilidad.test_enlaces_internos_de_la_navegacion_funcionan` | ✅ | 0.92 |
| RNF-12 | `Accesibilidad.test_estructura_basica_de_cada_pagina` | ✅ | 1.28 |
| RNF-12 | `Accesibilidad.test_mensajes_de_error_de_formularios_en_espanol` | ✅ | 0.85 |
| RNF-13 | `Fiabilidad.test_descarga_del_dane_corrupta_o_gigante_no_rompe` | ✅ | 0.79 |
| RNF-13 | `Mantenibilidad.test_cada_requisito_tiene_al_menos_una_prueba` | ✅ | 0.56 |
| RNF-13 | `Mantenibilidad.test_cada_variable_de_entorno_esta_documentada` | ✅ | 0.55 |
| RNF-13 | `Mantenibilidad.test_documentacion_presente` | ✅ | 0.58 |
| RNF-13 | `Mantenibilidad.test_sin_migraciones_pendientes_y_check_limpio` | ✅ | 0.76 |
| RNF-13 | `Mantenibilidad.test_todas_las_rutas_con_nombre_se_pueden_resolver` | ✅ | 0.62 |
| RNF-13 | `Mantenibilidad.test_todo_archivo_estatico_referenciado_existe` | ✅ | 0.72 |
| RNF-14 | `DatosYPrivacidad.test_al_borrar_un_diagnostico_se_borran_sus_fotos_del_disco` | ✅ | 0.84 |
| RNF-14 | `DatosYPrivacidad.test_borrado_en_cascada_coherente` | ✅ | 0.62 |
| RNF-14 | `DatosYPrivacidad.test_borrar_usuario_borra_todos_sus_datos` | ✅ | 0.63 |
| RNF-14 | `DatosYPrivacidad.test_restricciones_de_unicidad` | ✅ | 0.91 |
| RNF-14 | `Fiabilidad.test_doble_envio_de_formularios_no_duplica` | ✅ | 1.38 |
| RNF-15 | `Accesibilidad.test_estructura_basica_de_cada_pagina` | ✅ | 1.28 |
| RNF-15 | `Accesibilidad.test_mensajes_de_error_de_formularios_en_espanol` | ✅ | 0.85 |
| RNF-15 | `DatosYPrivacidad.test_errores_del_sistema_en_espanol` | ✅ | 0.66 |
| RNF-15 | `DatosYPrivacidad.test_localizacion_colombia` | ✅ | 0.76 |
| RNF-15 | `FuncionalCuentas.test_login_logout_y_mensajes_en_espanol` | ✅ | 1.12 |
| RNF-16 | `DatosYPrivacidad.test_al_borrar_un_diagnostico_se_borran_sus_fotos_del_disco` | ✅ | 0.84 |
| RNF-16 | `DatosYPrivacidad.test_borrar_usuario_borra_todos_sus_datos` | ✅ | 0.63 |
| RNF-16 | `DatosYPrivacidad.test_la_ayuda_informa_que_se_envia_a_terceros_y_el_modelo_corre_local` | ✅ | 0.70 |
| RS-01 | `FuncionalDiagnostico.test_archivos_que_no_son_imagen_no_llegan_al_modelo` | ✅ | 1.72 |
| RS-01 | `SeguridadInyeccionEIntegridad.test_bomba_de_descompresion_y_dimensiones` | ✅ | 0.94 |
| RS-01 | `SeguridadInyeccionEIntegridad.test_subidas_maliciosas` | ✅ | 1.28 |
| RS-02 | `FuncionalDiagnostico.test_hojas_adicionales_se_limitan_al_maximo` | ✅ | 0.87 |
| RS-03 | `FuncionalAgronomia.test_calculadoras_de_la_guia_resisten_valores_absurdos` | ✅ | 1.36 |
| RS-03 | `FuncionalFincas.test_coordenadas_validas` | ✅ | 0.85 |
| RS-03 | `FuncionalFincas.test_el_servidor_rechaza_datos_imposibles_de_finca` | ✅ | 0.89 |
| RS-03 | `FuncionalHistorialYSeguimiento.test_aplicacion_con_cantidad_o_costo_negativos_se_rechaza` | ✅ | 0.84 |
| RS-03 | `FuncionalSuelo.test_valores_imposibles_de_suelo_se_rechazan` | ✅ | 0.89 |
| RS-04 | `FuncionalPrecios.test_precios_propios_validos_y_fuera_de_rango` | ✅ | 0.85 |
| RS-05 | `SeguridadAutenticacion.test_bloqueo_por_fuerza_bruta_y_por_ip` | ✅ | 12.19 |
| RS-05 | `SeguridadAutenticacion.test_registro_tiene_limite_y_se_puede_cerrar` | ✅ | 1.95 |
| RS-05 | `SeguridadComponentes.test_consultas_costosas_tienen_limite_por_usuario` | ✅ | 0.91 |
| RS-05 | `SeguridadInyeccionEIntegridad.test_peticiones_gigantes_se_rechazan` | ✅ | 1.28 |
| RS-06 | `ExactitudAgronomica.test_avisos_de_etapa_y_fecha_de_siembra` | ✅ | 0.71 |
| RS-06 | `ExactitudAgronomica.test_propiedades_del_plan_con_suelos_aleatorios` | ✅ | 0.96 |

## Pruebas más lentas

- 12.19 s · `SeguridadAutenticacion.test_bloqueo_por_fuerza_bruta_y_por_ip`
- 3.80 s · `SeguridadNavegadorYConfiguracion.test_check_deploy_con_variables_de_produccion_no_da_advertencias`
- 3.53 s · `Fiabilidad.test_sin_internet_el_plan_sigue_funcionando`
- 2.00 s · `SeguridadAutenticacion.test_sin_redireccion_abierta_ni_inyeccion_de_cabeceras`
- 1.95 s · `SeguridadAutenticacion.test_registro_tiene_limite_y_se_puede_cerrar`
- 1.78 s · `FuncionalReportesYPaneles.test_pdfs_se_generan_y_son_privados`
- 1.72 s · `FuncionalDiagnostico.test_archivos_que_no_son_imagen_no_llegan_al_modelo`
- 1.72 s · `Fiabilidad.test_modelo_v4_ausente_degrada_a_efficientnet`
