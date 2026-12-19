import { connectSocket } from './socketio.js';

// Keeps what the team did with this problem up to date, and adds copy buttons to
// the samples.

const team = document.getElementById('problem-team');

connectSocket([['queue_data', async () => {
    refreshOpenResult();
    try {
        const response = await fetch(team.dataset.url);
        if (!response.ok) return;
        team.innerHTML = await response.text();
        const warnings = document.getElementById('problem-warnings');
        const latest = team.querySelector('template.warnings').innerHTML;
        if (warnings.innerHTML.trim() !== latest.trim()) warnings.innerHTML = latest;
    } catch { /* the next update tries again */ }
}], ['submission_progress', showProgress]]);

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
