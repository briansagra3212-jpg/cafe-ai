/* Historial: el selector de lote sólo muestra los lotes de la finca elegida, y gráfica de diagnósticos por mes. */
(function () {
  const finca = document.querySelector('[data-filtro-finca]');
  const lote = document.querySelector('[data-filtro-lote]');
  if (finca && lote) {
    const opciones = [...lote.querySelectorAll('option[data-finca]')];
    const sincronizar = () => {
      const id = finca.value;
      lote.disabled = !id || id === 'sin';
      opciones.forEach((o) => { o.hidden = o.dataset.finca !== id; });
      if (lote.selectedOptions[0]?.hidden) lote.value = '';
    };
    finca.addEventListener('change', sincronizar);
    sincronizar();
  }

  const datos = document.getElementById('evolucion-data');
  const lienzo = document.getElementById('evolucion-chart');
  if (!datos || !lienzo || !window.CafeCharts) return;
  const serie = JSON.parse(datos.textContent);
  window.CafeCharts.register((t) => new Chart(lienzo, {
    type: 'bar',
    data: {
      labels: serie.etiquetas,
      datasets: [
        { label: 'Con deficiencia', data: serie.deficiencias, backgroundColor: t.primary, borderColor: t.surface,
          borderWidth: { top: 2 }, borderSkipped: 'bottom', borderRadius: 0, maxBarThickness: 28 },
        { label: 'Sin deficiencia', data: serie.sanas, backgroundColor: t.sano, borderColor: t.surface,
          borderWidth: { top: 2 }, borderSkipped: 'bottom', borderRadius: { topLeft: 4, topRight: 4 }, maxBarThickness: 28 },
      ],
    },
    options: {
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: { stacked: true, grid: { display: false }, ticks: { color: t.text, maxRotation: 0, autoSkip: true } },
        y: { stacked: true, beginAtZero: true, ticks: { precision: 0, color: t.text }, grid: { color: t.grid }, border: { display: false } },
      },
      plugins: { tooltip: { callbacks: { footer: (items) => `Total: ${items.reduce((s, i) => s + i.parsed.y, 0)}` } } },
    },
  }));
})();
