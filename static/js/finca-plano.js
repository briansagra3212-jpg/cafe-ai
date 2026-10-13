/* Plano dibujado de la finca (SVG, sin satélite): terreno rotado, surcos de café y lotes por estado.
   Uso: <div data-finca-plano data-plano='{...}' data-selected="3" data-selectable></div>
   Emite "plano:lote" con la celda elegida. Requiere terreno.js. */
(function () {
  if (!window.Terreno) return;
  const T = window.Terreno;
  const W = 320;
  const H = 210;
  const PAD = 26;
  let uid = 0;

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pts = (lista) => lista.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');

  function escalaBonita(metros) {
    const base = 10 ** Math.floor(Math.log10(metros));
    return [1, 2, 5, 10].map((m) => m * base).filter((v) => v <= metros).pop() || base;
  }

  function dibujar(el, plano, opciones) {
    const id = el.dataset.planoUid || (el.dataset.planoUid = `pl${++uid}`);
    const g = T.geometria(plano);
    const todos = g.contorno;
    const xs = todos.map((p) => p[0]);
    const ys = todos.map((p) => p[1]);
    const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const escala = Math.min((W - PAD * 2) / (maxX - minX), (H - PAD * 2) / (maxY - minY));
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    const px = ([x, y]) => [W / 2 + (x - cx) * escala, H / 2 - (y - cy) * escala];
    const rot = g.plano.rotacion;
    const a = (rot * Math.PI) / 180;
    const girar = ([x, y]) => [x * Math.cos(a) + y * Math.sin(a), -x * Math.sin(a) + y * Math.cos(a)];

    // Curvas de nivel decorativas (deterministas).
    let curvas = '';
    for (let i = 0; i < 7; i++) {
      const y0 = 18 + i * 30;
      const amp = 6 + (i % 3) * 3;
      curvas += `<path d="M-10 ${y0} C ${W * 0.25} ${y0 - amp}, ${W * 0.45} ${y0 + amp * 1.4}, ${W * 0.7} ${y0 - amp * 0.6} S ${W + 10} ${y0 + amp}, ${W + 20} ${y0}" />`;
    }

    // Lotes con surcos de café.
    let celdas = '';
    let surcos = '';
    let etiquetas = '';
    const anchoCelda = g.ancho / g.columnas;
    const altoCelda = g.alto / g.filas;
    const paso = Math.max(6 / escala, Math.min(anchoCelda, altoCelda) / 7);
    g.celdas.forEach((celda) => {
      const poly = pts(celda.puntos.map(px));
      const sel = opciones.seleccionado === celda.numero;
      const clase = celda.activo ? `lote estado-${celda.estado}${sel ? ' is-selected' : ''}${opciones.seleccionable ? ' is-clickable' : ''}` : 'lote is-idle';
      celdas += `<polygon class="${clase}" points="${poly}" data-numero="${celda.numero}"${celda.activo ? ` tabindex="${opciones.seleccionable ? 0 : -1}" role="${opciones.seleccionable ? 'button' : 'img'}" aria-label="${esc(celda.nombre)}: ${T.ESTADOS[celda.estado].nombre}"` : ''}><title>${esc(celda.nombre)}${celda.activo ? ` · ${T.ESTADOS[celda.estado].nombre}` : ''}</title></polygon>`;
      if (!celda.activo) return;
      // Surcos: filas de matas en coordenadas locales de la celda, luego rotadas.
      const centroLocal = [celda.centro[0], celda.centro[1]];
      const inv = ([x, y]) => [x * Math.cos(-a) + y * Math.sin(-a), -x * Math.sin(-a) + y * Math.cos(-a)];
      const [lx, ly] = inv(centroLocal);
      for (let yy = ly - altoCelda / 2 + paso * 0.7; yy < ly + altoCelda / 2 - paso * 0.3; yy += paso) {
        for (let xx = lx - anchoCelda / 2 + paso * 0.6; xx < lx + anchoCelda / 2 - paso * 0.3; xx += paso) {
          const [sx, sy] = px(girar([xx, yy]));
          surcos += `<circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="1.25" class="mata estado-${celda.estado}" />`;
        }
      }
      const [tx, ty] = px(celda.centro);
      const icono = celda.estado === 'sano' ? '' : `<tspan class="lote-icono"> ${T.ESTADOS[celda.estado].icono}</tspan>`;
      etiquetas += `<text x="${tx.toFixed(1)}" y="${(ty + 3.5).toFixed(1)}" class="lote-label estado-${celda.estado}">L${celda.numero}${icono}</text>`;
    });

    // Escala gráfica.
    const metrosDisponibles = 70 / escala;
    const metros = escalaBonita(metrosDisponibles);
    const largo = metros * escala;
    const escalaSvg = `<g class="plano-escala" transform="translate(12 ${H - 12})"><rect width="${largo / 2}" height="4" y="-4" /><rect x="${largo / 2}" width="${largo / 2}" height="4" y="-4" class="alt" /><text y="-8">${metros >= 1000 ? `${metros / 1000} km` : `${metros} m`}</text></g>`;
    const norte = `<g class="plano-norte" transform="translate(${W - 20} 24)"><circle r="11" /><path d="M0 -8 L4 4 L0 1 L-4 4 Z" /><text y="-14">N</text></g>`;
    const brujula = `<text class="plano-rot" x="${W - 8}" y="${H - 10}" text-anchor="end">${Math.round(rot)}°</text>`;

    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="plano-svg" role="group" aria-label="Plano de la finca con ${g.plano.lotes} lotes">
      <defs>
        <pattern id="${id}-rayas" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" class="rayas-fondo"/><line x1="0" y1="0" x2="0" y2="6" class="rayas-linea"/></pattern>
      </defs>
      <rect width="${W}" height="${H}" class="plano-fondo" />
      <g class="plano-curvas">${curvas}</g>
      <polygon class="plano-sombra" points="${pts(g.contorno.map(px).map(([x, y]) => [x + 3, y + 4]))}" />
      <g class="plano-lotes" style="--rayas:url(#${id}-rayas)">${celdas}</g>
      <g class="plano-matas">${surcos}</g>
      <polygon class="plano-contorno" points="${pts(g.contorno.map(px))}" />
      <g class="plano-etiquetas">${etiquetas}</g>
      ${escalaSvg}${norte}${brujula}
    </svg>`;

    if (opciones.seleccionable) {
      el.querySelectorAll('polygon.lote.is-clickable').forEach((poly) => {
        const elegir = () => {
          const celda = g.celdas[Number(poly.dataset.numero) - 1];
          opciones.seleccionado = celda.numero;
          dibujar(el, plano, opciones);
          el.dispatchEvent(new CustomEvent('plano:lote', { detail: celda, bubbles: true }));
          el.querySelector(`polygon[data-numero="${celda.numero}"]`)?.focus();
        };
        poly.addEventListener('click', elegir);
        poly.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); elegir(); } });
      });
    }
    return g;
  }

  function crear(el, plano, opciones = {}) {
    let actual = plano;
    const estado = {
      seleccionado: opciones.seleccionado ?? (T.num(el.dataset.selected, 0) || null),
      seleccionable: opciones.seleccionable ?? el.hasAttribute('data-selectable'),
    };
    dibujar(el, actual, estado);
    const control = {
      actualizar(nuevo) { actual = { ...actual, ...nuevo }; dibujar(el, actual, estado); },
      seleccionar(numero) { estado.seleccionado = numero || null; dibujar(el, actual, estado); },
      permitirSeleccion(valor) { estado.seleccionable = valor; dibujar(el, actual, estado); },
    };
    el._plano = control;
    return control;
  }

  document.querySelectorAll('[data-finca-plano]').forEach((el) => crear(el, T.leerPlano(el)));
  window.FincaPlano = { crear, get: (el) => el._plano };
})();
