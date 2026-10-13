/* Interacciones globales: navegación lateral, tema, revelado al hacer scroll,
   contadores animados, ondas en botones, selector de modelo y pantalla de análisis. */
(function () {
  const root = document.documentElement;
  const REDUCIDO = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const guardar = (clave, valor) => { try { localStorage.setItem(clave, valor); } catch (e) { /* sin almacenamiento */ } };

  /* ---------- Navegación lateral ---------- */
  document.querySelector('[data-nav-collapse]')?.addEventListener('click', (ev) => {
    const contraido = root.dataset.nav !== 'collapsed';
    if (contraido) root.dataset.nav = 'collapsed'; else delete root.dataset.nav;
    guardar('cafe-ai-nav', contraido ? 'collapsed' : 'open');
    ev.currentTarget.setAttribute('aria-label', contraido ? 'Expandir menú' : 'Contraer menú');
    // Los mapas y gráficas se recalculan al terminar la transición del ancho.
    setTimeout(() => window.dispatchEvent(new Event('resize')), 420);
  });
  const abrirMenu = (abrir) => document.body.classList.toggle('nav-open', abrir);
  document.querySelector('[data-nav-open]')?.addEventListener('click', () => abrirMenu(true));
  document.querySelectorAll('[data-nav-close]').forEach((el) => el.addEventListener('click', () => abrirMenu(false)));
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') abrirMenu(false); });

  /* ---------- Tema claro / oscuro ---------- */
  const botonTema = document.querySelector('[data-theme-toggle]');
  const sincronizarTema = () => {
    const oscuro = root.dataset.theme === 'carbon-gray-100';
    botonTema?.querySelector('[data-theme-icon] use')?.setAttribute('href', oscuro ? '#i-sun' : '#i-moon');
    const etiqueta = botonTema?.querySelector('[data-theme-label]');
    if (etiqueta) etiqueta.textContent = oscuro ? 'Modo claro' : 'Modo oscuro';
    botonTema?.setAttribute('data-tip', oscuro ? 'Modo claro' : 'Modo oscuro');
  };
  botonTema?.addEventListener('click', () => {
    const cambiar = () => {
      root.dataset.theme = root.dataset.theme === 'carbon-gray-100' ? 'carbon-white' : 'carbon-gray-100';
      guardar('cafe-ai-theme', root.dataset.theme);
      sincronizarTema();
    };
    // Transición de tema con la View Transitions API cuando existe.
    if (document.startViewTransition && !REDUCIDO) document.startViewTransition(cambiar); else cambiar();
  });
  sincronizarTema();

  /* ---------- Revelado escalonado ---------- */
  const SELECTORES = [
    '.page-heading', '.detail-heading', '.finca-hero', '.capture-guide', '.upload-panel', '.metric-card', '.kpi', '.viz-card',
    '.dashboard-panel', '.history-item', '.finca-card', '.finca-option', '.map-card', '.lote-panel', '.finca-mini',
    '.lote-status-card', '.plan-alerta', '.plan-intro', '.timeline-step', '.lote-card', '.efectividad', '.followup-item',
    '.photo-frame', '.diagnosis', '.finca-sheet', '.lotes-grid-section', '.empty-state', '.filter-bar', '.modelo-card',
    '.analytics-head', '.section-heading', '.caso-chip', '.suelo-campo', '.finca-placeholder', '.form-panel', '.auth-intro > *',
    '.pn-hero', '.pn-kpi', '.pn-proxima', '.pn-ventana', '.pn-como', '.pn-comparar', '.pn-receta', '.pn-paso', '.pn-config', '.pn-finca',
  ].join(',');
  const candidatos = [...document.querySelectorAll(SELECTORES)];
  const conjunto = new Set(candidatos);
  const ITEMS = '.kpi,.metric-card,.timeline-step,.lote-card,.caso-chip,.finca-option,.modelo-card,.followup-item,.suelo-campo,.pn-kpi,.pn-receta,.pn-paso,.pn-finca';
  const tieneAncestro = (el) => { for (let p = el.parentElement; p; p = p.parentElement) if (conjunto.has(p)) return true; return false; };
  const elementos = candidatos.filter((el) => el.matches(ITEMS) || !tieneAncestro(el));
  if (REDUCIDO || !('IntersectionObserver' in window)) {
    elementos.forEach((el) => el.classList.add('is-visible'));
  } else {
    let lote = [];
    let temporizador = null;
    const observador = new IntersectionObserver((entradas) => {
      entradas.forEach((e) => { if (e.isIntersecting) { lote.push(e.target); observador.unobserve(e.target); } });
      clearTimeout(temporizador);
      temporizador = setTimeout(() => {
        // Escalonado por orden visual dentro de cada tanda que entra en pantalla.
        lote.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top || a.getBoundingClientRect().left - b.getBoundingClientRect().left)
          .forEach((el, i) => {
            const retraso = Math.min(i * 55, 600);
            el.style.setProperty('--reveal-delay', `${retraso}ms`);
            el.classList.add('is-visible');
            // Salvaguarda: al terminar (o si el navegador no anima) el elemento vuelve a su estado normal,
            // así nunca queda oculto y los efectos hover recuperan su transform.
            const liberar = () => { el.classList.remove('reveal', 'is-visible'); el.style.removeProperty('--reveal-delay'); };
            el.addEventListener('animationend', (ev) => { if (ev.target === el) liberar(); }, { once: true });
            setTimeout(liberar, retraso + 1200);
          });
        lote = [];
      }, 16);
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.04 });
    elementos.forEach((el) => { el.classList.add('reveal'); observador.observe(el); });
  }

  /* ---------- Contadores animados ---------- */
  function analizarNumero(texto) {
    const limpio = texto.trim();
    const m = limpio.match(/^([^\d-]*)(-?[\d.,]+)(.*)$/s);
    if (!m) return null;
    let [, prefijo, numero, sufijo] = m;
    let decimales = 0;
    let valor;
    if (numero.includes(',')) {
      decimales = numero.split(',')[1].length;
      valor = parseFloat(numero.replace(/\./g, '').replace(',', '.'));
    } else if (/^\d{1,3}(\.\d{3})+$/.test(numero)) {
      valor = parseFloat(numero.replace(/\./g, ''));
    } else {
      decimales = (numero.split('.')[1] || '').length;
      valor = parseFloat(numero);
    }
    if (!Number.isFinite(valor)) return null;
    return { prefijo, sufijo, valor, decimales, miles: Math.abs(valor) >= 1000 };
  }
  const formatear = (v, d, miles) => v.toLocaleString('es-CO', { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: miles });
  function contar(el) {
    const nodo = [...el.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    if (!nodo) return;
    const info = analizarNumero(nodo.textContent);
    if (!info || info.valor === 0 || /[<>]/.test(info.prefijo)) return;
    const inicio = performance.now();
    const duracion = 1100 + Math.min(Math.log10(Math.abs(info.valor) + 1) * 150, 600);
    const paso = (ahora) => {
      const t = Math.min((ahora - inicio) / duracion, 1);
      const e = 1 - Math.pow(1 - t, 4);
      nodo.textContent = `${info.prefijo}${formatear(info.valor * e, info.decimales, info.miles)}${info.sufijo}`;
      if (t < 1) requestAnimationFrame(paso);
    };
    requestAnimationFrame(paso);
  }
  if (!REDUCIDO && 'IntersectionObserver' in window) {
    const contadores = new IntersectionObserver((entradas) => entradas.forEach((e) => {
      if (e.isIntersecting) { contadores.unobserve(e.target); contar(e.target); }
    }), { threshold: 0.4 });
    document.querySelectorAll('.metric-card strong, .kpi strong, .finca-summary strong, .auth-metrics b, [data-count]')
      .forEach((el) => contadores.observe(el));
  }

  /* ---------- Onda al pulsar botones ---------- */
  document.addEventListener('pointerdown', (ev) => {
    const boton = ev.target.closest('.button, .side-cta');
    if (!boton || REDUCIDO) return;
    const caja = boton.getBoundingClientRect();
    const tam = Math.max(caja.width, caja.height) * 2.2;
    const onda = document.createElement('span');
    onda.className = 'ripple';
    onda.style.cssText = `width:${tam}px;height:${tam}px;left:${ev.clientX - caja.left - tam / 2}px;top:${ev.clientY - caja.top - tam / 2}px`;
    boton.appendChild(onda);
    onda.addEventListener('animationend', () => onda.remove());
  });

  /* ---------- Escenas 3D del selector de modelo: se inclinan con el puntero ---------- */
  if (!REDUCIDO) {
    document.querySelectorAll('.modelo-card').forEach((tarjeta) => {
      const escena = tarjeta.querySelector('.modelo-escena');
      if (!escena) return;
      tarjeta.addEventListener('pointermove', (ev) => {
        const caja = escena.getBoundingClientRect();
        const x = Math.max(-1, Math.min(1, ((ev.clientX - caja.left) / caja.width) * 2 - 1));
        const y = Math.max(-1, Math.min(1, ((ev.clientY - caja.top) / caja.height) * 2 - 1));
        tarjeta.classList.add('is-tilting');
        escena.style.setProperty('--mx', x.toFixed(3));
        escena.style.setProperty('--my', y.toFixed(3));
        escena.style.setProperty('--ry', `${(x * 14).toFixed(2)}deg`);
        escena.style.setProperty('--rx', `${(-y * 10).toFixed(2)}deg`);
      });
      tarjeta.addEventListener('pointerleave', () => {
        tarjeta.classList.remove('is-tilting');
        ['--mx', '--my', '--rx', '--ry'].forEach((v) => escena.style.removeProperty(v));
      });
    });
  }

  /* ---------- Pantalla de análisis al enviar una hoja ----------
     La foto se envía en segundo plano mientras corre una animación de 5 a 8 s (aleatoria).
     Los últimos pasos muestran el resultado real devuelto por el servidor; luego se abre el diagnóstico.
     Sin JavaScript, o si algo falla, el formulario se envía de la forma tradicional. */
  const formulario = document.querySelector('form[data-analisis]');
  const overlay = document.querySelector('[data-neuro-overlay]');
  const esperar = (ms) => new Promise((r) => setTimeout(r, ms));
  const pct = (v) => `${Number(v).toLocaleString('es-CO', { maximumFractionDigits: 1 })} %`;

  formulario?.addEventListener('submit', async (ev) => {
    const foto = formulario.querySelector('input[type=file]');
    if (!overlay || !window.fetch || !foto?.files?.length || !formulario.checkValidity()) return;
    ev.preventDefault();
    const $ = (sel) => overlay.querySelector(sel);
    const modelo = formulario.querySelector('input[name=modelo]:checked')?.value;
    $('[data-overlay-modelo]').textContent = modelo === 'campo' ? 'Modelo para hoja en la planta' : 'Modelo para hoja suelta';
    $('[data-overlay-img]').src = URL.createObjectURL(foto.files[0]);
    document.body.appendChild(overlay); // fuera de <main>: queda sobre la navegación lateral
    overlay.hidden = false;
    requestAnimationFrame(() => overlay.classList.add('is-open'));
    window.Neuro?.iniciar(overlay);

    const envio = fetch(formulario.action || window.location.href, {
      method: 'POST', body: new FormData(formulario), headers: { 'X-Requested-With': 'fetch' }, credentials: 'same-origin',
    }).then((r) => (r.ok ? r.json() : Promise.reject(r.status)));
    envio.catch(() => {}); // se maneja al llegar al paso del resultado

    const pasos = [...overlay.querySelectorAll('[data-paso]')];
    const barra = $('[data-overlay-progreso]');
    const titulo = $('[data-overlay-titulo]');
    const duracion = 5000 + Math.random() * 3000;
    const cortes = [0, 0.14, 0.3, 0.48, 0.64, 0.86, 1];
    const titulos = ['Procesando…', 'Preparando la imagen…', 'Leyendo la hoja…', 'Calculando…', 'Resultado', 'Casi listo…'];
    const marcar = (i) => {
      pasos.forEach((p, j) => { p.classList.toggle('is-done', j < i); p.classList.toggle('is-current', j === i); });
      titulo.textContent = titulos[i] || 'Listo';
      barra.style.width = `${Math.round(cortes[Math.min(i + 1, cortes.length - 1)] * 100)}%`;
    };

    let resultado;
    for (let i = 0; i < pasos.length; i++) {
      marcar(i);
      if (pasos[i].hasAttribute('data-paso-resultado')) {
        try {
          resultado = await envio; // si el servidor tarda más, la animación espera aquí
        } catch (e) {
          // Errores de validación o de red: envío tradicional para mostrar el formulario con sus mensajes.
          $('[data-overlay-error]').hidden = false;
          await esperar(1400);
          HTMLFormElement.prototype.submit.call(formulario);
          return;
        }
        const principal = resultado.principales?.[0];
        pasos[i].textContent = principal ? `Probabilidad de ${principal.nombre.toLowerCase()}: ${pct(principal.prob)}` : 'Probabilidades calculadas';
        const caja = $('[data-overlay-resultados]');
        caja.innerHTML = '';
        (resultado.principales || []).forEach((r) => {
          const fila = document.createElement('div');
          fila.className = 'neuro-resultado';
          fila.innerHTML = '<span></span><i><b></b></i><em></em>';
          fila.querySelector('span').textContent = r.nombre.replace('Deficiencia de ', '');
          fila.querySelector('em').textContent = pct(r.prob);
          caja.appendChild(fila);
          requestAnimationFrame(() => requestAnimationFrame(() => { fila.querySelector('b').style.width = `${Math.max(r.prob, 1.5)}%`; }));
        });
        caja.hidden = false;
      }
      await esperar(duracion * (cortes[i + 1] - cortes[i]));
    }
    marcar(pasos.length);
    titulo.textContent = resultado?.deficiencia || 'Listo';
    barra.style.width = '100%';
    await esperar(450);
    window.location.href = resultado.url;
  });
})();
