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

const PAIRS = {'(': ')', '[': ']', '{': '}'};

// The last thing before the cursor that isn't a comment or inside of a string.
function lastCharacter(cm, {line, ch}) {
    for (const token of cm.getLineTokens(line).reverse()) {
        if (token.start >= ch || /\b(comment|string)\b/.test(token.type)) continue;
        const text = token.string.slice(0, ch - token.start).trimEnd();
        if (text) return text.at(-1);
    }
    return '';
}

// Instead of CodeMirror's own indentation, which guesses from the syntax of what is
// above, and surprises: a new line starts where this one does, and a step further in
// after an opening bracket, or a colon in Python.
function newLine(cm) {
    if (cm.listSelections().length > 1) return CodeMirror.Pass;
    cm.operation(() => {
        cm.replaceSelection('', null, '+input');
        const cursor = cm.getCursor();
        const {line, ch} = cursor;
        const text = cm.getLine(line), before = text.slice(0, ch), after = text.slice(ch);
        if (!before.trim()) {
            // Nothing here: no spaces are left behind, and the rest moves down as it is.
            cm.replaceRange(`\n${before}`, {line, ch: 0}, cursor, '+input');
            return;
        }
        const python = cm.getOption('mode') === 'python';
        const last = lastCharacter(cm, cursor);
        const here = before.match(/^\s*/)[0];
        let indent = here;
        if (last in PAIRS || (python && last === ':')) indent += ' '.repeat(INDENT);
        else if (python && /^\s*(return|pass|break|continue|raise)\b/.test(before) && !/[\\,]\s*$/.test(before)) {
            indent = here.slice(0, Math.max(0, here.length - INDENT));
        }
        const rest = after.trimStart();
        const end = {line, ch: text.length - rest.length};
        // Between two brackets: the closing one gets a line of its own.
        const closing = last in PAIRS && rest.startsWith(PAIRS[last]) ? `\n${here}` : '';
        cm.replaceRange(`\n${indent}${closing}`, cursor, end, '+input');
        cm.setCursor({line: line + 1, ch: indent.length});
    });
    cm.scrollIntoView(null);
}

// A closing brace on a line of its own goes below the line with the opening one. If
// newLine() already put it on the next line, typing it goes there.
function closingBrace(cm) {
    const {line, ch} = cm.getCursor();
    if (cm.somethingSelected() || cm.listSelections().length > 1 || cm.getLine(line).slice(0, ch).trim()) return CodeMirror.Pass;
    const next = cm.getLine(line + 1);
    if (!cm.getLine(line).trim() && next?.trim().startsWith('}')) {
        cm.replaceRange('', {line, ch: 0}, {line: line + 1, ch: 0}, '+input');
        cm.setCursor({line, ch: next.indexOf('}') + 1});
        return;
    }
    cm.operation(() => {
        cm.replaceSelection('}', null, '+input');
        const match = cm.findMatchingBracket({line, ch: ch + 1});
        if (match?.match) cm.replaceRange(cm.getLine(match.to.line).match(/^\s*/)[0], {line, ch: 0}, {line, ch}, '+input');
    });
}

// Brackets aren't closed by themselves inside of strings and comments.
function openingBracket(bracket) {
    return (cm) => {
        const {line, ch} = cm.getCursor();
        const {type, end} = cm.getTokenAt({line, ch});
        if (cm.somethingSelected() || !(/\bcomment\b/.test(type) || (/\bstring\b/.test(type) && ch < end))) return CodeMirror.Pass;
        cm.replaceSelection(bracket, null, '+input');
    };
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
        autoCloseBrackets: {explode: ''},   // newLine() does that
        smartIndent: false,
        dragDrop: false,   // dropped files are for the form
        screenReaderLabel: 'Code',
        extraKeys: {
            'Enter': newLine,
            "'}'": closingBrace,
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

    // Before those of autoCloseBrackets.
    editor.addKeyMap(Object.fromEntries(Object.keys(PAIRS).map((bracket) => [`'${bracket}'`, openingBracket(bracket)])));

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
