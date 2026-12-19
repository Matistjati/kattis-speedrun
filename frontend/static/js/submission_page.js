import { connectSocket } from './socketio.js';

// A submission's own page: follows it until there is a verdict.

const page = document.getElementById('submission-page');
let latest = 0;

async function refresh() {
    if (!page.querySelector('[data-pending]')) return;
    const request = ++latest;
    try {
        const response = await fetch(`${page.dataset.url}?fragment=1`);
        if (!response.ok) return;
        const html = await response.text();
        if (request !== latest) return;
        const tests = page.querySelector('.live-tests')?.innerHTML;
        page.innerHTML = html;
        const live = page.querySelector('.live-tests');
        if (live && tests) live.innerHTML = tests;
        const verdict = page.querySelector('.result-verdict').textContent;
        document.title = document.title.replace(/^[^:]*/, () => verdict);
        showTokenWait();
    } catch { /* the next update tries again */ }
}

const socket = connectSocket([['queue_data', refresh], ['submission_progress', showProgress]]);
// Also after a lost connection; something may have happened meanwhile.
socket.on('connect', refresh);
