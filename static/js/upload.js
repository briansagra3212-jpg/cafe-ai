/* Subida de fotos: arrastrar y soltar, cámara del teléfono y reducción automática de las fotos grandes.
   Las cámaras de los celulares sacan fotos de 4 a 15 MB; los modelos trabajan con 224–1.280 px, así que se reducen a
   2.560 px (JPEG 90 %) antes de enviarlas: suben más rápido con datos móviles y nunca chocan con el límite de 8 MB. */
const LADO_MAX = 2560;
const PESO_SIN_REDUCIR = 2.5 * 1024 * 1024;

async function reducirFoto(file) {
  if (!file || !file.type.startsWith('image/') || typeof createImageBitmap !== 'function') return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const escala = Math.min(1, LADO_MAX / Math.max(bmp.width, bmp.height));
    const formatoOk = /^image\/(jpeg|png|webp)$/.test(file.type);
    if (escala === 1 && formatoOk && file.size <= PESO_SIN_REDUCIR) { bmp.close?.(); return file; }
    const lienzo = document.createElement('canvas');
    lienzo.width = Math.round(bmp.width * escala);
    lienzo.height = Math.round(bmp.height * escala);
    lienzo.getContext('2d').drawImage(bmp, 0, 0, lienzo.width, lienzo.height);
    bmp.close?.();
    const blob = await new Promise((listo) => lienzo.toBlob(listo, 'image/jpeg', 0.9));
    if (!blob) return file;
    const nombre = (file.name || 'foto').replace(/\.[^.]+$/, '') || 'foto';
    return new File([blob], `${nombre}.jpg`, { type: 'image/jpeg', lastModified: Date.now() });
  } catch (e) {
    return file; // formato que el navegador no decodifica (p. ej. HEIC en Chrome): el servidor explicará qué subir
  }
}

function ponerArchivo(input, file) {
  try {
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    return true;
  } catch (e) {
    return false;
  }
}

/* ---------- Vista previa del formulario de diagnóstico ---------- */
const dropzone = document.querySelector('[data-dropzone]');
const preview = document.querySelector('[data-preview]');
const previewImage = document.querySelector('[data-preview-image]');
const fileName = document.querySelector('[data-file-name]');

function mostrarVista(file) {
  if (!preview) return;
  if (!file || !file.type.startsWith('image/')) {
    preview.hidden = true;
    dropzone?.classList.remove('has-file');
    return;
  }
  previewImage.src = URL.createObjectURL(file);
  fileName.textContent = `${file.name} · ${(file.size / 1024 / 1024).toLocaleString('es-CO', { maximumFractionDigits: 1 })} MB`;
  preview.hidden = false;
  dropzone?.classList.add('has-file');
}

/* Mientras se reduce la foto se bloquea el botón de envío para no mandar la versión pesada. */
async function procesar(input, file) {
  const botones = input.form ? [...input.form.querySelectorAll('button[type=submit], button:not([type])')] : [];
  botones.forEach((b) => { b.disabled = true; b.dataset.texto ??= b.textContent; b.textContent = 'Preparando foto…'; });
  const reducida = await reducirFoto(file);
  const ok = reducida === file ? true : ponerArchivo(input, reducida);
  botones.forEach((b) => { b.disabled = false; b.textContent = b.dataset.texto; });
  if (input.matches('#id_foto')) mostrarVista(ok ? reducida : file);
  return ok;
}

document.querySelectorAll('input[type=file][accept*="image"]:not([data-camara-para])').forEach((input) => {
  input.addEventListener('change', () => {
    const file = input.files?.[0];
    if (!file) { if (input.matches('#id_foto')) mostrarVista(null); return; }
    procesar(input, file);
  });
});

/* ---------- Botón «Tomar foto»: abre la cámara trasera del teléfono ---------- */
document.querySelectorAll('input[data-camara-para]').forEach((camara) => {
  camara.addEventListener('change', async () => {
    const destino = document.querySelector(camara.dataset.camaraPara);
    const file = camara.files?.[0];
    if (!destino || !file) return;
    const reducida = await reducirFoto(file);
    if (ponerArchivo(destino, reducida)) {
      camara.value = '';
      if (destino.matches('#id_foto')) mostrarVista(reducida);
    } else {
      // Navegador sin DataTransfer: se envía directamente el campo de la cámara con el nombre del original.
      camara.name = destino.name;
      destino.removeAttribute('name');
      destino.required = false;
      if (destino.matches('#id_foto')) mostrarVista(file);
    }
  });
});

/* ---------- Arrastrar y soltar (escritorio) ---------- */
const input = document.querySelector('#id_foto');
if (dropzone && input) {
  ['dragenter', 'dragover'].forEach((name) => dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.add('is-dragging');
  }));
  ['dragleave', 'drop'].forEach((name) => dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.remove('is-dragging');
  }));
  dropzone.addEventListener('drop', (event) => {
    const [file] = event.dataTransfer.files;
    if (file && ponerArchivo(input, file)) procesar(input, file);
  });
}

document.querySelectorAll('[data-open-modal]').forEach((button) => {
  button.addEventListener('click', () => document.querySelector(button.dataset.openModal).showModal());
});
document.querySelectorAll('[data-close-modal]').forEach((button) => {
  button.addEventListener('click', () => button.closest('dialog').close());
});
