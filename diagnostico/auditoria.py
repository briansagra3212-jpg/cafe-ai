"""Marco de auditoría de Café AI: requisitos, trazabilidad requisito → prueba e informe de resultados.

Los requisitos se derivaron de lo que la aplicación hace y del modelo de calidad ISO/IEC 25010 (funcionalidad,
fiabilidad, seguridad, usabilidad, rendimiento, mantenibilidad, portabilidad), con la seguridad mapeada a OWASP Top 10
(2021) y a los controles de nivel 1 de OWASP ASVS. Cada prueba de `tests_auditoria.py` declara qué requisitos cubre con
`@cubre("RF-05", "RNF-03")`; el comando `python manage.py auditar` las ejecuta y escribe AUDITORIA_RESULTADOS.md.
"""

# id: (tipo, categoría, título, criterio de aceptación, referencia)
REQUISITOS = {
    # ------------------------------------------------------------------ funcionales
    "RF-01": ("Funcional", "Cuentas", "Registro, inicio y cierre de sesión",
              "Un usuario puede registrarse (si el registro está abierto), entrar, salir y queda en su panel; los errores salen en español.", "ISO 25010 · Adecuación funcional"),
    "RF-02": ("Funcional", "Fincas", "Gestión de fincas",
              "Crear, ver, editar y eliminar fincas con área, lotes, densidad, sombra, etapa y fecha de siembra; los datos inválidos se rechazan en el servidor.", "ISO 25010 · Corrección funcional"),
    "RF-03": ("Funcional", "Fincas", "Gestión de lotes",
              "Nombrar un lote y cambiar su estado (sano, enfermo, curado); estados inválidos se ignoran.", "ISO 25010 · Corrección funcional"),
    "RF-04": ("Funcional", "Suelo", "Análisis de suelo e interpretación (Cenicafé)",
              "Registrar análisis por lote o general; cada parámetro se clasifica con los rangos de Cenicafé; valores imposibles se rechazan.", "Cenicafé LIB2022 Tabla 54"),
    "RF-05": ("Funcional", "Diagnóstico IA", "Diagnóstico de hoja por IA",
              "Subir una foto produce un diagnóstico guardado con deficiencia, confianza, segunda opción y plan; sin hoja o con archivo inválido hay un mensaje claro, nunca un error 500.", "ISO 25010 · Completitud funcional"),
    "RF-06": ("Funcional", "Diagnóstico IA", "Calidad de la foto",
              "El sistema avisa si la foto es borrosa, oscura, sobreexpuesta o con reflejos.", "ISO 25010 · Usabilidad"),
    "RF-07": ("Funcional", "Diagnóstico IA", "Muestra de varias hojas",
              "Se pueden adjuntar hojas adicionales (máximo definido) y el resultado las combina.", "ISO 25010 · Completitud funcional"),
    "RF-08": ("Funcional", "Historial", "Historial con búsqueda y filtros",
              "El usuario ve sólo sus diagnósticos, filtrados por texto y estado; entradas con caracteres especiales no rompen la página.", "ISO 25010 · Corrección funcional"),
    "RF-09": ("Funcional", "Seguimiento", "Seguimiento del tratamiento",
              "Marcar pasos del cronograma, cambiar el estado, guardar notas, responder la verificación de campo y registrar aplicaciones.", "ISO 25010 · Corrección funcional"),
    "RF-10": ("Funcional", "Agronomía", "Plan de manejo por deficiencia",
              "Las dosis de corrección salen de las tablas de Cenicafé, sin fertilización foliar y con el manejo del pH para Fe y Mn.", "Cenicafé AT478"),
    "RF-11": ("Funcional", "Agronomía", "Plan nutricional anual",
              "Calcula dosis por lote para producción, levante y zoca, mezcla de menor costo, calendario, registro en bitácora y orden de trabajo PDF.", "Cenicafé BT32/AT423/AT424"),
    "RF-12": ("Funcional", "Agronomía", "Guía de nutrición desde el inicio",
              "Muestra todas las etapas (análisis, germinador, almácigo, hoyo, levante, producción, zoca) y las calculadoras con valores correctos.", "Cenicafé BT32/LIB2022"),
    "RF-13": ("Funcional", "Precios", "Precios oficiales, estimados y propios",
              "Usa precios DANE si existen, estimados si no hay conexión (y lo avisa) y respeta los precios que fija el usuario.", "DANE SIPSA-I"),
    "RF-14": ("Funcional", "Costos", "Bitácora de aplicaciones y costos",
              "Registrar lo aplicado, su costo real y compararlo con lo planeado.", "ISO 25010 · Corrección funcional"),
    "RF-15": ("Funcional", "Reportes", "Reportes PDF",
              "El PDF del diagnóstico, del plan y de la evidencia del modelo se genera y sólo para su dueño.", "ISO 25010 · Completitud funcional"),
    "RF-16": ("Funcional", "Explicabilidad", "Mapa de calor (Grad-CAM)",
              "El mapa de calor sólo se entrega a su dueño y no rompe la página si no se puede generar.", "ISO 25010 · Transparencia"),
    "RF-17": ("Funcional", "Evidencia IA", "Modo demostración y evidencia del modelo",
              "La demostración y la evidencia se muestran con datos reales y no cuentan en el panel del cultivo.", "ISO 25010 · Transparencia"),
    "RF-18": ("Funcional", "Panel", "Panel de control",
              "Muestra métricas del usuario (nunca de otros) y funciona sin datos.", "ISO 25010 · Corrección funcional"),
    "RF-19": ("Funcional", "Móvil", "Uso desde el celular y sin conexión",
              "Manifiesto de aplicación instalable, service worker y página sin conexión disponibles sin sesión.", "ISO 25010 · Portabilidad"),
    # ------------------------------------------------------------------ no funcionales
    "RNF-01": ("No funcional", "Seguridad", "Confidencialidad: aislamiento entre usuarios y fotos privadas",
               "Ningún usuario ve, modifica ni borra datos o fotos de otro; sin sesión nada privado es accesible.", "OWASP A01 · ASVS V4"),
    "RNF-02": ("No funcional", "Seguridad", "Autenticación y sesiones",
               "Bloqueo por fuerza bruta, contraseñas robustas, cookies HttpOnly/SameSite, sesión nueva al entrar y cerrada al salir.", "OWASP A07 · ASVS V2/V3"),
    "RNF-03": ("No funcional", "Seguridad", "Integridad y validación de entradas",
               "CSRF obligatorio, subidas validadas por contenido, sin inyección SQL/XSS/plantillas y sin asignación masiva de campos.", "OWASP A03/A04 · ASVS V5"),
    "RNF-04": ("No funcional", "Seguridad", "Protección en el navegador",
               "CSP con nonce, anti-clickjacking, nosniff, referrer, SRI y sin CORS abierto.", "OWASP A05 · ASVS V14"),
    "RNF-05": ("No funcional", "Seguridad", "Configuración segura y secretos",
               "DEBUG apagado, clave propia, hosts explícitos, sin secretos ni datos en el repositorio, despliegue sin advertencias.", "OWASP A05 · ASVS V14"),
    "RNF-06": ("No funcional", "Seguridad", "Cadena de suministro y componentes",
               "Modelos verificados por SHA-256, sin deserialización insegura ni ejecución de comandos, dependencias dentro de versiones seguras.", "OWASP A06/A08"),
    "RNF-07": ("No funcional", "Seguridad", "Registro y trazabilidad",
               "Los eventos de seguridad quedan registrados y cada diagnóstico guarda la huella de la foto y del modelo.", "OWASP A09 · ASVS V7"),
    "RNF-08": ("No funcional", "Seguridad", "Servicios externos (SSRF) y límites de uso",
               "Las URL externas son fijas; las consultas costosas tienen límite por usuario.", "OWASP A10 · ASVS V12"),
    "RNF-09": ("No funcional", "Exactitud", "Exactitud agronómica y honestidad de los datos",
               "Las cifras coinciden con Cenicafé; no hay plazos, curvas ni cifras sin fuente; lo que es criterio del sistema se rotula.", "Cenicafé · decisión del proyecto"),
    "RNF-10": ("No funcional", "Fiabilidad", "Tolerancia a fallos y operación sin internet",
               "Sin internet o con servicios caídos, entrada corrupta o modelo ausente, la app responde con mensajes claros y valores de respaldo.", "ISO 25010 · Tolerancia a fallos"),
    "RNF-11": ("No funcional", "Rendimiento", "Eficiencia: tiempos y consultas",
               "Páginas principales responden en < 3 s con datos realistas y con un número acotado de consultas (sin N+1).", "ISO 25010 · Comportamiento temporal"),
    "RNF-12": ("No funcional", "Usabilidad", "Accesibilidad y claridad de la interfaz",
               "HTML con idioma, título, viewport, etiquetas en campos, texto alternativo, un solo h1 y sin ids duplicados.", "WCAG 2.1 AA (básico)"),
    "RNF-13": ("No funcional", "Mantenibilidad", "Mantenibilidad y consistencia del proyecto",
               "Sin migraciones pendientes, todas las rutas resuelven, todos los archivos estáticos existen y la configuración está documentada.", "ISO 25010 · Mantenibilidad"),
    "RNF-14": ("No funcional", "Datos", "Integridad de datos y borrado",
               "Borrados en cascada coherentes, sin archivos huérfanos de fotos borradas y restricciones únicas respetadas.", "ISO 25010 · Integridad · privacidad"),
    "RNF-15": ("No funcional", "Localización", "Localización a Colombia",
               "Idioma español, zona horaria America/Bogota, pesos colombianos y errores del sistema en español.", "ISO 25010 · Adecuación"),
    "RNF-16": ("No funcional", "Privacidad", "Privacidad de los datos del productor",
               "Las fotos y datos no se exponen; se informa qué se envía a terceros; el registro puede cerrarse.", "Ley 1581 de 2012 (Habeas Data)"),
    # ------------------------------------------------------------------ restricciones
    "RS-01": ("Restricción", "Subidas", "Imágenes: JPEG/PNG/WebP, ≤ 8 MB, 32 px–50 MP", "Cualquier otra cosa se rechaza.", "OWASP ASVS V12"),
    "RS-02": ("Restricción", "Subidas", "Máximo de hojas por muestra", "Nunca se procesan más hojas que el máximo configurado.", "Diseño"),
    "RS-03": ("Restricción", "Datos", "Rangos válidos de finca y suelo",
              "Área 0,05–5.000 ha, densidad 500–12.000, lotes 1–36, pH 0–14, porcentajes 0–100, cantidades y precios no negativos.", "Diseño · Cenicafé"),
    "RS-04": ("Restricción", "Precios", "Precios entre $50 y $500.000 por kg", "Valores fuera de rango se descartan.", "Diseño"),
    "RS-05": ("Restricción", "Uso", "Límites de uso", "Registro 5/h, login 5 fallos/15 min, geocodificación 60/min, precios 3/10 min.", "OWASP ASVS V11"),
    "RS-06": ("Restricción", "Agronomía", "Una etapa por finca y aviso de límites",
              "El plan avisa cuando el cultivo ya salió de la etapa o falta la fecha de siembra.", "Diseño"),
}

CATEGORIAS_RESULTADO = ("cumple", "no cumple", "sin pruebas")


def cubre(*ids):
    """Decorador de pruebas: declara los requisitos que verifica."""
    desconocidos = [i for i in ids if i not in REQUISITOS]
    if desconocidos:
        raise KeyError(f"Requisito desconocido: {desconocidos}")

    def decorador(funcion):
        funcion._requisitos = tuple(ids)
        return funcion
    return decorador


def requisitos_de(prueba):
    metodo = getattr(prueba, prueba._testMethodName, None)
    return getattr(metodo, "_requisitos", ())
