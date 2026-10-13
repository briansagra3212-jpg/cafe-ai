/* Guía desde el inicio: resalta la etapa visible en el índice lateral y envía el selector de finca. */
(function () {
  document.querySelectorAll('select[data-autosubmit]').forEach((sel) => {
    sel.addEventListener('change', () => sel.form && sel.form.submit());
  });

  const enlaces = new Map();
  document.querySelectorAll('[data-rail]').forEach((a) => enlaces.set(a.dataset.rail, a));
  if (!enlaces.size || !('IntersectionObserver' in window)) return;

  const visibles = new Set();
  const actualizar = () => {
    // La etapa activa es la primera visible, en el orden del documento.
    const orden = [...enlaces.keys()];
    const activa = orden.find((id) => visibles.has(id));
    enlaces.forEach((a, id) => a.classList.toggle('es-visible', id === activa));
  };
  const observador = new IntersectionObserver((entradas) => {
    entradas.forEach((e) => { if (e.isIntersecting) visibles.add(e.target.id); else visibles.delete(e.target.id); });
    actualizar();
  }, { rootMargin: '-15% 0px -55% 0px' });
  enlaces.forEach((_, id) => { const el = document.getElementById(id); if (el) observador.observe(el); });
})();
