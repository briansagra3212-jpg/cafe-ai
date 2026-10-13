const dropzone = document.querySelector('[data-dropzone]');
const input = document.querySelector('#id_foto');
const preview = document.querySelector('[data-preview]');
const previewImage = document.querySelector('[data-preview-image]');
const fileName = document.querySelector('[data-file-name]');

function showPreview(file) {
  if (!file || !file.type.startsWith('image/')) return;
  previewImage.src = URL.createObjectURL(file);
  fileName.textContent = file.name;
  preview.hidden = false;
  dropzone.classList.add('has-file');
}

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
    if (file) {
      input.files = event.dataTransfer.files;
      showPreview(file);
    }
  });
  input.addEventListener('change', () => showPreview(input.files[0]));
}

document.querySelectorAll('[data-open-modal]').forEach((button) => {
  button.addEventListener('click', () => document.querySelector(button.dataset.openModal).showModal());
});
document.querySelectorAll('[data-close-modal]').forEach((button) => {
  button.addEventListener('click', () => button.closest('dialog').close());
});
