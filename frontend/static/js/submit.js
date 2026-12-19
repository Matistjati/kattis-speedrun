// The submit form: drag & drop file upload, infers shortname/language from filenames, and
// the language from the code (detect_language.js) unless it was chosen in the menu,
// and opens the submission in a dialog (submission_result.js) on top of the page.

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
            editor?.updateLanguage();
            break;
        }
    }
}

const codeInput = document.getElementById('code');
const editor = createEditor(codeInput, languageSelect);

// What was picked in the menu is never changed, not after a reload either.
const defaultLanguage = languageSelect.value;
const detectedHint = document.getElementById('language-detected');
let chosenLanguage = null;

function setLanguage(language) {
    if (languageSelect.value === language) return;
    languageSelect.value = language;
    if (!languageSelect.value) languageSelect.value = defaultLanguage;
    editor?.updateLanguage();
}
function detect() {
    const code = editor?.getValue() ?? codeInput.value;
    const detected = code.trim() ? detectLanguage(code) : defaultLanguage;
    // When it isn't clear it stays what it was.
    if (detected && !chosenLanguage) setLanguage(detected);
    const changed = !chosenLanguage && languageSelect.value !== defaultLanguage;
    detectedHint.hidden = !changed;
    detectedHint.textContent = changed ? `Detected ${languageSelect.value} from your code.` : '';
}

// What was written is kept in the browser, per problem, until it is emptied.
const draftKey = `draft:${shortnameInput.type === 'hidden' ? shortnameInput.value : ''}`;
function saveDraft() {
    editor?.save();
    try {
        if (codeInput.value.trim() || chosenLanguage) {
            localStorage.setItem(draftKey, JSON.stringify({code: codeInput.value, language: languageSelect.value, chosen: chosenLanguage !== null}));
        }
        else localStorage.removeItem(draftKey);
    } catch { /* full or not allowed */ }
}
function loadDraft() {
    try {
        const draft = JSON.parse(localStorage.getItem(draftKey));
        if (!draft) return;
        // Drafts from before languages were detected don't say whether it was chosen.
        if (draft.chosen ?? draft.language !== defaultLanguage) chosenLanguage = draft.language;
        setLanguage(draft.language);
        if (codeInput.value || !draft.code) return;   // the browser kept it
        codeInput.value = draft.code;
        editor?.setValue(draft.code);
        editor?.clearHistory();
    } catch { /* not allowed */ }
}
loadDraft();
const onCode = () => { detect(); saveDraft(); };
if (editor) editor.on('change', onCode);
else codeInput.addEventListener('input', onCode);
languageSelect.addEventListener('change', () => {
    chosenLanguage = languageSelect.value;
    detect();
    saveDraft();
});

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
    editor?.enable(!any);
    if (any) {
        detectedHint.hidden = true;
        inferFromFiles(files);
    } else {
        // Back to what it was before there were files.
        if (chosenLanguage) setLanguage(chosenLanguage);
        detect();
    }
}

fileInput.addEventListener('change', () => handleFiles(fileInput.files));
clearButton.addEventListener('click', () => {
    fileInput.value = '';
    handleFiles(fileInput.files);
});
// The browser may have kept a choice from before a reload.
handleFiles(fileInput.files);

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
});

const form = document.querySelector('.submission-form');
const submitButton = form.querySelector('[type="submit"]');
const message = form.querySelector('.submit-message');

function say(text, refused) {
    message.textContent = text ?? '';
    message.hidden = !text;
    message.classList.toggle('refused', refused);
}

form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submitButton.disabled) return;
    submitButton.disabled = true;
    editor?.save();
    say(null, false);
    try {
        const response = await fetch(form.action, {
            method: 'POST', body: new FormData(form), headers: {Accept: 'application/json'},
        });
        if (response.redirected) {
            say('You are logged out. Log in in another tab, then submit again.', true);
            return;
        }
        const {url, notice, error} = await response.json();
        if (error) {
            say(error, true);
            return;
        }
        say(notice, false);
        openResult(url);
        // Next time /submit is likely for another problem.
        if (shortnameInput.type !== 'hidden') localStorage.removeItem(draftKey);
        // The code stays, to fix and send again. Files don't: the browser can't send
        // one again after it was changed on disk.
        fileInput.value = '';
        handleFiles(fileInput.files);
    } catch {
        say("Something went wrong. Check the queue to see if it was sent, and choose files again if you changed them.", true);
    } finally {
        submitButton.disabled = false;
    }
});
