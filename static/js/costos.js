/* Bitácora de costos: acumulado estimado frente a pagado y guardado del costo real sin recargar la página. */
(function () {
  const datos = document.getElementById('costos-data');
  const lienzo = document.getElementById('costos-chart');
  const pesos = (v) => `$${Math.round(v).toLocaleString('es-CO')}`;
  if (datos && lienzo && window.CafeCharts) {
    const serie = JSON.parse(datos.textContent);
    const cat2 = () => getComputedStyle(document.documentElement).getPropertyValue('--viz-cat2').trim() || '#eb6834';
    window.CafeCharts.register((t) => new Chart(lienzo, {
      type: 'line',
      data: {
        labels: serie.etiquetas,
        datasets: [
          { label: 'Estimado por el plan', data: serie.plan, borderColor: t.primary, backgroundColor: t.primary, borderWidth: 2,
            stepped: 'before', pointRadius: 0, pointHoverRadius: 5 },
          { label: 'Pagado', data: serie.real, borderColor: cat2(), backgroundColor: cat2(), borderWidth: 2, stepped: 'before',
            pointRadius: 0, pointHoverRadius: 5, spanGaps: false },
        ],
      },
      options: {
        interaction: { mode: 'index', intersect: false },
        scales: {
          x: { grid: { display: false }, ticks: { color: t.text, maxRotation: 0, autoSkip: true } },
          y: { beginAtZero: true, grid: { color: t.grid }, border: { display: false },
            ticks: { color: t.text, callback: (v) => (v >= 1e6 ? `$${(v / 1e6).toLocaleString('es-CO', { maximumFractionDigits: 1 })} M` : pesos(v)) } },
        },
        plugins: { tooltip: { callbacks: { label: (i) => (i.parsed.y == null ? null : ` ${i.dataset.label}: ${pesos(i.parsed.y)}`) } } },
      },
    }));
  }

  document.querySelectorAll('form[data-costo-real]').forEach((form) => {
    form.addEventListener('submit', async (evento) => {
      evento.preventDefault();
      const boton = form.querySelector('button');
      boton.disabled = true;
      try {
        const r = await fetch(form.action || window.location.href, { method: 'POST', body: new FormData(form), headers: { 'X-Requested-With': 'fetch' } });
        const d = await r.json();
        boton.textContent = d.ok ? 'Guardado' : 'Error';
        if (d.ok) setTimeout(() => window.location.reload(), 500); // recalcula totales y gráfica
      } catch (e) {
        boton.textContent = 'Sin conexión';
      } finally {
        setTimeout(() => { boton.disabled = false; boton.textContent = 'Guardar'; }, 1600);
      }
    });
  });
})();
