import { connectSocket } from './socketio.js';

// Tells you about the verdicts of your submissions, on whatever page you are, also for
// what was judged while you had none open. The browser remembers which were waiting.
// On every page for logged-in users, see base.html.

const MAX_NOTICES = 3;
const SECONDS = 12;   // an accepted one goes away by itself

const box = document.getElementById('verdicts');
const key = `waiting:${box.dataset.user}`;

function remembered() {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? [];
    } catch {
        return [];
    }
}
function remember(ids) {
    try {
        localStorage.setItem(key, JSON.stringify(ids));
    } catch { /* full or not allowed */ }
}

// Only there on pages that can open a result in a dialog.
const dialog = () => document.querySelector('.result-dialog[open]');
const isShown = (id) => location.pathname === `/submission/${id}` || dialog()?.querySelector(`.result[data-id="${id}"]`);

function notice(content, result) {
    const element = document.createElement('div');
    element.className = `verdict-notice ${result ? `verdict-${result}` : ''}`;
    const close = Object.assign(document.createElement('button'), {type: 'button', className: 'dialog-close', textContent: '×'});
    close.setAttribute('aria-label', 'Close');
    close.addEventListener('click', () => element.remove());
    element.append(content, close);
    box.append(element);
    if (result === 'success') setTimeout(() => element.remove(), SECONDS * 1000);
    while (box.children.length > MAX_NOTICES) box.firstElementChild.remove();
}

function link(href, text, className = '') {
    return Object.assign(document.createElement('a'), {href, textContent: text, className});
}

function tell(submission) {
    const {id, problem, verdict, result, points, of} = submission;
    const worth = result === 'success' ? `, ${points.toFixed(1)} points` : result === 'partial' ? `, ${points.toFixed(1)} of ${of.toFixed(1)} points` : '';
    notice(link(`/submission/${id}`, `${problem}: ${verdict}${worth}`, 'result-link'), result);
}

let checking = false;
let again = false;

async function check() {
    // Not in a tab nobody looks at; it is checked again when somebody does.
    if (document.hidden) return;
    if (checking) {
        again = true;
        return;
    }
    checking = true;
    try {
        const response = await fetch(`${box.dataset.url}?ids=${remembered().join()}`, {headers: {Accept: 'application/json'}});
        if (!response.ok || response.redirected) return;
        const {waiting, judged} = await response.json();
        // Another window may have told about some in the meantime.
        const known = new Set(remembered());
        const news = judged.filter(({id}) => known.has(id) && !isShown(id));
        // Behind an open dialog they can't be clicked: wait until it's closed.
        const later = dialog() ? news.map(({id}) => id) : [];
        remember([...waiting, ...later]);
        if (later.length) return;
        if (news.length > MAX_NOTICES) {
            const accepted = news.filter(({result}) => result === 'success').length;
            notice(link('/submissions?mine=1', `${news.length} of your submissions were judged, ${accepted} accepted`), null);
        } else news.forEach(tell);
    } catch {
        /* the next update tries again */
    } finally {
        checking = false;
        if (again) {
            again = false;
            check();
        }
    }
}

connectSocket([['queue_data', ({changed}) => { if (changed?.length !== 0) check(); }]]);
document.addEventListener('visibilitychange', check);
document.addEventListener('close', check, true);   // of a dialog
check();
