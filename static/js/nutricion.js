/* Plan nutricional: calendario climático (SVG), ventana de aplicación de 7 días, barras de cobertura y costos. */
(() => {
  const nodo = document.getElementById('plan-graficas');
  if (!nodo) return;
  const datos = JSON.parse(nodo.textContent);
  const NS = 'http://www.w3.org/2000/svg';
  const REDUCIDO = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const oscuro = () => document.documentElement.dataset.theme === 'carbon-gray-100';
  const miles = (v) => Math.round(v).toLocaleString('es-CO');
  const el = (tag, attrs = {}, padre) => {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
    if (padre) padre.appendChild(e);
    return e;
  };
  const MESES_LARGO = { ene: 'enero', feb: 'febrero', mar: 'marzo', abr: 'abril', may: 'mayo', jun: 'junio', jul: 'julio',
    ago: 'agosto', sep: 'septiembre', oct: 'octubre', nov: 'noviembre', dic: 'diciembre' };

  /* ---------- Calendario climático ---------- */
  const contenedor = document.querySelector('[data-clima-chart]');
  function dibujarClima() {
    if (!contenedor) return;
    contenedor.innerHTML = '';
    const W = Math.max(contenedor.clientWidth, 320), H = 250;
    const m = { l: 44, r: 12, t: 40, b: 30 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;
    const valores = datos.meses.map((x) => x.lluvia);
    const paso = Math.max(...valores, datos.umbral) > 500 ? 200 : 100;
    const max = Math.ceil((Math.max(...valores, datos.umbral) * 1.08) / paso) * paso;
    const y = (v) => m.t + ph * (1 - v / max);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H });
    const defs = el('defs', {}, svg);
    const patron = el('pattern', { id: 'cc-rayas', width: 5, height: 5, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
    el('rect', { width: 5, height: 5, style: 'fill:var(--pn-seco)' }, patron);
    el('line', { x1: 0, y1: 0, x2: 0, y2: 5, style: 'stroke:var(--line-strong);stroke-width:1.4' }, patron);

    for (let v = 0; v <= max; v += paso) {
      el('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: 'cc-grid' }, svg);
      const t = el('text', { x: m.l - 8, y: y(v) + 3, 'text-anchor': 'end', 'font-size': 10 }, svg);
      t.textContent = v === 0 ? '0' : `${v}`;
    }
    const tu = el('text', { x: m.l - 8, y: m.t - 24, 'text-anchor': 'end', 'font-size': 10 }, svg);
    tu.textContent = 'mm/mes';
    el('line', { x1: m.l, x2: W - m.r, y1: y(datos.umbral), y2: y(datos.umbral), class: 'cc-umbral' }, svg);
    const tUmbral = el('text', { x: W - m.r, y: y(datos.umbral) - 5, 'text-anchor': 'end', 'font-size': 10 }, svg);
    tUmbral.textContent = `húmedo ≥ ${datos.umbral} mm`;

    const banda = pw / 12, ancho = Math.min(banda * 0.62, 44);
    const tip = document.createElement('div');
    tip.className = 'cc-tip';
    contenedor.appendChild(tip);
    datos.meses.forEach((mes, i) => {
      const g = el('g', { class: 'cc-grupo' }, svg);
      const x = m.l + i * banda + (banda - ancho) / 2;
      const top = y(mes.lluvia), base = y(0), r = Math.min(4, ancho / 2, base - top);
      const color = mes.seco ? 'url(#cc-rayas)' : mes.humedo ? 'var(--pn-lluvia)' : 'var(--pn-lluvia-suave)';
      const barra = el('path', {
        class: 'cc-barra',
        d: `M${x},${base} V${top + r} Q${x},${top} ${x + r},${top} H${x + ancho - r} Q${x + ancho},${top} ${x + ancho},${top + r} V${base} Z`,
        style: `fill:${color};${REDUCIDO ? '' : `transform-box:fill-box;transform-origin:bottom;animation:cc-crecer 800ms cubic-bezier(.4,.14,.3,1) ${i * 45}ms backwards`}`,
      }, g);
      if (mes.seco) barra.setAttribute('stroke', 'var(--line-strong)');
      const etiqueta = el('text', { x: x + ancho / 2, y: H - m.b + 16, 'text-anchor': 'middle', 'font-size': 10 }, svg);
      etiqueta.textContent = mes.mes;
      if (i === 0 || mes.mes === 'ene') {
        const anio = el('text', { x: x + ancho / 2, y: H - 2, 'text-anchor': 'middle', 'font-size': 9 }, svg);
        anio.textContent = mes.anio;
      }
      mes.marcas.forEach((marca, k) => {
        const esCal = marca === 'Cal';
        const pin = el('g', { class: `cc-pin${esCal ? ' is-cal' : ''}` }, g);
        const py = m.t - 30 + k * 0;
        const px = x + ancho / 2 + (mes.marcas.length > 1 ? (k - (mes.marcas.length - 1) / 2) * 30 : 0);
        el('line', { x1: px, x2: px, y1: py + 16, y2: top - 2 }, pin);
        el('rect', { x: px - 14, y: py, width: 28, height: 16, rx: 2 }, pin);
        const t = el('text', { x: px, y: py + 11.5, 'text-anchor': 'middle', 'font-size': 10 }, pin);
        t.textContent = marca;
        if (!REDUCIDO) pin.style.cssText = `animation:reveal-up 600ms cubic-bezier(0,0,.38,.9) ${500 + i * 45}ms backwards`;
      });
      const zona = el('rect', { x: m.l + i * banda, y: m.t - 34, width: banda, height: ph + 34, fill: 'transparent' }, g);
      zona.addEventListener('pointerenter', () => {
        const estado = mes.seco ? 'seco: no fertilizar' : mes.humedo ? 'húmedo' : 'transición';
        const marcas = mes.marcas.length ? ` · ${mes.marcas.map((x) => (x === 'Cal' ? 'encalado' : `fracción ${x.slice(1)}`)).join(', ')}` : '';
        tip.innerHTML = `<b>${MESES_LARGO[mes.mes]} ${mes.anio}</b><br>${miles(mes.lluvia)} mm · ${estado}${marcas}`;
        tip.style.left = `${((x + ancho / 2) / W) * 100}%`;
        tip.style.top = `${(Math.min(top, m.t) / H) * 100}%`;
        tip.classList.add('is-on');
      });
      zona.addEventListener('pointerleave', () => tip.classList.remove('is-on'));
    });
    contenedor.prepend(svg);
  }
  dibujarClima();
  let espera;
  window.addEventListener('resize', () => { clearTimeout(espera); espera = setTimeout(dibujarClima, 150); });

  /* ---------- Ventana de aplicación (pronóstico 7 días) ---------- */
  const ventana = document.querySelector('[data-pronostico]');
  const url = ventana?.dataset.pronostico;
  if (url) {
    const cont = ventana.querySelector('[data-dias]');
    const mejorEl = ventana.querySelector('[data-mejor]');
    const NOMBRE = { ideal: 'Ideal', aceptable: 'Aceptable', espera: 'Suelo seco', no: 'No aplicar' };
    const LARGO = { lun: 'lunes', mar: 'martes', 'mié': 'miércoles', jue: 'jueves', vie: 'viernes', 'sáb': 'sábado', dom: 'domingo' };
    fetch(url, { headers: { 'X-Requested-With': 'fetch' } })
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((v) => {
        cont.innerHTML = '';
        const maxLluvia = Math.max(30, ...v.dias.map((d) => d.lluvia));
        v.dias.forEach((d, i) => {
          const dia = document.createElement('div');
          const esMejor = v.mejor && v.mejor.fecha === d.fecha;
          dia.className = `pn-dia e-${d.estado}${esMejor ? ' is-mejor' : ''}${d.es_hoy ? ' is-hoy' : ''}`;
          dia.style.setProperty('--i', i);
          dia.title = `${d.motivo}. Lluvia 48 h: ${d.lluvia48} mm`;
          dia.innerHTML = `<b>${d.dia}</b><span class="pn-dia-num">${d.numero}</span>
            <span class="pn-gota" aria-hidden="true"><i style="--h:0%"></i></span>
            <span class="pn-mm">${String(d.lluvia).replace('.', ',')} mm</span>
            <small>${d.prob ?? '—'} % prob.</small><span class="pn-sem">${NOMBRE[d.estado]}</span>`;
          cont.appendChild(dia);
          requestAnimationFrame(() => requestAnimationFrame(() => {
            dia.querySelector('.pn-gota i').style.setProperty('--h', `${Math.min(d.lluvia / maxLluvia, 1) * 100}%`);
          }));
        });
        if (v.mejor) {
          mejorEl.innerHTML = `<b>★ ${LARGO[v.mejor.dia] || v.mejor.dia} ${v.mejor.numero}</b>${v.mejor.motivo}. Aplica temprano en la mañana.`;
        } else {
          mejorEl.innerHTML = '<b style="color:var(--pn-no)">Sin ventana esta semana</b>Espera: lluvias fuertes o suelo seco en los próximos días.';
        }
      })
      .catch(() => {
        cont.innerHTML = '<p class="pn-vacio">No se pudo consultar el pronóstico en este momento. Revisa tu conexión y recarga la página.</p>';
      });
  }

  /* ---------- Barras de cobertura ---------- */
  const barras = document.querySelector('.pn-barras');
  if (barras) setTimeout(() => barras.classList.add('is-lista'), REDUCIDO ? 0 : 350);

  /* ---------- Costo por producto (barra apilada) ---------- */
  const costos = document.querySelector('[data-costos]');
  const ORDEN = ['urea', 'kcl', 'dap', 'kieserita', 'borax', 'sulfato_amonio', 'sop', 'dolomita'];
  const PALETA = {
    claro: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#4a3aa7', '#e34948'],
    oscuro: ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#008300', '#9085e9', '#e66767'],
  };
  function dibujarCostos() {
    if (!costos || !datos.costos.length) return;
    const total = datos.costos.reduce((s, c) => s + c.costo, 0) || 1;
    const paleta = PALETA[oscuro() ? 'oscuro' : 'claro'];
    const color = (codigo) => {
      const i = ORDEN.indexOf(codigo === 'cal_agricola' ? 'dolomita' : codigo);
      return i >= 0 ? paleta[i] : '#8d8d8d';
    };
    costos.innerHTML = '<div class="pn-costos-barra" role="img" aria-label="Participación de cada producto en el costo"></div><ul class="pn-costos-leyenda"></ul>';
    const barra = costos.firstElementChild, leyenda = costos.lastElementChild;
    datos.costos.forEach((c) => {
      const pct = (c.costo * 100) / total;
      const seg = document.createElement('span');
      seg.style.background = color(c.codigo);
      seg.title = `${c.nombre}: $${miles(c.costo)} (${pct.toFixed(1).replace('.', ',')} %)`;
      barra.appendChild(seg);
      requestAnimationFrame(() => requestAnimationFrame(() => { seg.style.width = `${pct}%`; }));
      const li = document.createElement('li');
      li.innerHTML = `<i style="background:${color(c.codigo)}"></i>${c.nombre} <em>${pct.toFixed(0)} %</em>`;
      leyenda.appendChild(li);
    });
  }
  dibujarCostos();
  new MutationObserver(() => { dibujarCostos(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  /* ---------- Confirmaciones ---------- */
  document.addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-confirmar]');
    if (b && !window.confirm(b.dataset.confirmar)) ev.preventDefault();
  });
})();
