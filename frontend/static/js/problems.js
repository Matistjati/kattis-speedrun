import { connectSocket } from './socketio.js';
import {
    difficultyCell, element, lengthCell, levelOf, loadProblems, nameCell, originFilter, plain, ratioCell, scrollingRows,
    solutionCell, statusUpdates,
} from './problem_list.js';

// The problem list. All problems are loaded once and searched here, so every
// keystroke shows at once. The filters are kept in the address.

const form = document.getElementById('problem-filter');
const count = document.getElementById('problem-count');

let status = JSON.parse(document.getElementById('team-status').textContent);
let problems = [];
let fromTyped = () => () => true;   // see originFilter(), once there are problems
let found = [];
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

function row(p) {
    const s = status[p.shortname];
    const tr = element('tr');
    if (s?.state === 'solved') tr.className = 'verdict-success';
    if (s?.state === 'partial') tr.className = 'verdict-partial';

    const state = element('td');
    if (s?.id) {
        const result = element('a', s.state === 'solved' ? 'Solved' : `${s.points.toFixed(1)} of ${s.of.toFixed(1)} points`, 'result-link');
        result.href = `/submission/${s.id}`;
        state.append(result, ` by ${s.user}`);
        state.title = state.textContent;
    } else {
        state.append(s ? (s.state === 'queued' ? 'In the queue' : 'Tried') : element('span', '–', 'muted'));
    }

    tr.append(nameCell(p), difficultyCell(p), state, lengthCell(p), solutionCell(p), ratioCell(p.ratio));
    return tr;
}

const show = scrollingRows(document.querySelector('#problem-table tbody'), document.getElementById('more'), row);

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

function update(keepPlace = false) {
    const f = filters();
    const fromThere = fromTyped();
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
        if (!fromThere(p)) continue;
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

    show(found, keepPlace);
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

const collator = new Intl.Collator('en', {numeric: true});
problems = (await loadProblems(form.dataset.list)).map((p) => {
    const names = [plain(p.shortname), plain(p.name)];
    return {
        ...p, names,
        partial: p.difficulty.includes(' - '),
        text: names.join(' '),
        ratio: p.bytes === null ? null : p.max / Math.max(p.bytes, 1),
    };
});
problems.sort((a, b) => collator.compare(a.name, b.name)).forEach((p, index) => { p.rank = index; });

const uses = {};
for (const p of problems) if (p.language) uses[p.language] = (uses[p.language] ?? 0) + 1;
form.elements.language.append(...Object.keys(uses).sort((a, b) => uses[b] - uses[a]).map((language) => new Option(language)));
fromTyped = originFilter(form, problems);

readAddress();
update(true);
// Not on phones, where it would open the keyboard.
if (matchMedia('(pointer: fine)').matches) form.elements.q.focus({preventScroll: true});

connectSocket([['queue_data', statusUpdates(form.dataset.status, status, (latest) => {
    status = latest;
    update(true);
})], ['submission_progress', showProgress]]);
