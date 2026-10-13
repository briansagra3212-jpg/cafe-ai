/* Mapa satelital de la finca: terreno rotado, dividido en lotes coloreados por estado.
   Modos (data-mode): "mini" (tarjeta), "full" (detalle, lotes seleccionables) y "edit" (formulario).
   Configuración en data-plano (JSON) — ver Finca.plano(). Requiere terreno.js. */
(function () {
  if (!window.L || !window.Terreno) return;
  const T = window.Terreno;

  const TILES = {
    satelite: () => L.layerGroup([
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
        maxZoom: 19, attribution: 'Imágenes © Esri',
      }),
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', {
        maxZoom: 19, opacity: 0.85,
      }),
    ]),
    mapa: () => L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© OpenStreetMap',
    }),
  };

  /* Sin internet cada mosaico que falla deja un error en la consola. Se comprueba UNA vez (y se recuerda 5 min en la
     sesión) si los mosaicos responden; si no, el mapa no los pide y sugiere la vista «Plano», que no necesita internet. */
  const hayMosaicos = (() => {
    if (navigator.onLine === false) return Promise.resolve(false);
    try {
      const [estado, cuando] = (sessionStorage.getItem('cafe-ai-mosaicos') || '').split(':');
      if (estado && Date.now() - Number(cuando) < 300000) return Promise.resolve(estado === 'si');
    } catch (e) { /* almacenamiento bloqueado */ }
    return new Promise((resolver) => {
      let listo = false;
      const fin = (ok) => {
        if (listo) return;
        listo = true;
        try { sessionStorage.setItem('cafe-ai-mosaicos', `${ok ? 'si' : 'no'}:${Date.now()}`); } catch (e) { /* sin almacenamiento */ }
        resolver(ok);
      };
      const prueba = new Image();
      prueba.onload = () => fin(true);
      prueba.onerror = () => fin(false);
      setTimeout(() => fin(false), 6000);
      prueba.src = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/0/0/0';
    });
  })();

  function crearMapa(el, plano) {
    const modo = el.dataset.mode || 'mini';
    const interactivo = modo !== 'mini';
    const mapa = L.map(el, {
      zoomControl: interactivo, attributionControl: true,
      scrollWheelZoom: modo === 'edit', dragging: interactivo, doubleClickZoom: interactivo,
      boxZoom: false, keyboard: interactivo, touchZoom: interactivo,
    });
    mapa.attributionControl.setPrefix(false);
    let capaBase = null;
    let tipo = 'satelite';
    hayMosaicos.then((ok) => {
      if (ok) {
        capaBase = TILES[tipo]().addTo(mapa);
      } else {
        el.classList.add('sin-mosaicos');
        const aviso = L.control({ position: 'bottomleft' });
        aviso.onAdd = () => {
          const d = L.DomUtil.create('div', 'mapa-sin-internet');
          d.textContent = 'Sin internet: el mapa satelital no está disponible. Use la vista «Plano».';
          return d;
        };
        aviso.addTo(mapa);
      }
    });
    const capaTerreno = L.layerGroup().addTo(mapa);
    let marcador = null;
    let manija = null;
    let estado = { ...plano };
    let seleccionado = null;
    let yaAjustado = false;

    const boton = L.control({ position: 'topright' });
    boton.onAdd = () => {
      const b = L.DomUtil.create('button', 'map-toggle');
      b.type = 'button';
      b.textContent = 'Mapa';
      b.title = 'Cambiar entre satélite y mapa';
      L.DomEvent.disableClickPropagation(b);
      b.addEventListener('click', () => {
        if (!capaBase) return;  // sin internet no hay mosaicos que cambiar
        mapa.removeLayer(capaBase);
        tipo = tipo === 'satelite' ? 'mapa' : 'satelite';
        capaBase = TILES[tipo]().addTo(mapa);
        b.textContent = tipo === 'satelite' ? 'Mapa' : 'Satélite';
      });
      return b;
    };
    boton.addTo(mapa);

    const emitir = (nombre, detail) => el.dispatchEvent(new CustomEvent(nombre, { detail }));

    /* ---- Manijas estilo Word (solo modo edit) ---- */
    const MIN_LADO = 10;
    const ESQUINAS = [[-1, 1], [0, 1], [1, 1], [1, 0], [1, -1], [0, -1], [-1, -1], [-1, 0]];
    const manijas = [];
    let manijaRotar = null;
    let etiquetaMedidas = null;
    let arrastrando = null;
    let inicio = null;

    const girar = ([x, y], grados) => {
      const a = (grados * Math.PI) / 180;
      return [x * Math.cos(a) + y * Math.sin(a), -x * Math.sin(a) + y * Math.cos(a)];
    };
    const aMetros = (latlng, lat0, lon0) => [
      (latlng.lng - lon0) * 111320 * Math.cos((lat0 * Math.PI) / 180),
      (latlng.lat - lat0) * 111320,
    ];
    const cursor = (sx, sy) => (sx && sy ? (sx * sy > 0 ? 'nesw' : 'nwse') : sx ? 'ew' : 'ns');
    const fmt = (n, d = 0) => n.toLocaleString('es', { maximumFractionDigits: d, minimumFractionDigits: d });

    function redimensionar(sx, sy, latlng) {
      const s0 = inicio;
      const [px, py] = girar(aMetros(latlng, s0.lat, s0.lon), -s0.rot);
      const ax = -sx * s0.ancho / 2;
      const ay = -sy * s0.alto / 2;
      let ancho = sx ? Math.max(MIN_LADO, sx * (px - ax)) : s0.ancho;
      let alto = sy ? Math.max(MIN_LADO, sy * (py - ay)) : s0.alto;
      // Proporción permitida 0,3–3 (la misma que valida el servidor).
      if (ancho / alto > 3) { if (sx && !sy) ancho = alto * 3; else alto = ancho / 3; }
      if (ancho / alto < 0.3) { if (sx && !sy) ancho = alto * 0.3; else alto = ancho / 0.3; }
      const centro = girar([sx ? ax + (sx * ancho) / 2 : 0, sy ? ay + (sy * alto) / 2 : 0], s0.rot);
      const [lat, lon] = T.aLatLon(centro, s0.lat, s0.lon);
      estado = { ...estado, lat, lon, area: (ancho * alto) / 10000, proporcion: ancho / alto };
      dibujar(false);
      emitir('finca:resized', { lat, lon, area: estado.area, proporcion: estado.proporcion });
    }

    function rotar(latlng) {
      const [dx, dy] = aMetros(latlng, inicio.lat, inicio.lon);
      let grados = (Math.atan2(dx, dy) * 180) / Math.PI;
      const cercano = Math.round(grados / 15) * 15;
      grados = Math.abs(grados - cercano) < 3 ? cercano : Math.round(grados); // imán cada 15°
      estado = { ...estado, rotacion: ((grados + 540) % 360) - 180 };
      dibujar(false);
      emitir('finca:rotated', { rotacion: estado.rotacion });
    }

    function empezar(marcador, g) {
      arrastrando = marcador;
      inicio = { lat: g.plano.lat, lon: g.plano.lon, ancho: g.ancho, alto: g.alto, rot: g.plano.rotacion };
      el.classList.add('is-transforming');
    }
    function terminar() {
      arrastrando = null;
      el.classList.remove('is-transforming');
      dibujar(false);
    }

    function dibujarManijas(g, ll) {
      const rot = g.plano.rotacion;
      const enLocal = (x, y) => ll(girar([x, y], rot));
      ESQUINAS.forEach(([sx, sy], idx) => {
        const pos = enLocal((sx * g.ancho) / 2, (sy * g.alto) / 2);
        let m = manijas[idx];
        if (!m) {
          m = L.marker(pos, {
            draggable: true, zIndexOffset: 1200, keyboard: false,
            icon: L.divIcon({ className: `terrain-handle ${sx && sy ? 'is-corner' : 'is-edge'} cursor-${cursor(sx, sy)}`, html: '<span></span>', iconSize: [14, 14], iconAnchor: [7, 7] }),
          }).addTo(mapa);
          m.on('dragstart', () => empezar(m, T.geometria(estado)));
          m.on('drag', (ev) => redimensionar(sx, sy, ev.target.getLatLng()));
          m.on('dragend', terminar);
          manijas[idx] = m;
        } else if (arrastrando !== m) {
          m.setLatLng(pos);
        }
      });
      const posRotar = enLocal(0, g.alto / 2 + Math.max(g.alto * 0.2, 14));
      if (!manijaRotar) {
        manijaRotar = L.marker(posRotar, {
          draggable: true, zIndexOffset: 1300, title: 'Arrastre para rotar (se ajusta cada 15°)',
          icon: L.divIcon({ className: 'terrain-rotate', html: '<span>⟳</span>', iconSize: [26, 26], iconAnchor: [13, 13] }),
        }).addTo(mapa);
        manijaRotar.on('dragstart', () => empezar(manijaRotar, T.geometria(estado)));
        manijaRotar.on('drag', (ev) => rotar(ev.target.getLatLng()));
        manijaRotar.on('dragend', terminar);
      } else if (arrastrando !== manijaRotar) {
        manijaRotar.setLatLng(posRotar);
      }
      const posEtiqueta = enLocal(0, -g.alto / 2 - Math.max(g.alto * 0.14, 10));
      const texto = `${fmt(g.ancho)} × ${fmt(g.alto)} m · ${fmt(g.plano.area, 2)} ha · ${Math.round(rot)}°`;
      if (!etiquetaMedidas) {
        etiquetaMedidas = L.marker(posEtiqueta, {
          interactive: false, zIndexOffset: 1000,
          icon: L.divIcon({ className: 'terrain-dims', html: `<span>${texto}</span>`, iconSize: null }),
        }).addTo(mapa);
      } else {
        etiquetaMedidas.setLatLng(posEtiqueta);
        etiquetaMedidas.getElement()?.querySelector('span')?.replaceChildren(texto);
      }
    }

    function dibujar(ajustar) {
      capaTerreno.clearLayers();
      const g = T.geometria(estado);
      const { lat, lon } = g.plano;
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
        mapa.setView([4.6, -74.1], 5);
        el.classList.add('is-empty');
        emitir('finca:drawn', g);
        return;
      }
      el.classList.remove('is-empty');
      const ll = (p) => T.aLatLon(p, lat, lon);
      g.celdas.forEach((celda) => {
        const clases = ['terrain-cell'];
        clases.push(celda.activo ? `estado-${celda.estado}` : 'is-idle');
        if (celda.numero === seleccionado) clases.push('is-selected');
        if (modo === 'full' && celda.activo) clases.push('is-clickable');
        const poligono = L.polygon(celda.puntos.map(ll), {
          className: clases.join(' '), weight: 1, interactive: modo === 'full' && celda.activo,
        }).addTo(capaTerreno);
        if (modo === 'full' && celda.activo) {
          poligono.bindTooltip(`${celda.nombre} · ${T.ESTADOS[celda.estado].nombre}`, { sticky: true, className: 'terrain-tooltip' });
          poligono.on('click', () => { seleccionado = celda.numero; dibujar(false); emitir('finca:lote', celda); });
        }
        if (modo !== 'mini' && celda.activo && g.celdas.length <= 24) {
          L.marker(ll(celda.centro), {
            interactive: false,
            icon: L.divIcon({ className: `terrain-label estado-${celda.estado}`, html: `<span>L${celda.numero}</span>`, iconSize: null }),
          }).addTo(capaTerreno);
        }
      });
      L.polygon(g.contorno.map(ll), { className: 'terrain-outline', weight: 2, fill: false, interactive: false }).addTo(capaTerreno);

      if (modo === 'edit') {
        if (!marcador) {
          marcador = L.marker([lat, lon], {
            draggable: true, zIndexOffset: 1000,
            icon: L.divIcon({ className: 'terrain-pin', html: '<span></span>', iconSize: [22, 22], iconAnchor: [11, 11] }),
          }).addTo(mapa);
          marcador.on('drag', (ev) => {
            const p = ev.target.getLatLng();
            estado = { ...estado, lat: p.lat, lon: p.lng };
            dibujar(false);
            emitir('finca:moved', { lat: p.lat, lon: p.lng });
          });
        } else {
          marcador.setLatLng([lat, lon]);
        }
        dibujarManijas(g, ll);
      }
      if (ajustar || !yaAjustado) {
        const bounds = L.latLngBounds(g.contorno.map(ll));
        mapa.fitBounds(bounds, { padding: modo === 'mini' ? [18, 18] : [44, 44], maxZoom: 18 });
        yaAjustado = true;
      }
      emitir('finca:drawn', g);
    }

    if (modo === 'edit') {
      mapa.on('click', (ev) => {
        estado = { ...estado, lat: ev.latlng.lat, lon: ev.latlng.lng };
        dibujar(false);
        emitir('finca:moved', { lat: ev.latlng.lat, lon: ev.latlng.lng });
      });
    }

    dibujar(true);
    new ResizeObserver(() => mapa.invalidateSize()).observe(el);
    return {
      mapa,
      actualizar(cambios, ajustar = false) { estado = { ...estado, ...cambios }; dibujar(ajustar); },
      seleccionar(numero) { seleccionado = numero; dibujar(false); },
      estadoLote(numero, nuevo) {
        const estados = { ...(estado.estados || {}) };
        estados[String(numero)] = { ...(estados[String(numero)] || {}), ...nuevo };
        estado = { ...estado, estados };
        dibujar(false);
      },
    };
  }

  /* Formulario: autocompletado de dirección y controles del terreno. */
  function conectarFormulario(el, control) {
    const form = el.closest('form') || document;
    const q = (sel) => form.querySelector(sel);
    const direccion = q('#id_ubicacion');
    const lat = q('#id_latitud');
    const lon = q('#id_longitud');
    const lista = q('[data-geo-results]');
    const estadoBusqueda = q('[data-geo-status]');
    const campos = {
      area: q('#id_area_ha'), lotes: q('#id_lotes'), rotacion: q('#id_rotacion'),
      proporcion: q('#id_proporcion'), columnas: q('#id_columnas'),
    };
    let temporizador = null;
    let peticion = 0;

    const fijar = (la, lo) => { lat.value = la.toFixed(6); lon.value = lo.toFixed(6); };
    const mensaje = (texto) => { if (estadoBusqueda) estadoBusqueda.textContent = texto; };
    const salidas = () => {
      form.querySelectorAll('[data-output-for]').forEach((out) => {
        const input = q(`#${out.dataset.outputFor}`);
        const v = T.num(input?.value, 0);
        out.textContent = out.dataset.format === 'grados' ? `${Math.round(v)}°` : v.toLocaleString('es', { maximumFractionDigits: 2 });
      });
    };
    const leer = () => ({
      area: T.num(campos.area.value, 2), lotes: T.num(campos.lotes.value, 4), rotacion: T.num(campos.rotacion.value, 0),
      proporcion: T.num(campos.proporcion.value, 1.4), columnas: T.num(campos.columnas.value, 0),
    });

    el.addEventListener('finca:moved', (ev) => { fijar(ev.detail.lat, ev.detail.lon); mensaje('Ubicación ajustada manualmente.'); });
    el.addEventListener('finca:rotated', (ev) => { campos.rotacion.value = ev.detail.rotacion; salidas(); });
    el.addEventListener('finca:resized', (ev) => {
      const d = ev.detail;
      fijar(d.lat, d.lon);
      campos.area.value = d.area.toFixed(2);
      campos.proporcion.value = d.proporcion.toFixed(2);
    });
    const medidas = form.querySelector('[data-medidas]');
    el.addEventListener('finca:drawn', (ev) => {
      if (medidas) medidas.textContent = `${Math.round(ev.detail.ancho)} × ${Math.round(ev.detail.alto)} m`;
    });
    // Estado de cada lote desde la lista del formulario: se refleja en el mapa al instante.
    form.querySelectorAll('[data-lote-row]').forEach((fila) => {
      fila.querySelectorAll('input[type=radio]').forEach((radio) => radio.addEventListener('change', () => {
        const numero = Number(fila.dataset.loteRow);
        control.estadoLote(numero, { estado: radio.value });
        fila.querySelector('[data-lote-row-code]').className = `lote-code estado-${radio.value}`;
      }));
    });
    Object.values(campos).forEach((input) => input?.addEventListener('input', () => { salidas(); control.actualizar(leer()); }));
    form.querySelectorAll('[data-rotar]').forEach((b) => b.addEventListener('click', () => {
      const r = ((T.num(campos.rotacion.value, 0) + T.num(b.dataset.rotar, 0) + 540) % 360) - 180;
      campos.rotacion.value = r;
      salidas();
      control.actualizar(leer());
    }));
    form.querySelector('[data-terreno-reset]')?.addEventListener('click', () => {
      campos.rotacion.value = 0; campos.proporcion.value = 1.4; campos.columnas.value = 0;
      salidas();
      control.actualizar(leer(), true);
    });
    form.querySelector('[data-terreno-centrar]')?.addEventListener('click', () => control.actualizar({}, true));
    salidas();
    // Tras un error de validación los campos traen lo enviado: el mapa parte de ellos.
    control.actualizar({ ...leer(), lat: T.num(lat.value, NaN), lon: T.num(lon.value, NaN) }, true);

    const PRECISAS = ['exacta', 'coordenadas'];
    const AVISOS = {
      exacta: 'Dirección exacta encontrada.',
      coordenadas: 'Ubicado con las coordenadas.',
      calle: 'Calle ubicada: arrastre el punto azul hasta el predio.',
      lugar: 'Lugar ubicado: ajuste el punto azul si la finca está a un lado.',
      vereda: 'Ubicación aproximada de la localidad o vereda: arrastre el punto azul hasta la finca.',
      municipio: 'Ubicación aproximada del municipio: acerque el mapa y arrastre el punto azul hasta la finca.',
      region: 'Ubicación muy general: acerque el mapa y haga clic sobre la finca.',
    };

    async function buscar(texto, conEnter) {
      if (texto.length < 3) return;
      const id = ++peticion;
      mensaje('Buscando en varios mapas…');
      try {
        const respuesta = await fetch(`${el.dataset.geocoder}?q=${encodeURIComponent(texto)}`);
        const datos = await respuesta.json();
        if (id !== peticion) return;
        lista.innerHTML = '';
        const resultados = datos.resultados || [];
        if (!resultados.length) {
          lista.hidden = true;
          mensaje(datos.error || 'No se encontró esa dirección. Pruebe con «vereda, municipio», pegue coordenadas o un enlace de Google Maps, o haga clic en el mapa.');
          return;
        }
        // Enter elige directo cuando no hay dudas; si hay varias opciones, se muestran.
        if (conEnter && (resultados.length === 1 || PRECISAS.includes(resultados[0].precision))) {
          elegir(resultados[0], datos.aproximado);
          return;
        }
        resultados.forEach((r) => {
          const item = document.createElement('button');
          item.type = 'button';
          item.className = 'geo-result';
          item.innerHTML = '<span class="geo-result-copy"><strong></strong><small></small></span><span class="geo-badge"></span>';
          item.querySelector('strong').textContent = r.nombre;
          item.querySelector('small').textContent = [r.detalle, r.fuente].filter(Boolean).join(' · ');
          const badge = item.querySelector('.geo-badge');
          badge.textContent = r.precision_nombre;
          badge.dataset.precision = r.precision;
          item.addEventListener('click', () => elegir(r, datos.aproximado));
          lista.appendChild(item);
        });
        lista.hidden = false;
        mensaje(datos.aproximado
          ? 'No encontramos el lugar exacto; estas son las coincidencias más cercanas.'
          : `${resultados.length} coincidencia${resultados.length === 1 ? '' : 's'}. Seleccione una.`);
      } catch (e) {
        if (id === peticion) mensaje('Sin conexión con el servicio de mapas.');
      }
    }

    function elegir(r, aproximado) {
      lista.hidden = true;
      if (r.precision !== 'coordenadas') {
        direccion.value = [r.nombre, r.detalle].filter(Boolean).join(', ').split(', ').slice(0, 4).join(', ');
      } else if (/https?:\/\//.test(direccion.value)) {
        direccion.value = r.nombre;
      }
      fijar(r.lat, r.lon);
      control.actualizar({ lat: r.lat, lon: r.lon }, true);
      if (!PRECISAS.includes(r.precision)) control.mapa.setZoom(Math.min(control.mapa.getZoom(), r.precision === 'municipio' ? 14 : 16));
      mensaje((aproximado ? 'Coincidencia aproximada. ' : '') + (AVISOS[r.precision] || AVISOS.lugar));
    }

    // Ubicación del dispositivo (útil estando en la finca).
    q('[data-geo-gps]')?.addEventListener('click', () => {
      if (!navigator.geolocation) { mensaje('Tu navegador no permite obtener la ubicación.'); return; }
      mensaje('Obteniendo la ubicación…');
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const { latitude: la, longitude: lo, accuracy } = pos.coords;
          elegir({ lat: la, lon: lo, precision: 'coordenadas', nombre: `${la.toFixed(6)}, ${lo.toFixed(6)}` });
          mensaje(`Ubicación del dispositivo (precisión ±${Math.round(accuracy)} m). Ajuste el punto azul si hace falta.`);
        },
        (err) => mensaje(err.code === 1 ? 'Permiso de ubicación denegado en el navegador.' : 'No se pudo obtener la ubicación.'),
        { enableHighAccuracy: true, timeout: 12000 },
      );
    });

    lista?.addEventListener('keydown', (ev) => {
      const items = [...lista.querySelectorAll('.geo-result')];
      const i = items.indexOf(document.activeElement);
      if (ev.key === 'ArrowDown') { ev.preventDefault(); items[Math.min(i + 1, items.length - 1)]?.focus(); }
      if (ev.key === 'ArrowUp') { ev.preventDefault(); (i <= 0 ? direccion : items[i - 1]).focus(); }
      if (ev.key === 'Escape') { lista.hidden = true; direccion.focus(); }
    });

    direccion?.addEventListener('input', () => {
      clearTimeout(temporizador);
      const texto = direccion.value.trim();
      if (texto.length < 4) { lista.hidden = true; return; }
      temporizador = setTimeout(() => buscar(texto, false), 700);
    });
    direccion?.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); clearTimeout(temporizador); buscar(direccion.value.trim(), true); }
      if (ev.key === 'Escape') lista.hidden = true;
      if (ev.key === 'ArrowDown' && !lista.hidden) { ev.preventDefault(); lista.querySelector('.geo-result')?.focus(); }
    });
    q('[data-geo-search]')?.addEventListener('click', () => buscar(direccion.value.trim(), true));
    document.addEventListener('click', (ev) => { if (!ev.target.closest('.geo-field')) lista.hidden = true; });
  }

  const instancias = new Map();
  document.querySelectorAll('[data-finca-map]').forEach((el) => {
    const resumen = el.closest('.map-card')?.querySelector('[data-terrain-summary]');
    el.addEventListener('finca:drawn', (ev) => {
      if (!resumen) return;
      const g = ev.detail;
      resumen.textContent = `${Math.round(g.ancho)} × ${Math.round(g.alto)} m · ${g.plano.lotes} lotes · ${Math.round(g.plano.rotacion)}°`;
    });
    const control = crearMapa(el, T.leerPlano(el));
    instancias.set(el, control);
    if (el.dataset.mode === 'edit') conectarFormulario(el, control);
  });

  window.FincaMap = { get: (el) => instancias.get(el) };
})();
