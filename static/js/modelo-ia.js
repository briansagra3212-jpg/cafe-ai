/* Página «Modelo de IA»: acceso discreto al modo demostración.
   Doble clic (escritorio) o pulsación larga de 0,8 s (pantalla táctil) sobre el rótulo de la sección de prueba. */
(function () {
  const rotulo = document.querySelector('[data-acceso-oculto]');
  if (!rotulo) return;
  const ir = () => { window.location.href = rotulo.dataset.accesoOculto; };
  rotulo.addEventListener('dblclick', ir);
  let temporizador = null;
  const cancelar = () => { clearTimeout(temporizador); temporizador = null; };
  rotulo.addEventListener('touchstart', () => { cancelar(); temporizador = setTimeout(ir, 800); }, { passive: true });
  ['touchend', 'touchmove', 'touchcancel'].forEach((evento) => rotulo.addEventListener(evento, cancelar, { passive: true }));
})();

/* Formularios que lanzan inferencias largas: bloquean los botones y muestran el estado mientras el servidor analiza. */
document.querySelectorAll('form[data-espera]').forEach((form) => {
  form.addEventListener('submit', () => {
    document.querySelectorAll('form[data-espera] button').forEach((b) => { b.disabled = true; });
    const boton = form.querySelector('button');
    if (boton) boton.textContent = form.dataset.espera;
    document.body.classList.add('demo-ocupado');
  });
});
