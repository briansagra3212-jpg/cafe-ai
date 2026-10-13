/* "Nueva hoja": selector de finca y, opcionalmente, del lote tocándolo en el plano dibujado. */
(function () {
  const datos = JSON.parse(document.getElementById('fincas-data')?.textContent || '[]');
  const porId = Object.fromEntries(datos.map((f) => [f.id, f]));
  const wrap = document.querySelector('[data-mini-wrap]');
  const placeholder = document.querySelector('[data-mini-placeholder]');
  const logo = document.querySelector('.finca-empty-logo, .finca-placeholder img')?.getAttribute('src');
  const planoEl = wrap?.querySelector('[data-finca-plano]');
  const loteInput = document.querySelector('[data-lote-input]');
  const inline = document.querySelector('[data-lote-inline]');
  const ESTADOS = window.Terreno?.ESTADOS || {};
  let fincaActual = null;

  const loteDe = (finca, clave, valor) => Object.entries(finca?.plano.estados || {})
    .map(([numero, info]) => ({ numero: Number(numero), ...info }))
    .find((l) => String(l[clave]) === String(valor));

  /* Muestra el lote elegido (o ninguno) en el panel lateral y junto al formulario. */
  function elegirLote(lote) {
    if (loteInput) loteInput.value = lote ? lote.id : '';
    window.FincaPlano?.get(planoEl)?.seleccionar(lote ? lote.numero : null);
    const code = document.querySelector('[data-lote-sel-code]');
    const texto = lote ? `${lote.nombre} · ${ESTADOS[lote.estado]?.nombre || lote.estado}` : 'Toca un lote en el plano';
    if (code) {
      code.textContent = lote ? `L${lote.numero}` : '—';
      code.className = `lote-code${lote ? ` estado-${lote.estado}` : ' is-empty'}`;
    }
    const sel = document.querySelector('[data-lote-sel-texto]');
    if (sel) sel.textContent = texto;
    const inlineTexto = document.querySelector('[data-lote-inline-texto]');
    if (inlineTexto) {
      inlineTexto.textContent = lote
        ? `Hoja asociada a L${lote.numero} · ${lote.nombre}.`
        : 'Si quieres, toca un lote en el plano para asociar la hoja.';
    }
    document.querySelectorAll('[data-lote-quitar]').forEach((b) => { b.hidden = !lote; });
  }

  function mostrar(id, loteInicial = '') {
    const finca = porId[id];
    fincaActual = finca || null;
    if (wrap) wrap.hidden = !finca;
    if (placeholder) placeholder.hidden = Boolean(finca);
    if (inline) inline.hidden = !finca;
    if (finca && wrap) {
      const set = (sel, texto) => { const el = wrap.querySelector(sel); if (el) el.textContent = texto; };
      set('[data-mini-name]', finca.nombre);
      set('[data-mini-address]', finca.ubicacion);
      set('[data-mini-alt]', finca.altitud);
      set('[data-mini-var]', finca.variedad);
      set('[data-mini-soil]', finca.suelo);
      set('[data-mini-chip]', `${finca.area.toLocaleString('es', { maximumFractionDigits: 1 })} ha · ${finca.lotes} lotes`);
      wrap.querySelector('[data-mini-photo]').src = finca.foto || logo;
      const enlace = wrap.querySelector('[data-mini-link]');
      if (enlace) enlace.href = finca.url;
      window.FincaPlano?.get(planoEl)?.actualizar({ ...finca.plano });
    }
    elegirLote(loteDe(finca, 'id', loteInicial));
  }

  planoEl?.addEventListener('plano:lote', (ev) => {
    if (!fincaActual) return;
    const lote = loteDe(fincaActual, 'numero', ev.detail.numero);
    // Tocar de nuevo el lote elegido lo desmarca: el lote es siempre opcional.
    elegirLote(loteInput && lote && String(loteInput.value) === String(lote.id) ? null : lote);
  });
  document.querySelectorAll('[data-lote-quitar]').forEach((b) => b.addEventListener('click', () => elegirLote(null)));

  document.querySelectorAll('input[name="finca"][type="radio"]').forEach((radio) => {
    radio.addEventListener('change', () => mostrar(radio.value));
  });
  const marcado = document.querySelector('input[name="finca"][type="radio"]:checked');
  if (marcado) mostrar(marcado.value, loteInput?.value);

  const saltar = document.querySelector('[data-skip-finca]');
  saltar?.addEventListener('click', (ev) => {
    ev.preventDefault();
    document.querySelector('[data-finca-empty]').hidden = true;
    document.querySelector('[data-finca-skipped]').hidden = false;
    const resto = document.querySelector('[data-upload-rest]');
    resto.classList.remove('is-locked');
    resto.querySelector('input, button')?.focus();
  });
})();
