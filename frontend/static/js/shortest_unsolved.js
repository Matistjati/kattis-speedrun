import { connectSocket } from './socketio.js';
import {
    difficultyCell, element, lengthCell, loadProblems, nameCell, originFilter, ratioCell, scrollingRows, solutionCell,
    statusUpdates,
} from './problem_list.js';

// The problems that still have points and aren't in the queue, quickest first.

const form = document.getElementById('unsolved-filter');
const count = document.getElementById('problem-count');

let status = JSON.parse(document.getElementById('team-status').textContent);
let problems = [];
let fromTyped = () => () => true;   // see originFilter(), once there are problems

// What to sort by, lowest first; null: not in the list.
const SORTS = {
    statement: (p) => p.length,
    solution: (p) => p.bytes,
    ratio: (p) => (p.ratio === null ? null : -p.ratio),
};

const show = scrollingRows(document.querySelector('#unsolved-table tbody'), document.getElementById('more'), (p, index) => {
    const tr = element('tr');
    tr.append(element('td', index + 1, 'col-num muted'), nameCell(p), difficultyCell(p), lengthCell(p), solutionCell(p),
        ratioCell(p.ratio));
    return tr;
});

function update(keepPlace = false) {
    const data = new FormData(form);
    const min = data.get('min') === '' ? -Infinity : Number(data.get('min'));
    const max = data.get('max') === '' ? Infinity : Number(data.get('max'));
    const key = SORTS[data.get('sort')];
    const fromThere = fromTyped();
    const found = [];
    for (const problem of problems) {
        const s = status[problem.shortname];
        if (s?.state === 'solved' || s?.queued || problem.max < min || problem.max > max || !fromThere(problem)) continue;
        const left = s?.state === 'partial' ? s.of - s.points : problem.max;
        // One solution is 0 bytes long; count it as 1.
        const p = {...problem, ratio: problem.bytes === null ? null : left / Math.max(problem.bytes, 1)};
        if (key(p) !== null) found.push(p);
    }
    found.sort((a, b) => key(a) - key(b) || a.length - b.length);
    show(found, keepPlace);
    count.textContent = found.length ? `${found.length} problem${found.length === 1 ? '' : 's'}` : 'No unsolved problems match.';
}

function writeAddress() {
    const query = new URLSearchParams([...new FormData(form)].filter(([, value]) => value !== ''));
    if (query.get('sort') === 'statement') query.delete('sort');
    history.replaceState(null, '', query.size ? `?${query}` : location.pathname);
}

const query = new URLSearchParams(location.search);
for (const name of ['min', 'max', 'source', 'author']) if (query.has(name)) form.elements[name].value = query.get(name);
form.elements.sort.value = query.get('sort') in SORTS ? query.get('sort') : 'statement';

form.addEventListener('input', () => { update(); writeAddress(); });
form.addEventListener('submit', (event) => event.preventDefault());
form.addEventListener('reset', () => setTimeout(() => { update(); writeAddress(); }));

problems = await loadProblems(form.dataset.list);
fromTyped = originFilter(form, problems);
update(true);
connectSocket([['queue_data', statusUpdates(form.dataset.status, status, (latest) => {
    status = latest;
    update(true);
})], ['submission_progress', showProgress]]);
