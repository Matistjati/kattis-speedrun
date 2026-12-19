// Opens a .result-link (a verdict in a submission table) in a dialog on top of
// the page. Opening it in a new tab gives the same as a page of its own.

let resultDialog = null;
let resultUrl = null;

async function loadResult(url) {
    const response = await fetch(`${url}?fragment=1`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const html = await response.text();
    // Another one may have been opened, or this one closed, in the meantime.
    if (url === resultUrl) resultDialog.querySelector('.dialog-body').innerHTML = html;
}

function openResult(url) {
    if (!resultDialog) {
        resultDialog = document.createElement('dialog');
        resultDialog.className = 'result-dialog';
        resultDialog.setAttribute('aria-label', 'Submission result');
        resultDialog.innerHTML = '<button type="button" class="dialog-close" aria-label="Close">×</button><div class="dialog-body"></div>';
        resultDialog.addEventListener('click', (event) => {
            // The dialog itself is only hit outside of its contents: on the backdrop.
            if (event.target === resultDialog || event.target.closest('.dialog-close')) resultDialog.close();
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
