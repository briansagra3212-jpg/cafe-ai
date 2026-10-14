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
  revisarCalidad(file);
  const muestra = document.querySelector('[data-muestra]');
  if (muestra) muestra.hidden = false;
}

/* ---------- Calidad de la foto: mismo cálculo y umbrales que diagnostico/calidad.py ---------- */
const CALIDAD = { lado: 512, nitidez: 12, brilloMin: 60, brilloMax: 235, reflejos: 12 };

async function medirCalidad(file) {
  const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const escala = Math.min(1, CALIDAD.lado / Math.max(bmp.width, bmp.height));
  const w = Math.max(3, Math.round(bmp.width * escala));
  const h = Math.max(3, Math.round(bmp.height * escala));
  const lienzo = document.createElement('canvas');
  lienzo.width = w; lienzo.height = h;
  const ctx = lienzo.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(bmp, 0, 0, w, h);
  bmp.close?.();
  const px = ctx.getImageData(0, 0, w, h).data;
  const g = new Float32Array(w * h);
  let suma = 0;
  let quemados = 0;
  for (let i = 0; i < w * h; i++) {
    const v = (px[i * 4] * 299 + px[i * 4 + 1] * 587 + px[i * 4 + 2] * 114) / 1000;
    g[i] = v; suma += v;
    if (v >= 250) quemados++;
  }
  let n = 0; let media = 0; let m2 = 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      const lap = g[i - 1] + g[i + 1] + g[i - w] + g[i + w] - 4 * g[i];
      n++; const d = lap - media; media += d / n; m2 += d * (lap - media);
    }
  }
  return { nitidez: n ? m2 / n : 0, brillo: suma / (w * h), reflejos: (quemados * 100) / (w * h) };
}

async function revisarCalidad(file) {
  const caja = document.querySelector('[data-calidad]');
  if (!caja || typeof createImageBitmap !== 'function') return;
  try {
    const m = await medirCalidad(file);
    const avisos = [];
    if (m.nitidez < CALIDAD.nitidez) avisos.push('La foto se ve borrosa: enfoque la hoja y mantenga quieto el teléfono.');
    if (m.brillo < CALIDAD.brilloMin) avisos.push('La foto está oscura: tómela con luz natural, sin sombra sobre la hoja.');
    else if (m.brillo > CALIDAD.brilloMax) avisos.push('La foto está sobreexpuesta: evite el sol directo o el flash.');
    if (m.reflejos > CALIDAD.reflejos && m.brillo <= CALIDAD.brilloMax) avisos.push('Hay reflejos fuertes: incline un poco la hoja o busque sombra uniforme.');
    caja.replaceChildren();
    caja.classList.toggle('is-ok', !avisos.length);
    if (avisos.length) {
      const t = document.createElement('strong');
      t.textContent = 'Revise la foto antes de analizar (puede continuar de todos modos):';
      const ul = document.createElement('ul');
      avisos.forEach((a) => { const li = document.createElement('li'); li.textContent = a; ul.appendChild(li); });
      caja.append(t, ul);
    } else {
      caja.textContent = '✓ Foto nítida y bien iluminada.';
    }
    caja.hidden = false;
  } catch (e) {
    caja.hidden = true; // formato que el navegador no decodifica: el servidor evalúa la calidad igualmente
  }
}

/* ---------- Hojas adicionales del mismo lote ---------- */
(function () {
  const bloque = document.querySelector('[data-muestra]');
  if (!bloque) return;
  const selector = bloque.querySelector('[data-muestra-selector]');
  const campo = bloque.querySelector('[data-muestra-input]');
  const lista = bloque.querySelector('[data-muestra-lista]');
  const agregar = bloque.querySelector('[data-muestra-agregar]');
  const maximo = Number(bloque.dataset.maximo) || 4;
  let hojas = [];

  const sincronizar = () => {
    if (!ponerLista(campo, hojas)) { selector.name = campo.name; campo.removeAttribute('name'); }
    lista.replaceChildren(...hojas.map((file, i) => {
      const li = document.createElement('li');
      const img = document.createElement('img');
      img.src = URL.createObjectURL(file); img.alt = `Hoja ${i + 2}`;
      const etiqueta = document.createElement('span');
      etiqueta.textContent = `Hoja ${i + 2}`;
      const quitar = document.createElement('button');
      quitar.type = 'button'; quitar.className = 'muestra-quitar'; quitar.textContent = '×';
      quitar.setAttribute('aria-label', `Quitar la hoja ${i + 2}`);
      quitar.addEventListener('click', () => { hojas.splice(i, 1); sincronizar(); });
      li.append(img, etiqueta, quitar);
      return li;
    }));
    agregar.hidden = hojas.length >= maximo;
  };

  selector.addEventListener('change', async () => {
    const nuevos = [...selector.files].slice(0, maximo - hojas.length);
    selector.value = '';
    agregar.classList.add('is-ocupado');
    for (const file of nuevos) hojas.push(await reducirFoto(file));
    agregar.classList.remove('is-ocupado');
    sincronizar();
  });
})();

function ponerLista(input, files) {
  try {
    const dt = new DataTransfer();
    files.forEach((f) => dt.items.add(f));
    input.files = dt.files;
    return true;
  } catch (e) {
    return false;
  }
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
