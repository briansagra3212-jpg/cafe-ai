/* Ficha de finca: pestañas satélite/plano y gestión de lotes (selección, nombre y estado). */
(function () {
  const app = document.querySelector('[data-lotes-app]');
  if (!app) return;
  const T = window.Terreno;
  const csrf = app.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
  const mapaEl = app.querySelector('[data-finca-map]');
  const planoEl = app.querySelector('[data-finca-plano]');
  const detalle = app.querySelector('[data-lote-detalle]');
  const vacio = app.querySelector('[data-lote-vacio]');
  const input = app.querySelector('[data-lote-input]');
  const statusEl = app.querySelector('[data-lote-status]');
  const plano = T.leerPlano(mapaEl);
  let actual = null;

  const urlLote = (numero) => app.dataset.loteUrl.replace(/\/0\/$/, `/${numero}/`);
  const $ = (sel) => app.querySelector(sel);

  // Pestañas satélite / plano.
  app.querySelectorAll('[data-vista]').forEach((tab) => {
    tab.addEventListener('click', () => {
      app.querySelectorAll('[data-vista]').forEach((t) => {
        const activo = t === tab;
        t.classList.toggle('is-active', activo);
        t.setAttribute('aria-selected', String(activo));
      });
      app.querySelectorAll('[data-vista-panel]').forEach((panel) => { panel.hidden = panel.dataset.vistaPanel !== tab.dataset.vista; });
      if (tab.dataset.vista === 'satelite') window.FincaMap?.get(mapaEl)?.mapa.invalidateSize();
    });
  });

  function contar() {
    const cuentas = { sano: 0, enfermo: 0, curado: 0 };
    Object.entries(plano.estados).forEach(([n, l]) => { if (Number(n) <= plano.lotes) cuentas[l.estado] += 1; });
    Object.entries(cuentas).forEach(([estado, n]) => { const b = app.querySelector(`[data-cuenta="${estado}"]`); if (b) b.textContent = n; });
  }

  function reflejar(numero, cambios) {
    plano.estados[String(numero)] = { ...(plano.estados[String(numero)] || {}), ...cambios };
    window.FincaMap?.get(mapaEl)?.estadoLote(numero, cambios);
    window.FincaPlano?.get(planoEl)?.actualizar({ estados: { ...plano.estados } });
    const card = document.querySelector(`[data-lote-card="${numero}"]`);
    if (card) {
      if (cambios.estado) {
        card.className = card.className.replace(/estado-\w+/, `estado-${cambios.estado}`);
        card.querySelector('[data-card-estado]').textContent = T.ESTADOS[cambios.estado].nombre;
      }
      if (cambios.nombre) card.querySelector('[data-card-nombre]').textContent = cambios.nombre;
    }
    contar();
  }

  function pintarPanel(datos) {
    vacio.hidden = true;
    detalle.hidden = false;
    $('[data-lote-code]').textContent = `L${datos.numero}`;
    $('[data-lote-code]').className = `lote-code estado-${datos.estado}`;
    $('[data-lote-nombre]').textContent = datos.nombre;
    input.value = datos.nombre_propio ?? '';
    input.placeholder = `Lote ${datos.numero}`;
    app.querySelectorAll('[data-estado]').forEach((b) => {
      const activo = b.dataset.estado === datos.estado;
      b.classList.toggle('is-active', activo);
      b.setAttribute('aria-checked', String(activo));
    });
    $('[data-lote-total]').textContent = datos.total ?? '—';
    const ultimo = $('[data-lote-ultimo]');
    ultimo.innerHTML = '';
    if (datos.ultimo) {
      const a = document.createElement('a');
      a.href = datos.ultimo.url;
      a.textContent = `${datos.ultimo.deficiencia} · ${datos.ultimo.fecha}`;
      ultimo.appendChild(a);
    } else {
      ultimo.textContent = 'Sin diagnósticos';
    }
    const id = plano.estados[String(datos.numero)]?.id;
    $('[data-lote-analizar]').href = `${app.dataset.subirUrl}${id ? `&lote=${id}` : ''}`;
    document.querySelectorAll('[data-lote-card]').forEach((c) => c.classList.toggle('is-selected', Number(c.dataset.loteCard) === datos.numero));
  }

  async function pedir(numero, cuerpo) {
    const opciones = { headers: { 'X-Requested-With': 'fetch' } };
    if (cuerpo) {
      opciones.method = 'POST';
      opciones.headers['X-CSRFToken'] = csrf;
      opciones.body = new URLSearchParams(cuerpo);
    }
    const r = await fetch(urlLote(numero), opciones);
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  async function seleccionar(numero) {
    actual = numero;
    window.FincaMap?.get(mapaEl)?.seleccionar(numero);
    window.FincaPlano?.get(planoEl)?.seleccionar(numero);
    const info = plano.estados[String(numero)] || {};
    pintarPanel({ numero, nombre: info.nombre || `Lote ${numero}`, estado: info.estado || 'sano', total: '…' });
    statusEl.textContent = '';
    try {
      const datos = await pedir(numero);
      if (actual === numero) pintarPanel(datos);
    } catch (e) {
      statusEl.textContent = 'No se pudo cargar el lote.';
    }
  }

  async function guardar(cambios, mensaje) {
    if (!actual) return;
    const numero = actual;
    statusEl.textContent = 'Guardando…';
    try {
      const datos = await pedir(numero, cambios);
      reflejar(numero, { estado: datos.estado, nombre: datos.nombre });
      if (actual === numero) pintarPanel(datos);
      statusEl.textContent = mensaje(datos);
    } catch (e) {
      statusEl.textContent = 'No se pudo guardar. Intenta de nuevo.';
    }
  }

  app.querySelectorAll('[data-estado]').forEach((b) => b.addEventListener('click', () => {
    guardar({ estado: b.dataset.estado }, (d) => `${d.nombre} marcado como ${d.estado_nombre.toLowerCase()}.`);
  }));
  $('[data-lote-guardar]').addEventListener('click', () => guardar({ nombre: input.value }, () => 'Nombre guardado.'));
  input.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); $('[data-lote-guardar]').click(); } });

  mapaEl.addEventListener('finca:lote', (ev) => seleccionar(ev.detail.numero));
  planoEl.addEventListener('plano:lote', (ev) => seleccionar(ev.detail.numero));
  document.querySelectorAll('[data-lote-card]').forEach((c) => c.addEventListener('click', () => {
    seleccionar(Number(c.dataset.loteCard));
    app.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }));

  // El plano también muestra el resumen del terreno cuando la finca no tiene coordenadas.
  const resumen = app.querySelector('[data-terrain-summary]');
  if (resumen && mapaEl.classList.contains('is-empty')) {
    app.querySelector('[data-vista="plano"]').click();
  }
  if (Number(app.dataset.elegido)) seleccionar(Number(app.dataset.elegido));
})();
