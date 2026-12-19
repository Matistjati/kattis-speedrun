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
    return (await response.json()).map(([shortname, name, difficulty, length, bytes, language]) =>
        // "3.4", or "1.7 - 1.9" when partial scores are worth less.
        ({shortname, name, difficulty, length, bytes, language, max: Number(difficulty.split(' - ').at(-1))}));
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
    let shown = 0;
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
    return async () => {
        refreshOpenResult();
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
