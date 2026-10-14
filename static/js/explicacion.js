/* Mapa de calor Grad-CAM: estado de carga y mezcla entre el encuadre original y el mapa. */
(function () {
  const figura = document.querySelector('[data-mapa-calor]');
  if (!figura) return;
  const mapa = figura.querySelector('[data-mapa-img]');
  const base = figura.querySelector('[data-mapa-base]');
  const estado = figura.querySelector('[data-mapa-estado]');
  const rango = figura.querySelector('[data-mapa-rango]');
  const listo = () => {
    estado.hidden = true;
    figura.classList.add('is-listo');
    // La base (mismo encuadre sin el mapa) se pide después: así el servidor genera los dos archivos una sola vez.
    if (base && !base.src) { base.src = base.dataset.src; base.hidden = false; }
  };
  if (mapa.complete && mapa.naturalWidth) listo();
  mapa.addEventListener('load', listo);
  mapa.addEventListener('error', () => {
    estado.textContent = 'No fue posible calcular el mapa de calor para esta imagen.';
    figura.classList.add('is-error');
  });
  rango?.addEventListener('input', () => { mapa.style.opacity = rango.value / 100; });
})();
