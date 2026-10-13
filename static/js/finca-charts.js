/* Gráficas del detalle de finca. Datos: <script id="finca-graficas">. */
(function () {
  const fuente = document.getElementById('finca-graficas');
  if (!fuente || !window.CafeCharts) return;
  const datos = JSON.parse(fuente.textContent);
  const { pct } = window.CafeCharts;

  window.CafeCharts.register((t) => {
    const charts = [];
    const dist = document.getElementById('chart-finca-distribucion');
    if (dist && datos.distribucion.length) {
      charts.push(new Chart(dist, {
        type: 'bar',
        data: {
          labels: datos.distribucion.map((d) => d.deficiencia.replace('Deficiencia de ', '')),
          datasets: [{ data: datos.distribucion.map((d) => d.total), backgroundColor: t.primary, borderRadius: 4, borderSkipped: 'start', barThickness: 14 }],
        },
        options: {
          indexAxis: 'y',
          scales: {
            x: { beginAtZero: true, grid: { color: t.grid }, border: { display: false }, ticks: { precision: 0, color: t.axis } },
            y: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.text } },
          },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${c.raw} diagnóstico${c.raw === 1 ? '' : 's'}` } } },
        },
      }));
    }
    const evo = document.getElementById('chart-finca-evolucion');
    const puntos = datos.evolucion.filter((e) => e.sano !== null && e.sano !== undefined);
    if (evo && puntos.length) {
      charts.push(new Chart(evo, {
        type: 'line',
        data: {
          labels: puntos.map((e) => e.fecha),
          datasets: [{ data: puntos.map((e) => e.sano), borderColor: t.sano, backgroundColor: t.sano + '22', fill: true, borderWidth: 2, tension: 0.3, pointRadius: 4, pointBackgroundColor: t.surface, pointBorderColor: t.sano, pointBorderWidth: 2 }],
        },
        options: {
          scales: {
            x: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.axis } },
            y: { min: 0, max: 100, grid: { color: t.grid }, border: { display: false }, ticks: { color: t.axis, stepSize: 25, callback: (v) => `${v}%` } },
          },
          plugins: { tooltip: { callbacks: { title: (i) => puntos[i[0].dataIndex].titulo, label: (c) => ` Tejido sano: ${pct(c.raw)} · ${puntos[c.dataIndex].deficiencia}` } } },
        },
      }));
    }
    return charts;
  });
})();
