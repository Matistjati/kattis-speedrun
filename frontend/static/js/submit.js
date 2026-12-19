// The submit form: opens its popup, takes dropped files, and gets the shortname and
// language from their names.

const EXT_LANGUAGE = {'.cc': 'C++', '.cxx': 'C++', '.cpp11': 'C++'};
for (const option of document.querySelectorAll('#language option')) EXT_LANGUAGE[option.dataset.suffix] = option.value;

const dropzone = document.getElementById('dropzone');
const fileInput = document.getElementById('files');
const fileList = document.getElementById('file-list');
const shortnameInput = document.getElementById('shortname');
const languageSelect = document.getElementById('language');

function extOf(filename) {
    const i = filename.lastIndexOf('.');
    return i === -1 ? '' : filename.slice(i).toLowerCase();
}

function inferFromFiles(files) {
    if (!files || !files.length) return;

    // Shortname from the first file's base name (Kattis shortnames are lowercase).
    const first = files[0].name;
    const base = first.replace(/\.[^.]+$/, '');
    if (base && shortnameInput.type !== 'hidden') shortnameInput.value = base.toLowerCase();

    // Language from the first recognised extension among the files.
    for (const f of files) {
        const lang = EXT_LANGUAGE[extOf(f.name)];
        if (lang) {
            languageSelect.value = lang;
            break;
        }
    }
}

const codeInput = document.getElementById('code');
const clearButton = document.getElementById('clear-files');
const emptyText = fileList.innerHTML;

function handleFiles(files) {
    const any = files.length > 0;
    if (any) fileList.textContent = Array.from(files).map(f => f.name).join(', ');
    else fileList.innerHTML = emptyText;
    dropzone.classList.toggle('has-files', any);
    clearButton.hidden = !any;
    // Files win over pasted code, so don't let it look like both are sent.
    codeInput.disabled = any;
    inferFromFiles(files);
}

fileInput.addEventListener('change', () => handleFiles(fileInput.files));
clearButton.addEventListener('click', () => {
    fileInput.value = '';
    handleFiles(fileInput.files);
});
// The browser may have kept a choice from before a reload.
handleFiles(fileInput.files);

// Not there on /submit, where the form is on the page itself.
const dialog = document.getElementById('submit-dialog');
if (dialog) {
    document.addEventListener('click', (event) => {
        if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        if (!event.target.closest('[data-open-submit]')) return;
        event.preventDefault();
        dialog.showModal();
    });
    dialog.querySelector('.dialog-close').addEventListener('click', () => dialog.close());
    // Outside of it, that is on the backdrop. Not "click": that also comes when
    // selecting code ends out there.
    dialog.addEventListener('mousedown', (event) => { if (event.target === dialog) dialog.close(); });
}

// Files can be dropped anywhere on the page.
const hasFiles = (event) => event.dataTransfer?.types.includes('Files');
let depth = 0;
window.addEventListener('dragenter', (event) => {
    if (!hasFiles(event)) return;
    depth += 1;
    dropzone.classList.add('dragover');
});
window.addEventListener('dragleave', (event) => {
    if (!hasFiles(event)) return;
    depth -= 1;
    if (depth <= 0) dropzone.classList.remove('dragover');
});
window.addEventListener('dragover', (event) => { if (hasFiles(event)) event.preventDefault(); });
window.addEventListener('drop', (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    depth = 0;
    dropzone.classList.remove('dragover');
    // Reflect dropped files into the form's file input so they are submitted.
    fileInput.files = event.dataTransfer.files;
    handleFiles(fileInput.files);
    if (dialog && !dialog.open) dialog.showModal();
});
