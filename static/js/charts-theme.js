/* Tema común para Chart.js: lee los tokens --viz-* del CSS y redibuja al cambiar de tema. */
(function () {
  if (!window.Chart) return;
  const builders = [];
  let charts = [];

  function tokens() {
    const css = getComputedStyle(document.documentElement);
    const v = (name) => css.getPropertyValue(name).trim();
    return {
      primary: v('--viz-primary'), primarySoft: v('--viz-primary-soft'), rest: v('--viz-rest'),
      grid: v('--viz-grid'), axis: v('--viz-axis'), text: v('--viz-text'), ink: v('--ink'),
      surface: v('--paper'), sano: v('--viz-sano'), clorosis: v('--viz-clorosis'),
      necrosis: v('--viz-necrosis'), otros: v('--viz-otros'),
      red: v('--viz-r'), green: v('--viz-g'), blue: v('--viz-b'),
      low: v('--viz-low'), mid: v('--viz-mid'), high: v('--viz-high'),
    };
  }

  function aplicarDefaults(t) {
    const d = Chart.defaults;
    d.font.family = "'IBM Plex Sans', system-ui, sans-serif";
    d.font.size = 11;
    d.color = t.text;
    d.borderColor = t.grid;
    d.maintainAspectRatio = false;
    d.animation.duration = 700;
    d.plugins.legend.display = false;
    Object.assign(d.plugins.tooltip, {
      backgroundColor: t.ink, titleColor: t.surface, bodyColor: t.surface,
      padding: 10, cornerRadius: 2, displayColors: true, boxPadding: 4,
      titleFont: { family: "'IBM Plex Mono', monospace", size: 10, weight: '500' },
      bodyFont: { family: "'IBM Plex Sans', sans-serif", size: 12 },
    });
  }

  function render() {
    charts.forEach((c) => c.destroy());
    const t = tokens();
    aplicarDefaults(t);
    charts = builders.flatMap((build) => [].concat(build(t) || []));
  }

  window.CafeCharts = {
    register(build) { builders.push(build); render(); },
    pct: (value) => `${Number(value).toLocaleString('es', { maximumFractionDigits: 1 })} %`,
  };

  new MutationObserver(() => requestAnimationFrame(render))
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
})();
