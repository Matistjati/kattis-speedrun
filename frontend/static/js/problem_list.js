// What the problem list and "Shortest unsolved" have in common: all problems are loaded
// once, and shown a screenful at a time.

const CHUNK = 60;   // rows added at a time while scrolling

export const plain = (text) => text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
export const levelOf = (d) => (d < 2.8 ? 'easy' : d < 5.5 ? 'medium' : 'hard');

export function element(tag, text, className) {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    if (className) result.className = className;
    return result;
}

export async function loadProblems(url) {
    const response = await fetch(url, {credentials: 'same-origin'});
    return (await response.json()).map(([shortname, name, difficulty, length, bytes, language, source, authors]) =>
        // "3.4", or "1.7 - 1.9" when partial scores are worth less.
        ({
            shortname, name, difficulty, length, bytes, language, source, authors,
            max: Number(difficulty.split(' - ').at(-1)),
        }));
}

// The source and author filters (_origin_filter.html). Returns a function that gives the
// test for what is typed now. A full name means just that one; otherwise every word has to
// be in the name, so "ncpc 2023" finds "Nordic Collegiate Programming Contest (NCPC) 2023".
export function originFilter(form, problems) {
    const uses = {source: new Map(), author: new Map()};
    const count = (map, name) => map.set(name, (map.get(name) ?? 0) + 1);
    for (const p of problems) {
        if (p.source) count(uses.source, p.source);
        for (const author of p.authors) count(uses.author, author);
    }
    const known = {};
    for (const [kind, names] of Object.entries(uses)) {
        known[kind] = new Map([...names.keys()].map((name) => [name, plain(name)]));
        const sorted = [...names.keys()].sort((a, b) => names.get(b) - names.get(a) || a.localeCompare(b));
        form.elements[kind].list.append(...sorted.map((name) => new Option('', name)));
    }
    const matching = (kind) => {
        const typed = plain(form.elements[kind].value.trim());
        if (!typed) return null;
        const names = [...known[kind]];
        const exact = names.filter(([, text]) => text === typed);
        const words = typed.split(/\s+/);
        return new Set((exact.length ? exact : names.filter(([, text]) => words.every((word) => text.includes(word)))).map(([name]) => name));
    };
    return () => {
        const sources = matching('source');
        const authors = matching('author');
        return (p) => (!sources || sources.has(p.source)) && (!authors || p.authors.some((author) => authors.has(author)));
    };
}

// The cells that look the same everywhere.
export function nameCell(p) {
    const cell = element('td', undefined, 'col-wrap');
    const link = element('a', p.name);
    link.href = `/problems/${p.shortname}`;
    cell.append(link);
    return cell;
}

export function difficultyCell(p) {
    const cell = element('td', undefined, 'col-num');
    cell.append(element('span', p.difficulty, `diff-badge diff-${levelOf(p.max)}`));
    return cell;
}

export const lengthCell = (p) => element('td', `${p.length} chars`, 'col-num');

export function solutionCell(p) {
    const cell = element('td', undefined, 'col-num');
    if (p.bytes === null) cell.append('–');
    else cell.append(`${p.bytes} bytes `, element('span', p.language, 'muted'));
    cell.title = cell.textContent;
    return cell;
}

export const ratioCell = (ratio) => element('td', ratio === null ? '–' : ratio.toFixed(3), 'col-num');

// Fills a <tbody>, adding rows when `more`, right below the table, comes near.
// row(item, index) makes a <tr>.
export function scrollingRows(body, more, row) {
    let items = [];
    let shown = window.keptRows ?? 0;   // see _keep_rows.html
    const add = (count) => {
        body.append(...items.slice(shown, shown + count).map((item, i) => row(item, shown + i)));
        shown = Math.min(items.length, shown + count);
        // It only tells about changes, so ask anew: on a tall screen `more` may still be near.
        observer.unobserve(more);
        observer.observe(more);
    };
    const observer = new IntersectionObserver((entries) => {
        if (entries.at(-1).isIntersecting && shown < items.length) add(CHUNK);
    }, {rootMargin: '1200px'});

    // Have the problem ready by the time it is clicked.
    const prefetched = new Set();
    body.addEventListener('pointerover', (event) => {
        const href = event.target.closest('a[href^="/problems/"]')?.getAttribute('href');
        if (!href || prefetched.has(href)) return;
        prefetched.add(href);
        document.head.append(Object.assign(document.createElement('link'), {rel: 'prefetch', href}));
    });

    // keepPlace: as many rows as there were, for when only the contents changed.
    return (newItems, keepPlace = false) => {
        const count = keepPlace ? Math.max(CHUNK, shown) : CHUNK;
        items = newItems;
        shown = 0;
        body.replaceChildren();
        add(count);
    };
}

// Calls back with the team's status when it changed.
export function statusUpdates(url, status, changed) {
    let last = JSON.stringify(status);
    return async (data) => {
        refreshOpenResult();
        if (data.changed?.length === 0) return;
        try {
            const reply = await fetch(url);
            if (!reply.ok) return;
            const text = JSON.stringify(await reply.json());
            if (text === last) return;
            last = text;
            changed(JSON.parse(text));
        } catch { /* the next update tries again */ }
    };
}
