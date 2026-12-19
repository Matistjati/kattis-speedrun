import { connectSocket } from './socketio.js';

// Keeps what the team did with this problem up to date, and adds copy buttons to
// the samples.

const team = document.getElementById('problem-team');
const solvedBy = () => team.querySelector('template.warnings').dataset.solvedBy;
let solved = solvedBy() !== undefined;
let updates = 0;

// For everyone else who has the problem open, wherever on the page they are. A popover,
// to be on top of an open result too.
function announceSolved(user) {
    const notice = Object.assign(document.createElement('div'), {className: 'solved-notice', popover: 'manual'});
    const text = document.createElement('p');
    text.setAttribute('role', 'alert');
    const close = Object.assign(document.createElement('button'), {type: 'button', className: 'dialog-close', textContent: '×'});
    close.setAttribute('aria-label', 'Close');
    close.addEventListener('click', () => notice.remove());
    notice.append(text, close);
    document.body.append(notice);
    notice.showPopover?.();
    text.textContent = `${user} just solved this. Another submission gives no points.`;
    // Seen from another tab as well.
    document.title = `Solved: ${document.title}`;
}

async function update() {
    const number = ++updates;
    refreshOpenResult();
    try {
        const response = await fetch(team.dataset.url);
        if (!response.ok) return;
        const html = await response.text();
        if (number !== updates) return;   // a newer one is on its way
        team.innerHTML = html;
        const warnings = document.getElementById('problem-warnings');
        const latest = team.querySelector('template.warnings').innerHTML;
        if (warnings.innerHTML.trim() !== latest.trim()) warnings.innerHTML = latest;
        if (solvedBy() !== undefined && !solved) {
            solved = true;
            if (!('mine' in team.querySelector('template.warnings').dataset)) announceSolved(solvedBy());
        }
    } catch { /* the next update tries again */ }
}

// When it would be judged if it was submitted now: the hardest go first.
const submitWait = document.getElementById('submit-wait');
function showSubmitWait(waiting) {
    if (!submitWait) return;
    submitWait.hidden = solved;
    const ahead = waiting.filter((difficulty) => difficulty >= Number(submitWait.dataset.difficulty)).length;
    submitWait.textContent = ahead ? `If you submit now: #${ahead + 1} in the queue, ${waitText(ahead + 1)}.` : 'If you submit now: first in the queue.';
}
if (submitWait) showSubmitWait(JSON.parse(submitWait.dataset.waiting));

// Also on every (re)connection, for what happened without one.
connectSocket([['queue_data', async ({changed, waiting}) => {
    if (changed?.includes(team.dataset.problem) ?? true) await update();
    if (waiting) showSubmitWait(waiting);
}], ['connect', update], ['submission_progress', showProgress]]);

for (const pre of document.querySelectorAll('.problembody table.sample pre')) {
    const box = document.createElement('div');
    box.className = 'source sample-box';
    const button = Object.assign(document.createElement('button'), {type: 'button', className: 'copy-code', textContent: 'Copy'});
    const code = document.createElement('code');
    code.textContent = pre.textContent;
    pre.replaceChildren(code);
    pre.replaceWith(box);
    box.append(button, pre);
}
