/* Modo agrónomo: tendencias del suelo (una gráfica por parámetro, con la franja de Cenicafé) y formulario de validación. */
(function () {
  /* ---------- Validación: la clase correcta solo se pide al corregir ---------- */
  const form = document.querySelector('.validacion-form');
  if (form) {
    const caja = form.querySelector('.valid-clase');
    const sincronizar = () => { caja.hidden = form.querySelector('input[name=estado]:checked')?.value !== 'corregido'; };
    form.querySelectorAll('input[name=estado]').forEach((r) => r.addEventListener('change', sincronizar));
    sincronizar();
  }

  /* ---------- Tendencias del suelo ---------- */
  const datos = document.getElementById('series-suelo');
  if (!datos || !window.CafeCharts) return;
  const series = JSON.parse(datos.textContent);
  const fecha = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('es-CO', { day: '2-digit', month: 'short', year: '2-digit' });
  const num = (v) => Number(v).toLocaleString('es-CO', { maximumFractionDigits: 2 });
  const cat2 = () => getComputedStyle(document.documentElement).getPropertyValue('--viz-cat2').trim() || '#eb6834';

  // Franja del rango medio de Cenicafé, dibujada bajo la línea
  const franja = {
    id: 'franjaCenicafe',
    beforeDatasetsDraw(chart, _a, opciones) {
      const { ctx, chartArea: area, scales: { y } } = chart;
      if (opciones.bajo == null && opciones.alto == null) return;
      const arriba = opciones.alto == null ? area.top : Math.max(area.top, y.getPixelForValue(opciones.alto));
      const abajo = opciones.bajo == null ? area.bottom : Math.min(area.bottom, y.getPixelForValue(opciones.bajo));
      ctx.save();
      ctx.fillStyle = opciones.color;
      ctx.fillRect(area.left, arriba, area.right - area.left, abajo - arriba);
      ctx.restore();
    },
  };

  window.CafeCharts.register((t) => series.map((s, i) => {
    const lienzo = document.querySelector(`canvas[data-serie="${i}"]`);
    if (!lienzo) return null;
    const valores = s.puntos.map((p) => p.valor).concat([s.bajo, s.alto].filter((v) => v != null));
    const min = Math.min(...valores);
    const max = Math.max(...valores);
    const margen = (max - min || Math.abs(max) || 1) * 0.25;
    return new Chart(lienzo, {
      type: 'line',
      plugins: [franja],
      data: {
        labels: s.puntos.map((p) => fecha(p.fecha)),
        // Línea: análisis generales de la finca. Puntos sueltos: análisis de un lote (no se unen con la línea general).
        datasets: [
          { label: 'General', data: s.puntos.map((p) => (p.lote === 'General' ? p.valor : null)), borderColor: t.primary,
            backgroundColor: t.primary, borderWidth: 2, pointRadius: 4, pointHoverRadius: 7, pointBorderColor: t.surface,
            pointBorderWidth: 2, tension: 0, spanGaps: true },
          { label: 'Lote', data: s.puntos.map((p) => (p.lote === 'General' ? null : p.valor)), showLine: false, borderColor: cat2(),
            backgroundColor: cat2(), pointRadius: 5, pointHoverRadius: 8, pointBorderColor: t.surface, pointBorderWidth: 2 },
        ],
      },
      options: {
        animation: false,
        interaction: { mode: 'nearest', intersect: false },
        layout: { padding: { top: 6, right: 6 } },
        scales: {
          x: { grid: { display: false }, ticks: { color: t.text, maxRotation: 0, autoSkip: true, maxTicksLimit: 4, font: { size: 10 } } },
          y: { suggestedMin: Math.max(0, min - margen), suggestedMax: max + margen, grid: { color: t.grid }, border: { display: false },
            ticks: { color: t.text, maxTicksLimit: 4, font: { size: 10 }, callback: num } },
        },
        plugins: {
          franjaCenicafe: { bajo: s.bajo, alto: s.alto, color: t.primarySoft },
          tooltip: { callbacks: {
            title: (items) => `${s.puntos[items[0].dataIndex].lote === 'General' ? 'Muestra general' : s.puntos[items[0].dataIndex].lote} · ${items[0].label}`,
            label: (item) => ` ${s.nombre}: ${num(item.parsed.y)} ${s.unidad}`,
            afterLabel: () => `Rango Cenicafé: ${s.bajo == null ? '≤' : num(s.bajo) + ' –'} ${s.alto == null ? '' : num(s.alto)} ${s.unidad}`.trim(),
          } },
        },
      },
    });
  }).filter(Boolean));
})();
