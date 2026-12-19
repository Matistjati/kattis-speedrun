import { connectSocket } from './socketio.js';

// The problem list. All problems are loaded once and searched here, so every
// keystroke shows at once. The filters are kept in the address.

const form = document.getElementById('problem-filter');
const body = document.querySelector('#problem-table tbody');
const count = document.getElementById('problem-count');
const CHUNK = 60;   // rows added at a time while scrolling

let status = JSON.parse(document.getElementById('team-status').textContent);
let problems = [];
let found = [];
let shown = 0;
let sort = 'name';
let descending = false;

const SORTS = {
    name: (p) => p.rank,
    difficulty: (p) => p.max,
    length: (p) => p.length,
    bytes: (p) => p.bytes,
    ratio: (p) => p.ratio,
};
// Where the interesting end is the high one.
const DESCENDING_FIRST = new Set(['ratio']);

const STATUS = {
    '': () => true,
    unsolved: (s) => s !== 'solved',
    untried: (s) => !s,
    tried: (s) => s && s !== 'solved',
    solved: (s) => s === 'solved',
};

const plain = (text) => text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
const levelOf = (d) => (d < 2.8 ? 'easy' : d < 5.5 ? 'medium' : 'hard');

function element(tag, text, className) {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    if (className) result.className = className;
    return result;
}

function row(p) {
    const s = status[p.shortname];
    const tr = element('tr');
    if (s?.state === 'solved') tr.className = 'verdict-success';
    if (s?.state === 'partial') tr.className = 'verdict-partial';

    const name = element('td', undefined, 'col-wrap');
    const link = element('a', p.name);
    link.href = `/problems/${p.shortname}`;
    name.append(link);

    const difficulty = element('td', undefined, 'col-num');
    difficulty.append(element('span', p.difficulty, `diff-badge diff-${levelOf(p.max)}`));

    const state = element('td');
    if (s?.id) {
        const result = element('a', s.state === 'solved' ? 'Solved' : `${s.points.toFixed(1)} of ${s.of.toFixed(1)} points`, 'result-link');
        result.href = `/submission/${s.id}`;
        state.append(result, ` by ${s.user}`);
        state.title = state.textContent;
    } else {
        state.append(s ? (s.state === 'queued' ? 'In the queue' : 'Tried') : element('span', '–', 'muted'));
    }

    const solution = element('td', undefined, 'col-num');
    if (p.bytes === null) solution.append('–');
    else solution.append(`${p.bytes} bytes `, element('span', p.language, 'muted'));
    solution.title = solution.textContent;

    tr.append(name, difficulty, state, element('td', `${p.length} chars`, 'col-num'), solution,
        element('td', p.ratio === null ? '–' : p.ratio.toFixed(3), 'col-num'));
    return tr;
}

function showMore() {
    body.append(...found.slice(shown, shown + CHUNK).map(row));
    shown = Math.min(found.length, shown + CHUNK);
}

function filters() {
    const data = new FormData(form);
    const number = (name) => (data.get(name) === '' || data.get(name) === null ? null : Number(data.get(name)));
    return {
        words: plain(data.get('q').trim()).split(/\s+/).filter(Boolean),
        status: data.get('status') ?? '',
        levels: data.getAll('level'),
        min: number('min'), max: number('max'), bytes: number('bytes'), length: number('length'),
        language: data.get('language'),
        partial: data.has('partial'),
    };
}

function update() {
    const f = filters();
    const counts = Object.fromEntries(Object.keys(STATUS).map((key) => [key, 0]));
    found = [];
    for (const p of problems) {
        if (f.words.length && !f.words.every((word) => p.text.includes(word))) continue;
        if (f.levels.length && !f.levels.includes(levelOf(p.max))) continue;
        if (f.min !== null && p.max < f.min || f.max !== null && p.max > f.max) continue;
        if (f.bytes !== null && (p.bytes === null || p.bytes > f.bytes)) continue;
        if (f.length !== null && p.length > f.length) continue;
        if (f.language && p.language !== f.language) continue;
        if (f.partial && !p.partial) continue;
        const state = status[p.shortname]?.state;
        for (const key in STATUS) if (STATUS[key](state)) counts[key] += 1;
        if (STATUS[f.status]?.(state)) found.push(p);
    }
    for (const label of form.querySelectorAll('[data-count]')) label.textContent = counts[label.dataset.count];

    const key = SORTS[sort];
    const sign = descending ? -1 : 1;
    const exact = f.words.join(' ');
    found.sort((a, b) => {
        // What was typed exactly goes first.
        if (exact) {
            const difference = b.names.includes(exact) - a.names.includes(exact);
            if (difference) return difference;
        }
        const x = key(a), y = key(b);
        if (x === null || y === null) return (x === null) - (y === null) || a.rank - b.rank;
        return sign * (x - y) || a.rank - b.rank;
    });

    body.replaceChildren();
    shown = 0;
    showMore();
    count.textContent = found.length ? `${found.length} problem${found.length === 1 ? '' : 's'}` : 'No problems match.';
    for (const th of document.querySelectorAll('#problem-table th[data-sort]')) {
        if (th.dataset.sort === sort) th.setAttribute('aria-sort', descending ? 'descending' : 'ascending');
        else th.removeAttribute('aria-sort');
    }
}

function writeAddress() {
    const query = new URLSearchParams([...new FormData(form)].filter(([, value]) => value !== ''));
    if (sort !== 'name' || descending) query.set('sort', (descending ? '-' : '') + sort);
    history.replaceState(null, '', query.size ? `?${query}` : location.pathname);
}

function readAddress() {
    const query = new URLSearchParams(location.search);
    for (const input of form.elements) {
        if (!input.name) continue;
        const values = query.getAll(input.name);
        if (input.type === 'radio' || input.type === 'checkbox') {
            if (values.length) input.checked = values.includes(input.value);
        } else if (values.length) {
            input.value = values[0];
        }
    }
    if (!form.querySelector('[name="status"]:checked')) form.querySelector('[name="status"]').checked = true;
    const wanted = query.get('sort') ?? '';
    if (wanted.replace(/^-/, '') in SORTS) {
        sort = wanted.replace(/^-/, '');
        descending = wanted.startsWith('-');
    }
}

form.addEventListener('input', () => { update(); writeAddress(); });
form.addEventListener('submit', (event) => event.preventDefault());
form.addEventListener('reset', () => setTimeout(() => {
    [sort, descending] = ['name', false];
    update();
    writeAddress();
}));
document.querySelector('#problem-table thead').addEventListener('click', (event) => {
    const clicked = event.target.closest('th[data-sort]')?.dataset.sort;
    if (!clicked) return;
    descending = clicked === sort ? !descending : DESCENDING_FIRST.has(clicked);
    sort = clicked;
    update();
    writeAddress();
});

// Have the problem ready by the time it is clicked.
const prefetched = new Set();
body.addEventListener('pointerover', (event) => {
    const href = event.target.closest('a[href^="/problems/"]')?.getAttribute('href');
    if (!href || prefetched.has(href)) return;
    prefetched.add(href);
    document.head.append(Object.assign(document.createElement('link'), {rel: 'prefetch', href}));
});

const response = await fetch(form.dataset.list, {credentials: 'same-origin'});
const collator = new Intl.Collator('en', {numeric: true});
problems = (await response.json()).map(([shortname, name, difficulty, length, bytes, language]) => {
    const max = Number(difficulty.split(' - ').at(-1));
    const names = [plain(shortname), plain(name)];
    return {
        shortname, name, difficulty, length, bytes, language, max, names,
        partial: difficulty.includes(' - '),
        text: names.join(' '),
        ratio: bytes === null ? null : max / Math.max(bytes, 1),
    };
});
problems.sort((a, b) => collator.compare(a.name, b.name)).forEach((p, index) => { p.rank = index; });

const uses = {};
for (const p of problems) if (p.language) uses[p.language] = (uses[p.language] ?? 0) + 1;
form.elements.language.append(...Object.keys(uses).sort((a, b) => uses[b] - uses[a]).map((language) => new Option(language)));

readAddress();
update();
// Not on phones, where it would open the keyboard.
if (matchMedia('(pointer: fine)').matches) form.elements.q.focus({preventScroll: true});
new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting) && shown < found.length) showMore();
}, {rootMargin: '1200px'}).observe(document.getElementById('more'));

connectSocket([['queue_data', async () => {
    refreshOpenResult();
    try {
        const reply = await fetch(form.dataset.status);
        if (!reply.ok) return;
        const text = await reply.text();
        if (text === JSON.stringify(status)) return;
        status = JSON.parse(text);
        // Stay where the reader is: same rows, new status.
        const rows = shown;
        update();
        while (shown < Math.min(rows, found.length)) showMore();
    } catch { /* the next update tries again */ }
}], ['submission_progress', showProgress]]);
