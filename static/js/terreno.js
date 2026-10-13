/* Geometría común del terreno: la usan el mapa satelital (finca-map.js) y el plano dibujado (finca-plano.js).
   Coordenadas locales en metros: x hacia el este, y hacia el norte, origen en el centro del terreno. */
(function () {
  const ESTADOS = {
    sano: { nombre: 'Sano', icono: '✓' },
    enfermo: { nombre: 'Enfermo', icono: '!' },
    curado: { nombre: 'Curado', icono: '↺' },
  };

  function num(value, fallback) {
    const parsed = parseFloat(String(value ?? '').replace(',', '.'));
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function normalizar(plano) {
    const lotes = Math.max(1, Math.min(36, Math.round(num(plano.lotes, 4))));
    const proporcion = Math.max(0.3, Math.min(3, num(plano.proporcion, 1.4)));
    const columnasPedidas = Math.round(num(plano.columnas, 0));
    return {
      ...plano,
      lat: num(plano.lat, NaN),
      lon: num(plano.lon, NaN),
      area: Math.max(0.05, num(plano.area, 2)),
      lotes,
      proporcion,
      rotacion: num(plano.rotacion, 0),
      columnas: columnasPedidas > 0 ? Math.min(columnasPedidas, lotes) : Math.max(1, Math.ceil(Math.sqrt(lotes * proporcion))),
      estados: plano.estados || {},
    };
  }

  /* Rotación en sentido horario (como una brújula). */
  function rotar([x, y], grados) {
    const a = (grados * Math.PI) / 180;
    return [x * Math.cos(a) + y * Math.sin(a), -x * Math.sin(a) + y * Math.cos(a)];
  }

  function geometria(entrada) {
    const p = normalizar(entrada);
    const areaM2 = p.area * 10000;
    const ancho = Math.sqrt(areaM2 * p.proporcion);
    const alto = areaM2 / ancho;
    const columnas = p.columnas;
    const filas = Math.max(1, Math.ceil(p.lotes / columnas));
    const esquina = (x, y) => rotar([x, y], p.rotacion);
    const celdas = [];
    for (let f = 0; f < filas; f++) {
      for (let c = 0; c < columnas; c++) {
        const x0 = -ancho / 2 + (c * ancho) / columnas;
        const x1 = -ancho / 2 + ((c + 1) * ancho) / columnas;
        const y0 = alto / 2 - (f * alto) / filas;
        const y1 = alto / 2 - ((f + 1) * alto) / filas;
        const numero = celdas.length + 1;
        const activo = numero <= p.lotes;
        const info = p.estados[String(numero)] || {};
        celdas.push({
          numero,
          activo,
          estado: activo ? info.estado || 'sano' : null,
          nombre: info.nombre || `Lote ${numero}`,
          id: info.id,
          puntos: [esquina(x0, y0), esquina(x1, y0), esquina(x1, y1), esquina(x0, y1)],
          centro: esquina((x0 + x1) / 2, (y0 + y1) / 2),
        });
      }
    }
    const contorno = [esquina(-ancho / 2, alto / 2), esquina(ancho / 2, alto / 2), esquina(ancho / 2, -alto / 2), esquina(-ancho / 2, -alto / 2)];
    return { plano: p, ancho, alto, columnas, filas, celdas, contorno };
  }

  /* Metros locales -> [lat, lon] alrededor del centro. */
  function aLatLon([x, y], lat, lon) {
    return [lat + y / 111320, lon + x / (111320 * Math.cos((lat * Math.PI) / 180))];
  }

  function leerPlano(el) {
    try { return JSON.parse(el.dataset.plano || '{}'); } catch (e) { return {}; }
  }

  window.Terreno = { ESTADOS, num, normalizar, geometria, aLatLon, leerPlano };
})();
