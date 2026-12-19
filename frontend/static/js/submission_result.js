// Opens a .result-link (a verdict in a submission table) in a dialog on top of
// the page. Opening it in a new tab gives the same as a page of its own.

let resultDialog = null;
let resultUrl = null;

async function loadResult(url) {
    const response = await fetch(`${url}?fragment=1`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const html = await response.text();
    // Another one may have been opened, or this one closed, in the meantime.
    if (url !== resultUrl) return;
    resultDialog.querySelector('.dialog-body').innerHTML = html;
    showTokenWait();
}

function openResult(url) {
    if (!resultDialog) {
        resultDialog = document.createElement('dialog');
        resultDialog.className = 'result-dialog';
        resultDialog.setAttribute('aria-label', 'Submission result');
        resultDialog.innerHTML = '<button type="button" class="dialog-close" aria-label="Close">×</button><div class="dialog-body"></div>';
        resultDialog.addEventListener('click', (event) => {
            // The dialog itself is only hit outside of its contents: on the backdrop.
            // Not by the second click of a double click, the first of which opened it.
            if ((event.target === resultDialog && event.detail < 2) || event.target.closest('.dialog-close')) resultDialog.close();
        });
        resultDialog.addEventListener('close', () => { if (!resultDialog.open) resultUrl = null; });
        document.body.appendChild(resultDialog);
    }
    resultUrl = url;
    resultDialog.querySelector('.dialog-body').innerHTML = '<p class="muted">Loading…</p>';
    if (!resultDialog.open) resultDialog.showModal();
    loadResult(url).catch(() => { window.location.href = url; });
}

// Called on every queue update: an open result may have got its verdict.
function refreshOpenResult() {
    if (resultUrl && resultDialog.querySelector('[data-pending]')) loadResult(resultUrl).catch(() => {});
}

document.addEventListener('click', (event) => {
    const link = event.target.closest('a.result-link');
    if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openResult(link.getAttribute('href'));
});

// "Send to Kattis anyway" in the dialog goes on in the dialog.
document.addEventListener('submit', async (event) => {
    const form = event.target.closest('.result-dialog .send-anyway');
    if (!form) return;
    event.preventDefault();
    const button = form.querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    const from = resultUrl;
    let error;
    try {
        const response = await fetch(form.action, {method: 'POST', headers: {Accept: 'application/json'}});
        if (response.redirected) error = 'You are logged out. Log in in another tab, then try again.';
        else {
            const reply = await response.json();
            error = reply.error;
            // Unless it was closed, or another one opened, in the meantime.
            if (!error && resultUrl === from) openResult(reply.url);
        }
    } catch {
        error = 'Something went wrong. Check the queue to see if it was sent.';
    }
    if (!error) return;
    button.disabled = false;
    const message = form.querySelector('.submit-message') ?? form.appendChild(Object.assign(document.createElement('p'), {className: 'submit-message refused'}));
    message.setAttribute('role', 'alert');
    message.textContent = error;
});

document.addEventListener('click', async (event) => {
    const button = event.target.closest('.copy-code');
    if (!button) return;
    const code = button.closest('.source').querySelector('code').textContent;
    try {
        await navigator.clipboard.writeText(code);
        button.textContent = 'Copied';
    } catch {
        button.textContent = "Couldn't copy";
    }
    setTimeout(() => { button.textContent = 'Copy'; }, 1500);
});

// Tests as they are judged: {id, tests: [result or null, ...]}.
function showProgress({id, tests}) {
    const list = document.querySelector(`.result[data-id="${Number(id)}"][data-pending] .live-tests`);
    if (!list) return;
    list.replaceChildren(...tests.map((test, index) => {
        const item = document.createElement('li');
        item.className = `test ${test === 'Accepted' ? 'test-ok' : test ? 'test-bad' : 'test-skipped'}`;
        item.title = `Test ${index + 1}: ${test ?? 'not run'}`;
        item.textContent = index + 1;
        return item;
    }));
}

// How long until Kattis has got this many submissions: it takes one a minute from us.
function waitText(count) {
    const minutes = count < 10 ? count : Math.round(count / 5) * 5;
    if (minutes < 60) return `about ${minutes} min`;
    return `about ${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ''}`;
}

// Counts down to the next submission token, for what is waiting for one.
function showTokenWait() {
    for (const element of document.querySelectorAll('.queue-wait')) {
        element.textContent = `· ${waitText(Number(element.dataset.ahead))}, longer if harder ones come in`;
    }
    for (const element of document.querySelectorAll('.token-wait')) {
        const seconds = Math.ceil((Number(element.dataset.at) - Date.now()) / 1000);
        element.textContent = seconds > 0 ? `· next submission token in ${seconds} s` : '';
    }
}
document.addEventListener('DOMContentLoaded', showTokenWait);
setInterval(showTokenWait, 1000);
