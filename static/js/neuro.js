/* Neuro-hoja: escena en canvas donde las nervaduras de una hoja son una red neuronal que envía
   señales, capa por capa, hasta un cerebro. Variantes (data-neuro): logo, aislada, campo, hero, overlay.
   - Se pausa fuera de pantalla o con la pestaña oculta.
   - Con "movimiento reducido" dibuja un único cuadro estático.
   API: canvas._neuro.setActive(bool) · setIntensity(0..2) */
(function () {
  const REDUCIDO = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const COLORES = {
    hoja: [66, 190, 101],     // verde 40
    savia: [8, 189, 186],     // cian/teal 40
    red: [69, 137, 255],      // azul 50
    cerebro: [165, 110, 255], // púrpura 50
    blanco: [244, 244, 244],
  };
  const rgba = ([r, g, b], a) => `rgba(${r},${g},${b},${a})`;
  const mezcla = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * Math.max(0, Math.min(t, 1))));

  function azar(semilla) {
    let s = semilla >>> 0;
    return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  }

  const VARIANTES = {
    logo: { hoja: { x: 0.3, y: 0.55, largo: 0.5, ancho: 0.2, angulo: -35 }, capas: 1, porCapa: 3,
      cerebro: { x: 0.74, y: 0.42, rx: 0.2, ry: 0.2, n: 8 }, venas: 3, particulas: 0.05, etiquetas: false, grosor: 0.6 },
    aislada: { hoja: { x: 0.2, y: 0.54, largo: 0.3, ancho: 0.12, angulo: -28 }, capas: 3, porCapa: 5,
      cerebro: { x: 0.82, y: 0.5, rx: 0.12, ry: 0.3, n: 26 }, venas: 5, particulas: 0.22, etiquetas: ['ENTRADA 224px', 'MBConv', '9 CLASES'] },
    campo: { hoja: { x: 0.2, y: 0.56, largo: 0.28, ancho: 0.11, angulo: -18 }, rama: true, capas: 4, porCapa: 5,
      cerebro: { x: 0.84, y: 0.5, rx: 0.11, ry: 0.3, n: 30 }, venas: 5, particulas: 0.26, ruido: 26, etiquetas: ['ENTRADA 260px', 'MBConv ×23', '9 CLASES'] },
    hero: { hoja: { x: 0.18, y: 0.3, largo: 0.24, ancho: 0.075, angulo: -20 }, capas: 4, porCapa: 7, centroY: 0.3, altoCapas: 0.36,
      cerebro: { x: 0.82, y: 0.3, rx: 0.1, ry: 0.19, n: 44 }, venas: 6, particulas: 0.4, ruido: 30, etiquetas: false },
    overlay: { hoja: { x: 0.18, y: 0.5, largo: 0.26, ancho: 0.11, angulo: -22 }, capas: 4, porCapa: 7,
      cerebro: { x: 0.83, y: 0.5, rx: 0.12, ry: 0.32, n: 44 }, venas: 6, particulas: 0.55, etiquetas: ['IMAGEN', 'EXTRACCIÓN DE RASGOS', 'DIAGNÓSTICO'] },
  };

  /* Construye nodos y aristas en coordenadas normalizadas (0..1). */
  function construir(v, relacion) {
    const r = azar(v.capas * 97 + v.porCapa * 13 + (v.rama ? 7 : 0));
    const nodos = [];
    const aristas = [];
    const nodo = (x, y, etapa, tipo, radio = 1) => { nodos.push({ x, y, etapa, tipo, radio, brillo: 0, fase: r() * Math.PI * 2 }); return nodos.length - 1; };
    const unir = (a, b) => aristas.push([a, b]);

    // Hoja: nervadura central + nervaduras secundarias como neuronas de entrada.
    const h = v.hoja;
    const ang = (h.angulo * Math.PI) / 180;
    const colocar = (t, lado) => {
      const ancho = h.ancho * Math.pow(Math.sin(Math.PI * Math.min(t, 1)), 0.85) * (1 - 0.2 * t);
      const lx = (t - 0.5) * h.largo;
      const ly = lado * ancho;
      const x = h.x + (lx * Math.cos(ang) - ly * Math.sin(ang)) / relacion;
      const y = h.y + lx * Math.sin(ang) + ly * Math.cos(ang);
      return [x, y];
    };
    const contornoHoja = [];
    for (let i = 0; i <= 40; i++) contornoHoja.push(colocar(i / 40, 1));
    for (let i = 40; i >= 0; i--) contornoHoja.push(colocar(i / 40, -1));
    const central = [];
    const pasos = v.venas + 2;
    for (let i = 0; i < pasos; i++) {
      const t = 0.06 + (i / (pasos - 1)) * 0.88;
      central.push(nodo(...colocar(t, 0), 0, 'hoja', 1.1));
      if (i > 0) unir(central[i - 1], central[i]);
    }
    const entradas = [];
    for (let i = 1; i < pasos - 1; i++) {
      const t = 0.06 + (i / (pasos - 1)) * 0.88;
      [-1, 1].forEach((lado) => {
        const n = nodo(...colocar(Math.min(t + 0.1, 0.96), lado * 0.82), 0, 'hoja', 0.9);
        unir(central[i], n);
        entradas.push(n);
      });
    }
    const hojasExtra = [];
    if (v.rama) {
      // Rama y dos hojas pequeñas: contexto de campo.
      [[-0.09, 0.22, 0.13, 24], [0.05, -0.2, 0.12, -62]].forEach(([dx, dy, largo, g]) => {
        const hh = { x: h.x + dx, y: h.y + dy, largo, ancho: largo * 0.38, angulo: g };
        const a2 = (g * Math.PI) / 180;
        const pts = [];
        for (let i = 0; i <= 24; i++) {
          const t = i / 24;
          const w = hh.ancho * Math.pow(Math.sin(Math.PI * t), 0.85);
          pts.push([t, w]);
        }
        const puntos = pts.map(([t, w]) => [t, w]).concat(pts.slice().reverse().map(([t, w]) => [t, -w]))
          .map(([t, w]) => {
            const lx = (t - 0.5) * hh.largo;
            return [hh.x + (lx * Math.cos(a2) - w * Math.sin(a2)) / relacion, hh.y + lx * Math.sin(a2) + w * Math.cos(a2)];
          });
        hojasExtra.push(puntos);
        const n = nodo(hh.x, hh.y, 0, 'hoja', 0.8);
        entradas.push(n);
      });
    }
    entradas.push(...central.slice(1));

    // Capas ocultas (bloques de la red convolucional).
    const x0 = h.x + (h.largo * 0.55) / relacion + 0.06;
    const x1 = v.cerebro.x - v.cerebro.rx / relacion * 1.1 - 0.05;
    const columnas = [];
    for (let c = 0; c < v.capas; c++) {
      const x = v.capas === 1 ? (x0 + x1) / 2 : x0 + ((x1 - x0) * c) / (v.capas - 1);
      const col = [];
      const alto = (v.altoCapas || 0.62) - Math.abs(c - (v.capas - 1) / 2) * 0.06;
      for (let i = 0; i < v.porCapa; i++) {
        const y = (v.centroY || 0.5) + (i / Math.max(v.porCapa - 1, 1) - 0.5) * alto;
        col.push(nodo(x, y, c + 1, 'red', 0.95));
      }
      columnas.push(col);
    }
    entradas.forEach((n) => {
      const destino = columnas[0].slice().sort((a, b) => Math.abs(nodos[a].y - nodos[n].y) - Math.abs(nodos[b].y - nodos[n].y));
      destino.slice(0, 2).forEach((d) => unir(n, d));
    });
    for (let c = 0; c < columnas.length - 1; c++) {
      columnas[c].forEach((a) => columnas[c + 1].forEach((b) => { if (r() < 0.62) unir(a, b); }));
    }

    // Cerebro: dos hemisferios de neuronas conectadas con sus vecinas.
    const cb = v.cerebro;
    const neuronas = [];
    let intentos = 0;
    while (neuronas.length < cb.n && intentos++ < 4000) {
      const px = (r() * 2 - 1);
      const py = (r() * 2 - 1);
      const hemis = py < 0 ? -1 : 1;
      const dx = px;
      const dy = (py - hemis * 0.08) * 1.05;
      if (dx * dx + dy * dy > 1 || Math.abs(py) < 0.06) continue;
      const pliegue = Math.sin(px * 7 + py * 3) * 0.05;
      neuronas.push(nodo(cb.x + (px * cb.rx) / relacion, cb.y + py * cb.ry + pliegue, v.capas + 1, 'cerebro', 0.85 + r() * 0.5));
    }
    neuronas.forEach((a) => {
      const cercanas = neuronas.filter((b) => b !== a)
        .sort((b, c) => distancia(nodos[a], nodos[b], relacion) - distancia(nodos[a], nodos[c], relacion)).slice(0, 2);
      cercanas.forEach((b) => { if (a < b || r() < 0.3) unir(a, b); });
    });
    const ultima = columnas[columnas.length - 1];
    ultima.forEach((a) => {
      neuronas.slice().sort((b, c) => Math.abs(nodos[b].y - nodos[a].y) - Math.abs(nodos[c].y - nodos[a].y)).slice(0, 2).forEach((b) => unir(a, b));
    });

    // Adyacencia dirigida (hacia adelante) para las señales.
    const adelante = nodos.map(() => []);
    const vecinos = nodos.map(() => []);
    aristas.forEach(([a, b]) => {
      vecinos[a].push(b); vecinos[b].push(a);
      if (nodos[b].etapa > nodos[a].etapa) adelante[a].push(b);
      else if (nodos[a].etapa > nodos[b].etapa) adelante[b].push(a);
      else if (nodos[a].tipo === 'hoja') { adelante[a].push(b); }
    });
    const ruido = Array.from({ length: v.ruido || 0 }, () => ({ x: r(), y: r(), v: 0.2 + r() * 0.8, fase: r() * 6 }));
    return { nodos, aristas, adelante, vecinos, entradas, contornoHoja, hojasExtra, cerebro: cb, ruido, columnas };
  }

  function distancia(a, b, relacion) { return Math.hypot((a.x - b.x) * relacion, a.y - b.y); }

  function crear(canvas) {
    const tipo = canvas.dataset.neuro in VARIANTES ? canvas.dataset.neuro : 'aislada';
    const v = VARIANTES[tipo];
    const ctx = canvas.getContext('2d');
    let ancho = 0, alto = 0, dpr = 1, escena = null;
    let particulas = [];
    let activo = !canvas.closest('.neuro-card') || canvas.closest('.neuro-card')?.querySelector('input')?.checked;
    let intensidad = activo ? 1 : 0.45;
    let objetivo = intensidad;
    let visible = true;
    let ultimo = performance.now();
    let rafId = null;
    let reloj = 0;

    function medir() {
      const caja = canvas.getBoundingClientRect();
      if (!caja.width || !caja.height) return false;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      ancho = caja.width; alto = caja.height;
      canvas.width = Math.round(ancho * dpr); canvas.height = Math.round(alto * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      escena = construir(v, ancho / alto);
      particulas = [];
      return true;
    }

    const P = (n) => [n.x * ancho, n.y * alto];
    const escalaBase = () => (tipo === 'logo' ? 0.9 : Math.min(3, Math.max(1, Math.min(ancho, alto * 2) / 260)));

    function color(n) {
      if (n.tipo === 'hoja') return COLORES.hoja;
      if (n.tipo === 'cerebro') return COLORES.cerebro;
      const t = (n.etapa - 1) / Math.max(v.capas - 1, 1);
      return mezcla(COLORES.savia, COLORES.red, t);
    }

    function lanzar() {
      const inicio = escena.entradas[Math.floor(Math.random() * escena.entradas.length)];
      const opciones = escena.adelante[inicio];
      if (!opciones.length) return;
      particulas.push({ de: inicio, a: opciones[Math.floor(Math.random() * opciones.length)], t: 0,
        vel: 0.9 + Math.random() * 0.8, saltos: 0, estela: [] });
    }

    function actualizar(dt) {
      intensidad += (objetivo - intensidad) * Math.min(dt * 3, 1);
      reloj += dt;
      const tasa = v.particulas * 60 * intensidad;
      if (Math.random() < tasa * dt * (tipo === 'logo' ? 3 : 1)) lanzar();
      const limite = tipo === 'logo' ? 6 : 140;
      if (particulas.length > limite) particulas.splice(0, particulas.length - limite);
      particulas = particulas.filter((p) => {
        const a = escena.nodos[p.de], b = escena.nodos[p.a];
        const largo = Math.max(distancia(a, b, ancho / alto), 0.02);
        p.t += (dt * p.vel * (0.35 + intensidad * 0.5)) / largo * 0.12;
        if (p.t >= 1) {
          escena.nodos[p.a].brillo = 1;
          let siguientes = escena.adelante[p.a];
          if (!siguientes.length && escena.nodos[p.a].tipo === 'cerebro' && p.saltos < 3) {
            siguientes = escena.vecinos[p.a].filter((n) => escena.nodos[n].tipo === 'cerebro');
          }
          if (!siguientes.length || p.saltos > 12) return false;
          p.de = p.a;
          p.a = siguientes[Math.floor(Math.random() * siguientes.length)];
          p.t = 0;
          p.saltos += escena.nodos[p.de].tipo === 'cerebro' ? 1 : 0;
        }
        return true;
      });
      escena.nodos.forEach((n) => { n.brillo = Math.max(0, Math.min(1, n.brillo - dt * 1.6)); });
    }

    function dibujar() {
      const s = escalaBase();
      ctx.clearRect(0, 0, ancho, alto);
      ctx.globalCompositeOperation = 'source-over';

      // Ruido de fondo (follaje / partículas en suspensión).
      escena.ruido.forEach((d) => {
        const x = ((d.x + reloj * 0.004 * d.v) % 1) * ancho;
        const y = (d.y + Math.sin(reloj * 0.6 + d.fase) * 0.01) * alto;
        ctx.fillStyle = rgba(COLORES.hoja, 0.08 + 0.08 * d.v);
        ctx.beginPath(); ctx.arc(x, y, 1.2 * s, 0, Math.PI * 2); ctx.fill();
      });

      // Silueta de la hoja (y rama en campo).
      const trazo = (pts, relleno) => {
        ctx.beginPath();
        pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * ancho, y * alto) : ctx.moveTo(x * ancho, y * alto)));
        ctx.closePath();
        if (relleno) { ctx.fillStyle = relleno; ctx.fill(); }
        ctx.stroke();
      };
      if (v.rama) {
        const h = escena.contornoHoja;
        const base = h[0];
        ctx.strokeStyle = rgba(COLORES.hoja, 0.35); ctx.lineWidth = 1.4 * s;
        ctx.beginPath(); ctx.moveTo(0, alto * 0.86);
        ctx.quadraticCurveTo(ancho * 0.1, alto * 0.7, base[0] * ancho, base[1] * alto); ctx.stroke();
        escena.hojasExtra.forEach((pts) => { ctx.strokeStyle = rgba(COLORES.hoja, 0.28); ctx.lineWidth = 1 * s; trazo(pts, rgba(COLORES.hoja, 0.05)); });
      }
      const gradHoja = ctx.createLinearGradient(0, 0, ancho * 0.4, alto);
      gradHoja.addColorStop(0, rgba(COLORES.hoja, 0.14));
      gradHoja.addColorStop(1, rgba(COLORES.savia, 0.04));
      ctx.strokeStyle = rgba(COLORES.hoja, 0.55 + 0.15 * Math.sin(reloj * 1.5));
      ctx.lineWidth = (tipo === 'logo' ? 1.2 : 1.3) * s;
      trazo(escena.contornoHoja, gradHoja);

      // Contorno del cerebro (dos hemisferios con pliegues).
      const cb = escena.cerebro;
      if (tipo !== 'logo') {
        ctx.strokeStyle = rgba(COLORES.cerebro, 0.18); ctx.lineWidth = 1 * s;
        [-1, 1].forEach((lado) => {
          ctx.beginPath();
          ctx.ellipse(cb.x * ancho, (cb.y + lado * cb.ry * 0.47) * alto, cb.rx * alto * 1.08, cb.ry * alto * 0.55, 0, 0, Math.PI * 2);
          ctx.stroke();
        });
      }

      // Aristas.
      ctx.lineWidth = (v.grosor || 0.7) * s;
      escena.aristas.forEach(([a, b]) => {
        const na = escena.nodos[a], nb = escena.nodos[b];
        const brillo = Math.max(na.brillo, nb.brillo);
        const c = mezcla(color(na), color(nb), 0.5);
        ctx.strokeStyle = rgba(c, (tipo === 'logo' ? 0.35 : 0.1) + 0.12 * intensidad + brillo * 0.35);
        ctx.beginPath(); ctx.moveTo(...P(na)); ctx.lineTo(...P(nb)); ctx.stroke();
      });

      // Señales (con brillo aditivo).
      ctx.globalCompositeOperation = 'lighter';
      particulas.forEach((p) => {
        const a = escena.nodos[p.de], b = escena.nodos[p.a];
        const x = (a.x + (b.x - a.x) * p.t) * ancho;
        const y = (a.y + (b.y - a.y) * p.t) * alto;
        const c = mezcla(color(a), color(b), p.t);
        const radio = Math.min((tipo === 'logo' ? 2.2 : 3.2) * s, 7);
        const g = ctx.createRadialGradient(x, y, 0, x, y, radio * 2.4);
        g.addColorStop(0, rgba(COLORES.blanco, 0.95));
        g.addColorStop(0.25, rgba(c, 0.85));
        g.addColorStop(1, rgba(c, 0));
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(x, y, radio * 2.4, 0, Math.PI * 2); ctx.fill();
      });

      // Neuronas.
      escena.nodos.forEach((n) => {
        const [x, y] = P(n);
        const c = color(n);
        const latido = 0.5 + 0.5 * Math.sin(reloj * 2 + n.fase);
        const radio = (tipo === 'logo' ? 1.3 : 1.9) * n.radio * s * (1 + n.brillo * 0.8);
        if (n.brillo > 0.05 || n.tipo === 'red') {
          // Halo moderado: en modo aditivo muchos halos juntos saturan a blanco.
          const alcance = Math.min(radio * 3, 18);
          const halo = ctx.createRadialGradient(x, y, 0, x, y, alcance);
          halo.addColorStop(0, rgba(c, 0.12 * intensidad + n.brillo * 0.28));
          halo.addColorStop(1, rgba(c, 0));
          ctx.fillStyle = halo;
          ctx.beginPath(); ctx.arc(x, y, alcance, 0, Math.PI * 2); ctx.fill();
        }
        ctx.fillStyle = rgba(mezcla(c, COLORES.blanco, n.brillo * 0.7), 0.55 + 0.3 * latido * intensidad + n.brillo * 0.3);
        ctx.beginPath(); ctx.arc(x, y, radio, 0, Math.PI * 2); ctx.fill();
      });
      ctx.globalCompositeOperation = 'source-over';

      // Etiquetas tipo HUD.
      if (v.etiquetas && ancho > 260) {
        ctx.font = `500 ${Math.max(9, Math.min(11, ancho / 42))}px "IBM Plex Mono", monospace`;
        ctx.textAlign = 'center';
        const xs = [v.hoja.x, (escena.columnas[0][0] !== undefined ? (escena.nodos[escena.columnas[0][0]].x + escena.nodos[escena.columnas[escena.columnas.length - 1][0]].x) / 2 : 0.5), v.cerebro.x];
        v.etiquetas.forEach((texto, i) => {
          ctx.fillStyle = rgba([i === 0 ? COLORES.hoja : i === 1 ? COLORES.red : COLORES.cerebro][0], 0.55 + 0.25 * intensidad);
          ctx.fillText(texto, xs[i] * ancho, alto - 10);
        });
      }
    }

    function cuadro(ahora) {
      rafId = null;
      // La marca del cuadro puede ser anterior a performance.now() guardado al reanudar: nunca negativo.
      const dt = Math.max(0, Math.min((ahora - ultimo) / 1000, 0.05));
      ultimo = ahora;
      if (!escena && !medir()) { programar(); return; }
      actualizar(dt);
      dibujar();
      programar();
    }
    function programar() {
      if (REDUCIDO || !visible || document.hidden || rafId) return;
      rafId = requestAnimationFrame(cuadro);
    }

    new ResizeObserver(() => {
      if (!medir()) return;
      if (REDUCIDO) { estatico(); return; }
      visible = true; // p. ej. al mostrarse la pantalla de análisis; el IntersectionObserver corrige si no lo está
      ultimo = performance.now();
      programar();
    }).observe(canvas);
    new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) { ultimo = performance.now(); programar(); } }).observe(canvas);
    document.addEventListener('visibilitychange', () => { ultimo = performance.now(); programar(); });

    function estatico() {
      // Movimiento reducido: una sola imagen con algunas señales ya en camino.
      for (let i = 0; i < 24; i++) { lanzar(); particulas[particulas.length - 1] && (particulas[particulas.length - 1].t = Math.random()); }
      escena.nodos.forEach((n, i) => { n.brillo = i % 5 === 0 ? 0.8 : 0; });
      dibujar();
    }

    const control = {
      setActive(valor) { activo = valor; objetivo = valor ? 1 : 0.45; programar(); },
      setIntensity(valor) { objetivo = valor; programar(); },
    };
    canvas._neuro = control;
    return control;
  }

  function iniciar(raiz = document) {
    raiz.querySelectorAll('canvas[data-neuro]').forEach((c) => { if (!c._neuro) crear(c); });
  }
  window.Neuro = { iniciar };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => iniciar());
  else iniciar();
})();
