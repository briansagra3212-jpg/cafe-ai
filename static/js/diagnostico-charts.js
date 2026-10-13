/* Gráficas del detalle de diagnóstico. Datos: <script id="diagnostico-graficas">. */
(function () {
  const fuente = document.getElementById('diagnostico-graficas');
  if (!fuente || !window.CafeCharts) return;
  const datos = JSON.parse(fuente.textContent);
  const { pct } = window.CafeCharts;
  const clases = datos.clases;
  const top = clases[0]?.clave;
  const canvas = (id) => document.getElementById(id);

  document.querySelectorAll('[data-table-toggle]').forEach((boton) => {
    boton.addEventListener('click', () => {
      const tabla = document.querySelector(boton.dataset.tableToggle);
      tabla.hidden = !tabla.hidden;
      boton.setAttribute('aria-expanded', String(!tabla.hidden));
      boton.textContent = tabla.hidden ? 'Ver tabla' : 'Ocultar tabla';
    });
  });

  window.CafeCharts.register((t) => {
    const charts = [];
    const orden = [...clases].sort((a, b) => a.clave.localeCompare(b.clave));

    // Radar: un solo perfil, la clase ganadora con punto enfatizado.
    if (canvas('chart-radar')) {
      charts.push(new Chart(canvas('chart-radar'), {
        type: 'radar',
        data: {
          labels: orden.map((c) => c.nombre),
          datasets: [{
            data: orden.map((c) => c.prob),
            borderColor: t.primary, backgroundColor: t.primarySoft, borderWidth: 2,
            pointBackgroundColor: orden.map((c) => (c.clave === top ? t.primary : t.surface)),
            pointBorderColor: t.primary, pointBorderWidth: 2,
            pointRadius: orden.map((c) => (c.clave === top ? 6 : 4)), pointHoverRadius: 7,
          }],
        },
        options: {
          scales: {
            r: {
              min: 0, max: 100, beginAtZero: true,
              ticks: { stepSize: 25, backdropColor: 'transparent', color: t.axis, callback: (v) => `${v}%`, font: { size: 9 } },
              grid: { color: t.grid }, angleLines: { color: t.grid },
              pointLabels: { color: t.text, font: { size: 11 } },
            },
          },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${pct(c.raw)}` } } },
        },
      }));
    }

    // Medidor semicircular de confianza.
    if (canvas('chart-gauge')) {
      const valor = datos.confianza;
      const color = valor >= 85 ? t.high : valor >= 65 ? t.mid : t.low;
      charts.push(new Chart(canvas('chart-gauge'), {
        type: 'doughnut',
        data: { datasets: [{ data: [valor, 100 - valor], backgroundColor: [color, t.grid], borderWidth: 0, borderRadius: [4, 0] }] },
        options: { rotation: -90, circumference: 180, cutout: '78%', plugins: { tooltip: { enabled: false } }, events: [] },
      }));
    }

    // Ranking horizontal: énfasis en la clase principal, resto neutro.
    if (canvas('chart-ranking')) {
      charts.push(new Chart(canvas('chart-ranking'), {
        type: 'bar',
        data: {
          labels: clases.map((c) => `${c.simbolo}  ${c.nombre}`),
          datasets: [{
            data: clases.map((c) => c.prob),
            backgroundColor: clases.map((c, i) => (i === 0 ? t.primary : t.rest)),
            borderRadius: 4, borderSkipped: 'start', barThickness: 14,
          }],
        },
        options: {
          indexAxis: 'y',
          layout: { padding: { right: 44 } },
          scales: {
            x: { min: 0, max: 100, grid: { color: t.grid }, border: { display: false }, ticks: { callback: (v) => `${v}%`, color: t.axis } },
            y: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.text, font: { size: 11 } } },
          },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${pct(c.raw)}` } } },
        },
        plugins: [{
          id: 'etiquetas',
          afterDatasetsDraw(chart) {
            const { ctx } = chart;
            ctx.save();
            ctx.font = "500 11px 'IBM Plex Mono', monospace";
            ctx.textBaseline = 'middle';
            chart.getDatasetMeta(0).data.forEach((bar, i) => {
              if (i > 2) return; // solo las tres primeras, el resto va en tooltip/tabla
              ctx.fillStyle = i === 0 ? t.ink : t.text;
              ctx.fillText(pct(clases[i].prob), bar.x + 6, bar.y);
            });
            ctx.restore();
          },
        }],
      }));
    }

    // Composición de color de la hoja.
    const comp = datos.imagen?.composicion;
    if (comp && canvas('chart-composicion')) {
      const partes = [['Tejido sano', comp.sano, t.sano], ['Clorosis', comp.clorosis, t.clorosis], ['Necrosis', comp.necrosis, t.necrosis], ['Otros tonos', comp.otros, t.otros]];
      charts.push(new Chart(canvas('chart-composicion'), {
        type: 'doughnut',
        data: {
          labels: partes.map((p) => p[0]),
          datasets: [{ data: partes.map((p) => p[1]), backgroundColor: partes.map((p) => p[2]), borderColor: t.surface, borderWidth: 2, hoverOffset: 4 }],
        },
        options: { cutout: '70%', plugins: { tooltip: { callbacks: { label: (c) => ` ${c.label}: ${pct(c.raw)}` } } } },
      }));
    }

    // Histograma RGB (colores semánticos de cada canal).
    const hist = datos.imagen?.histograma;
    if (hist && canvas('chart-histograma')) {
      const etiquetas = hist.r.map((_, i) => i * 8);
      const serie = (label, valores, color) => ({
        label, data: valores, borderColor: color, backgroundColor: color + '1f',
        fill: true, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.35,
      });
      charts.push(new Chart(canvas('chart-histograma'), {
        type: 'line',
        data: { labels: etiquetas, datasets: [serie('Rojo', hist.r, t.red), serie('Verde', hist.g, t.green), serie('Azul', hist.b, t.blue)] },
        options: {
          interaction: { mode: 'index', intersect: false },
          scales: {
            x: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.axis, maxTicksLimit: 9 }, title: { display: true, text: 'Intensidad (0–255)', color: t.axis } },
            y: { beginAtZero: true, grid: { color: t.grid }, border: { display: false }, ticks: { color: t.axis, callback: (v) => `${v}%` } },
          },
          plugins: {
            tooltip: { callbacks: { title: (items) => `Intensidad ${items[0].label}–${Number(items[0].label) + 7}`, label: (c) => ` ${c.dataset.label}: ${pct(c.raw)}` } },
          },
        },
      }));
    }

    // Proyección de recuperación: línea esperada + banda rápida/lenta.
    const proy = datos.proyeccion;
    if (proy && canvas('chart-proyeccion')) {
      charts.push(new Chart(canvas('chart-proyeccion'), {
        type: 'line',
        data: {
          labels: proy.semanas.map((s) => (s === 0 ? 'Hoy' : `S${s}`)),
          datasets: [
            { label: 'Respuesta rápida', data: proy.rapida, borderWidth: 0, pointRadius: 0, fill: '+1', backgroundColor: t.primarySoft },
            { label: 'Respuesta lenta', data: proy.lenta, borderWidth: 0, pointRadius: 0, fill: false },
            { label: 'Esperada', data: proy.esperada, borderColor: t.primary, borderWidth: 2, pointRadius: (c) => (c.dataIndex === 0 ? 5 : 0), pointBackgroundColor: t.primary, pointHoverRadius: 5, tension: 0.35, fill: false },
          ],
        },
        options: {
          interaction: { mode: 'index', intersect: false },
          scales: {
            x: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.axis } },
            y: { min: 0, max: 100, grid: { color: t.grid }, border: { display: false }, ticks: { color: t.axis, stepSize: 25, callback: (v) => `${v}` } },
          },
          plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${c.raw}` } } },
        },
      }));
    }

    // Historial de la finca: confianza de cada diagnóstico, el actual resaltado.
    const hist_f = datos.historial_finca;
    if (hist_f?.length > 1 && canvas('chart-finca')) {
      charts.push(new Chart(canvas('chart-finca'), {
        type: 'line',
        data: {
          labels: hist_f.map((h) => h.fecha),
          datasets: [{
            data: hist_f.map((h) => h.confianza), borderColor: t.primary, borderWidth: 2, tension: 0.3,
            pointRadius: hist_f.map((h) => (h.actual ? 6 : 3)),
            pointBackgroundColor: hist_f.map((h) => (h.actual ? t.primary : t.surface)),
            pointBorderColor: t.primary, pointBorderWidth: 2,
          }],
        },
        options: {
          scales: {
            x: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.axis } },
            y: { min: 0, max: 100, grid: { color: t.grid }, border: { display: false }, ticks: { color: t.axis, stepSize: 25, callback: (v) => `${v}%` } },
          },
          plugins: { tooltip: { callbacks: { title: (i) => hist_f[i[0].dataIndex].titulo, label: (c) => ` ${hist_f[c.dataIndex].deficiencia} · ${pct(c.raw)}` } } },
        },
      }));
    }
    // Efectividad: probabilidad de la deficiencia (debe bajar) y tejido sano (debe subir), ambos en %.
    const efect = JSON.parse(document.getElementById('efectividad-data')?.textContent || 'null');
    if (efect?.length > 1 && canvas('chart-efectividad')) {
      charts.push(new Chart(canvas('chart-efectividad'), {
        type: 'line',
        data: {
          labels: efect.map((e) => e.fecha),
          datasets: [
            { label: 'Probabilidad de la deficiencia', data: efect.map((e) => e.prob), borderColor: t.low, backgroundColor: t.low, borderWidth: 2, tension: 0.3, pointRadius: 4 },
            { label: 'Tejido sano', data: efect.map((e) => e.sano), borderColor: t.sano, backgroundColor: t.sano, borderWidth: 2, tension: 0.3, pointRadius: 4 },
          ],
        },
        options: {
          interaction: { mode: 'index', intersect: false },
          scales: {
            x: { grid: { display: false }, border: { color: t.axis }, ticks: { color: t.axis } },
            y: { min: 0, max: 100, grid: { color: t.grid }, border: { display: false }, ticks: { color: t.axis, stepSize: 25, callback: (v) => `${v}%` } },
          },
          plugins: {
            tooltip: { callbacks: { title: (i) => `${efect[i[0].dataIndex].etiqueta} · ${efect[i[0].dataIndex].fecha}`, label: (c) => ` ${c.dataset.label}: ${c.raw == null ? '—' : pct(c.raw)}` } },
          },
        },
      }));
    }
    return charts;
  });
})();
