import { connectSocket } from './socketio.js';

// Every submission of the live speedrun, newest first, filtered here. The cells
// come from queue_render.js.

const form = document.getElementById('submission-filter');
const body = document.querySelector('#submission-table tbody');
const CHUNK = 100;   // rows added at a time while scrolling

const submissions = new Map();   // id -> row
let found = [];
let shown = 0;

const groupOf = (s) => (s.judged ? s.result ?? 'skipped' : 'waiting');

function rowOf(s) {
    const tr = document.createElement('tr');
    if (s.result) tr.className = `verdict-${s.result}`;
    tr.innerHTML = `
        ${difficultyCell(s.difficulty)}
        ${problemCell(s.problem)}
        ${userCell(s.user)}
        <td>${s.time}</td>
        ${verdictCell(s.verdict, s.id, s.message)}
        <td class="col-num">${s.score ?? '–'}</td>
        ${cpuCell(s.run_time)}
        <td title="${escapeHtml(s.language)}">${escapeHtml(s.language)}</td>
    `;
    return tr;
}

function showMore(count = CHUNK) {
    body.append(...found.slice(shown, shown + count).map(rowOf));
    shown = Math.min(found.length, shown + count);
}

function update(rows = CHUNK) {
    const data = new FormData(form);
    const search = data.get('q').trim().toLowerCase();
    const users = [data.get('mine'), data.get('user')].filter(Boolean);
    const wanted = data.get('result') ?? '';
    // "Not solved yet": not the problems that somebody got all the points of, nor the failed
    // tries at those where another one is waiting.
    const problemsWith = (test) => new Set(data.has('unsolved') ? [...submissions.values()].filter(test).map((s) => s.problem) : []);
    const solved = problemsWith((s) => s.result === 'success');
    const retried = problemsWith((s) => !s.judged);
    const counts = {'': 0, success: 0, partial: 0, failure: 0, waiting: 0};
    found = [];
    for (const s of submissions.values()) {
        if (search && !s.problem.includes(search)) continue;
        if (solved.has(s.problem) || (s.result === 'failure' && retried.has(s.problem))) continue;
        if (!users.every((user) => s.user === user)) continue;
        if (data.get('language') && s.language !== data.get('language')) continue;
        counts[''] += 1;
        if (groupOf(s) in counts) counts[groupOf(s)] += 1;
        if (!wanted || groupOf(s) === wanted) found.push(s);
    }
    found.sort((a, b) => b.id - a.id);
    for (const label of form.querySelectorAll('[data-count]')) label.textContent = counts[label.dataset.count];
    document.getElementById('submission-count').textContent =
        found.length ? `${found.length} submission${found.length === 1 ? '' : 's'}` : submissions.size ? 'No submissions match.' : 'No submissions yet.';
    body.replaceChildren();
    shown = 0;
    showMore(rows);
}

// The people and languages there are, leaving the chosen one chosen.
function fillMenus() {
    for (const name of ['user', 'language']) {
        const menu = form.elements[name];
        const have = new Set([...menu.options].map((option) => option.value));
        const missing = [...new Set([...submissions.values()].map((s) => s[name]))].filter((value) => !have.has(value));
        if (!missing.length) continue;
        const options = [...menu.options].slice(1).concat(missing.map((value) => new Option(value, value)));
        menu.append(...options.sort((a, b) => a.value.localeCompare(b.value)));
    }
}

function add(rows) {
    for (const row of rows) submissions.set(row.id, row);
    fillMenus();
}

function writeAddress() {
    const query = new URLSearchParams([...new FormData(form)].filter(([, value]) => value !== ''));
    if (query.has('mine')) query.set('mine', '1');
    history.replaceState(null, '', query.size ? `?${query}` : location.pathname);
}

function readAddress() {
    const query = new URLSearchParams(location.search);
    if (query.has('q')) form.elements.q.value = query.get('q');
    for (const name of ['user', 'language']) {
        // Also somebody without submissions yet.
        const value = query.get(name);
        if (value && ![...form.elements[name].options].some((option) => option.value === value)) form.elements[name].append(new Option(value, value));
        if (value) form.elements[name].value = value;
    }
    if (query.has('unsolved')) form.elements.unsolved.checked = true;
    if (form.elements.mine && query.has('mine')) form.elements.mine.checked = true;
    const result = form.querySelector(`[name="result"][value="${CSS.escape(query.get('result') ?? '')}"]`);
    if (result) result.checked = true;
}

form.addEventListener('input', () => { update(); writeAddress(); });
form.addEventListener('submit', (event) => event.preventDefault());
form.addEventListener('reset', () => setTimeout(() => { update(); writeAddress(); }));

add(JSON.parse(document.getElementById('submission-rows').textContent));
readAddress();
update(Math.max(CHUNK, window.keptRows ?? 0));   // see _keep_rows.html
new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting) && shown < found.length) showMore();
}, {rootMargin: '1200px'}).observe(document.getElementById('more'));

async function refresh(everything = false) {
    refreshOpenResult();
    // Only what can have changed: from the oldest one without a verdict.
    const ids = [...submissions.keys()];
    const waiting = [...submissions.values()].filter((s) => !s.judged).map((s) => s.id);
    const after = everything ? 0 : waiting.length ? Math.min(...waiting) : Math.max(0, ...ids) + 1;
    try {
        const response = await fetch(`${form.dataset.list}?after=${after}`);
        if (!response.ok) return;
        const rows = (await response.json()).filter((row) => JSON.stringify(row) !== JSON.stringify(submissions.get(row.id)));
        if (!rows.length) return;
        add(rows);
        update(Math.max(CHUNK, shown));
    } catch { /* the next update tries again */ }
}

const socket = connectSocket([['queue_data', ({changed}) => { if (changed?.length !== 0) refresh(); }], ['submission_progress', showProgress]]);
// Also after a lost connection; something may have happened meanwhile.
let connected = false;
socket.on('connect', () => { refresh(connected); connected = true; });
