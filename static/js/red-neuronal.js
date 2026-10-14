/* Red neuronal de la hoja al cerebro: escena SVG de línea fina para el inicio de sesión y la pantalla de análisis.
   Una hoja de café (nervaduras = entradas) → red de 3 capas → cerebro de perfil. Pulsos de luz recorren rutas completas
   de la hoja al cerebro; las neuronas y las circunvoluciones se encienden a su paso. Todo se anima con CSS (sin bucle de
   JavaScript) y se detiene con «movimiento reducido».
   Uso: <div class="red-neuronal" data-red="hero|overlay"></div>. API: window.Neuro.iniciar(raiz) */
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const DUR = 4.2;            // segundos que tarda un pulso de la hoja al cerebro
  const RUTAS = 7;

  function el(tag, attrs, padre) {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => e.setAttribute(k, v));
    if (padre) padre.appendChild(e);
    return e;
  }
  const f = (n) => Math.round(n * 10) / 10;

  /* ---------- Geometría (viewBox 800 × 400) ---------- */
  // Hoja: coordenadas locales de la base (0,0) a la punta (200,0); se gira y se ubica a la izquierda.
  const HOJA = { x: 70, y: 214, giro: -17 };
  const BORDE_SUP = [[0, 0], [38, -60], [142, -64], [200, 0]];
  const BORDE_INF = [[200, 0], [140, 54], [44, 58], [0, 0]];
  const bezier = (p, t) => {
    const u = 1 - t;
    return [0, 1].map((k) => u * u * u * p[0][k] + 3 * u * u * t * p[1][k] + 3 * u * t * t * p[2][k] + t * t * t * p[3][k]);
  };
  const nervio = (t) => [200 * t, -12 * t * (1 - t)]; // nervadura central (cuadrática suave)
  const global = ([x, y]) => {
    const a = HOJA.giro * Math.PI / 180;
    return [HOJA.x + x * Math.cos(a) - y * Math.sin(a), HOJA.y + x * Math.sin(a) + y * Math.cos(a)];
  };
  const VENAS = [0.2, 0.34, 0.48, 0.62, 0.76].flatMap((t) => [
    { t, fin: bezier(BORDE_SUP, Math.min(t + 0.14, 0.9)).map((v, k) => (k ? v * 0.86 : v)) },
    { t, fin: bezier(BORDE_INF.slice().reverse(), Math.min(t + 0.14, 0.9)).map((v, k) => (k ? v * 0.86 : v)) },
  ]);

  // Red: tres capas (3 · 4 · 3 neuronas)
  const CAPAS = [[330, [150, 202, 254]], [420, [124, 176, 228, 280]], [510, [150, 202, 254]]]
    .map(([x, ys]) => ys.map((y) => [x, y]));

  // Cerebro de perfil (mirando a la izquierda), coordenadas locales 0–190 × 0–155
  const CEREBRO = { x: 575, y: 118, escala: 1.05 };
  const SILUETA = 'M18 92C6 70 14 40 40 27C58 10 92 4 118 11C146 8 172 22 181 48C192 66 189 92 172 104C164 112 151 114 141 110' +
    'C146 124 136 137 120 135C110 133 104 127 102 121C92 125 78 123 70 117C56 123 40 121 30 111C22 104 18 98 18 92Z';
  const SURCOS = [
    'M30 64C40 56 50 62 56 52C62 42 74 46 80 35',
    'M58 78C70 70 80 76 88 64C94 55 104 58 108 48',
    'M44 97C62 89 84 91 100 83C110 77 118 79 126 72',
    'M104 15C98 34 108 47 99 66',
    'M120 29C128 42 140 39 147 52C152 62 164 60 169 73',
    'M116 63C126 71 138 66 146 79C152 87 160 85 166 93',
    'M70 107C86 100 98 106 113 99',
    'M112 122C124 124 136 122 142 114',
  ];
  const ENTRADAS = [[30, 64], [58, 78], [44, 97]]; // inicio de los surcos frontales: allí llegan los axones
  const cerebro = ([x, y]) => [CEREBRO.x + x * CEREBRO.escala, CEREBRO.y + y * CEREBRO.escala];

  const curva = (a, b, tension = 0.45) => {
    const dx = (b[0] - a[0]) * tension;
    return `C${f(a[0] + dx)} ${f(a[1])} ${f(b[0] - dx)} ${f(b[1])} ${f(b[0])} ${f(b[1])}`;
  };

  function construir(raiz, variante) {
    const svg = el('svg', { viewBox: '0 0 800 400', class: 'rn-svg', 'aria-hidden': 'true', focusable: 'false',
      preserveAspectRatio: variante === 'overlay' ? 'xMidYMid meet' : 'xMidYMin meet' });
    const id = `rn${Math.random().toString(36).slice(2, 7)}`;
    const defs = el('defs', {}, svg);
    const grad = el('linearGradient', { id: `${id}-g`, gradientUnits: 'userSpaceOnUse', x1: 60, y1: 0, x2: 760, y2: 0 }, defs);
    [[0, '#42be65'], [0.36, '#08bdba'], [0.62, '#4589ff'], [1, '#a56eff']]
      .forEach(([o, c]) => el('stop', { offset: o, 'stop-color': c }, grad));
    const brillo = el('filter', { id: `${id}-b`, x: '-50%', y: '-50%', width: '200%', height: '200%' }, defs);
    el('feGaussianBlur', { stdDeviation: 3, result: 'd' }, brillo);
    const mezcla = el('feMerge', {}, brillo);
    el('feMergeNode', { in: 'd' }, mezcla);
    el('feMergeNode', { in: 'SourceGraphic' }, mezcla);
    const trazo = `url(#${id}-g)`;

    // Hoja
    const hoja = el('g', { class: 'rn-hoja', transform: `translate(${HOJA.x} ${HOJA.y}) rotate(${HOJA.giro})` }, svg);
    const p = (pts) => pts.map((q) => q.join(' '));
    const sup = p(BORDE_SUP);
    const inf = p(BORDE_INF);
    el('path', { class: 'rn-hoja-borde', d: `M${sup[0]}C${sup[1]} ${sup[2]} ${sup[3]}C${inf[1]} ${inf[2]} ${inf[3]}Z` }, hoja);
    el('path', { class: 'rn-hoja-vena', d: 'M-26 7Q-12 3 0 0Q100 -6 200 0' }, hoja);
    VENAS.forEach((v) => {
      const a = nervio(v.t);
      const c = [a[0] + (v.fin[0] - a[0]) * 0.35, a[1] + (v.fin[1] - a[1]) * 0.75];
      el('path', { class: 'rn-hoja-vena rn-fina', d: `M${f(a[0])} ${f(a[1])}Q${f(c[0])} ${f(c[1])} ${f(v.fin[0])} ${f(v.fin[1])}` }, hoja);
    });

    // Conexiones de la red
    const punta = global([200, 0]);
    const conex = el('g', { class: 'rn-conexiones', stroke: trazo }, svg);
    CAPAS[0].forEach((n) => el('path', { d: `M${f(punta[0])} ${f(punta[1])}${curva(punta, n)}` }, conex));
    for (let c = 0; c < CAPAS.length - 1; c++) {
      CAPAS[c].forEach((a) => CAPAS[c + 1].forEach((b) => el('path', { d: `M${a[0]} ${a[1]}${curva(a, b)}` }, conex)));
    }
    CAPAS[2].forEach((a, i) => { const b = cerebro(ENTRADAS[i]); el('path', { d: `M${a[0]} ${a[1]}${curva(a, b, 0.5)}` }, conex); });

    // Cerebro
    const cer = el('g', { class: 'rn-cerebro', transform: `translate(${CEREBRO.x} ${CEREBRO.y}) scale(${CEREBRO.escala})` }, svg);
    el('path', { class: 'rn-cerebro-silueta', d: SILUETA }, cer);
    el('path', { class: 'rn-cerebro-tallo', d: 'M106 126C108 136 108 146 113 156' }, cer);
    SURCOS.forEach((d, i) => el('path', { class: 'rn-surco', d, style: `--i:${i}` }, cer));

    // Neuronas
    const neuronas = el('g', { class: 'rn-neuronas' }, svg);
    CAPAS.forEach((capa, c) => capa.forEach(([x, y], i) => {
      el('circle', { class: 'rn-neurona', cx: x, cy: y, r: 4.2, style: `--c:${c};--i:${i};color:${['#08bdba', '#4589ff', '#8a7dff'][c]}` }, neuronas);
    }));

    // Pulsos: rutas completas hoja → capas → cerebro → surco
    const pulsos = el('g', { class: 'rn-pulsos', stroke: trazo, filter: `url(#${id}-b)` }, svg);
    for (let r = 0; r < RUTAS; r++) {
      const vena = VENAS[(r * 3) % VENAS.length];
      const inicio = global(vena.fin);
      const medio = global(nervio(vena.t));
      const n1 = CAPAS[0][r % 3];
      const n2 = CAPAS[1][(r * 3 + 1) % 4];
      const k = (r * 2) % 3;
      const n3 = CAPAS[2][k];
      const entrada = cerebro(ENTRADAS[k]);
      const surco = SURCOS[k].replace(/^M[\d.]+ [\d.]+/, '').replace(/-?[\d.]+ -?[\d.]+/g, (par) => {
        const [x, y] = par.split(' ').map(Number);
        return cerebro([x, y]).map(f).join(' ');
      });
      const d = `M${f(inicio[0])} ${f(inicio[1])}L${f(medio[0])} ${f(medio[1])}L${f(punta[0])} ${f(punta[1])}` +
        `${curva(punta, n1)}${curva(n1, n2)}${curva(n2, n3)}${curva(n3, entrada, 0.5)}${surco}`;
      el('path', { class: 'rn-pulso', d, pathLength: 1000, style: `--r:${r};--dur:${DUR}s;--retraso:${f((r * DUR) / RUTAS)}s` }, pulsos);
    }

    if (variante === 'hero') {
      const etiquetas = el('g', { class: 'rn-etiquetas' }, svg);
      [[150, 'HOJA'], [420, 'RED NEURONAL'], [675, 'DIAGNÓSTICO']].forEach(([x, t]) => {
        el('text', { x, y: 336, 'text-anchor': 'middle' }, etiquetas).textContent = t;
      });
    }
    raiz.replaceChildren(svg);
    requestAnimationFrame(() => raiz.classList.add('is-lista'));
  }

  function iniciar(raiz = document) {
    raiz.querySelectorAll('[data-red]').forEach((e) => { if (!e.firstChild) construir(e, e.dataset.red); });
  }
  window.Neuro = { iniciar };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => iniciar());
  else iniciar();
})();
