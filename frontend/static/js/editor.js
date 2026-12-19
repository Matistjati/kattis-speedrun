// Makes the code box of the submit form an editor (CodeMirror 5, from the CDN in
// _submit_form.html). Without it the plain box stays, and everything still works.

const CODEMIRROR = 'https://cdn.jsdelivr.net/npm/codemirror@5.65.18';

// [what CodeMirror calls it, the file it is in]. Files are loaded when needed, except
// for Python and the C family.
const MODES = {
    'Python 3': ['python', 'python'],
    'C++': ['text/x-c++src', 'clike'],
    'C': ['text/x-csrc', 'clike'],
    'C#': ['text/x-csharp', 'clike'],
    'Java': ['text/x-java', 'clike'],
    'Kotlin': ['text/x-kotlin', 'clike'],
    'Rust': ['rust', 'rust'],
    'APL': ['apl', 'apl'],
    'Bash': ['shell', 'shell'],
    'Go': ['go', 'go'],
    'Haskell': ['haskell', 'haskell'],
    'JavaScript (Node.js)': ['javascript', 'javascript'],
    'Julia': ['julia', 'julia'],
    'Perl': ['perl', 'perl'],
    'PHP': ['application/x-httpd-php', 'php'],
    'Ruby': ['ruby', 'ruby'],
};
const INDENT = 4;

// Python pasted as C++ and the other way around has cost submissions.
function pastedLanguage(code, selected) {
    if (selected === 'Python 3' && /^\s*#\s*include\s*[<"]/m.test(code)) return 'C++';
    if (selected === 'C++' && !/#\s*include|;\s*$/m.test(code) && /^(import \w|from \w+ import |def \w+\(.*:|print\()/m.test(code)) return 'Python 3';
    return null;
}

// Returns the editor, with updateLanguage() for when the menu was changed by a
// script, and enable(); or null.
function createEditor(textarea, languageSelect) {
    if (!window.CodeMirror) return null;
    CodeMirror.modeURL = `${CODEMIRROR}/mode/%N/%N.min.js`;

    const hadFocus = document.activeElement === textarea;
    const selection = [textarea.selectionStart, textarea.selectionEnd];
    const submit = () => textarea.form.requestSubmit();
    const editor = CodeMirror.fromTextArea(textarea, {
        lineNumbers: true,
        indentUnit: INDENT,
        tabSize: INDENT,
        matchBrackets: true,
        autoCloseBrackets: true,
        dragDrop: false,   // dropped files are for the form
        screenReaderLabel: 'Code',
        extraKeys: {
            'Tab': (cm) => cm.execCommand(cm.somethingSelected() ? 'indentMore' : 'insertSoftTab'),
            'Shift-Tab': 'indentLess',
            // Through the indentation in the same steps as Tab.
            'Backspace': (cm) => {
                const {line, ch} = cm.getCursor();
                if (cm.somethingSelected() || cm.listSelections().length > 1 || !/^ +$/.test(cm.getLine(line).slice(0, ch))) return CodeMirror.Pass;
                cm.replaceRange('', {line, ch: ch - (ch % INDENT || INDENT)}, {line, ch}, '+delete');
            },
            'Ctrl-/': 'toggleComment',
            'Cmd-/': 'toggleComment',
            'Ctrl-Enter': submit,
            'Cmd-Enter': submit,
        },
    });

    editor.updateLanguage = () => {
        const language = languageSelect.value;
        const [mode, file] = MODES[language] ?? [null, null];
        let loaded = false;
        // Not before all its files are there; PHP needs four more.
        if (file) CodeMirror.requireMode(file, () => {
            loaded = true;
            if (languageSelect.value === language) editor.setOption('mode', mode);
        });
        if (!loaded) editor.setOption('mode', null);
    };
    editor.enable = (enabled) => {
        editor.setOption('readOnly', enabled ? false : 'nocursor');
        editor.getWrapperElement().classList.toggle('disabled', !enabled);
    };
    languageSelect.addEventListener('change', editor.updateLanguage);
    editor.on('change', (cm, change) => {
        if (change.origin !== 'paste') return;
        const language = pastedLanguage(cm.getValue(), languageSelect.value);
        if (!language) return;
        languageSelect.value = language;
        editor.updateLanguage();
    });
    document.querySelector(`label[for="${textarea.id}"]`)?.addEventListener('click', () => editor.focus());
    // It can be dragged larger.
    new ResizeObserver(() => editor.refresh()).observe(editor.getWrapperElement());

    editor.updateLanguage();
    if (hadFocus) {
        editor.focus();
        editor.setSelection(...selection.map((index) => editor.posFromIndex(index)));
    }
    return editor;
}
