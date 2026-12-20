// Step chart of the team's points over time, as inline SVG, with the earlier speedruns
// as far as they were after the same time.
//
// chart: {name, start, end, events: [[ms, total, username, shortname, gain], ...],
//         earlier: [{name, color, events: [[ms since its start, total], ...]}, ...]}
// earlier may be left out when drawing again.

const CHART_TIME = new Intl.DateTimeFormat('sv-SE', {timeZone: 'Europe/Stockholm', hour: '2-digit', minute: '2-digit'});
const CHART_DATE = new Intl.DateTimeFormat('en-GB', {timeZone: 'Europe/Stockholm', day: 'numeric', month: 'short'});

const svgElement = (name, attributes = {}, text = null) => {
    const element = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    if (text !== null) element.textContent = text;
    return element;
};

// A round step that gives at most `count` intervals up to `max`.
function niceStep(max, count) {
    const raw = max / count;
    const power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 5, 10].map((m) => m * power).find((step) => step >= raw);
}

// A name with the colour of its line.
function chartKey(run, text, tag = 'span') {
    return Object.assign(document.createElement(tag), {className: `chart-key chart-color-${run.color ?? 'current'}`, textContent: text});
}

function drawPointsChart(container, chart) {
    chart = {...chart, earlier: chart.earlier ?? container._chart?.earlier ?? []};
    container._chart = chart;
    if (!container._observer) {
        let width = container.clientWidth;
        container._observer = new ResizeObserver(() => {
            if (container.clientWidth === width) return;
            width = container.clientWidth;
            drawPointsChart(container, container._chart);
        });
        container._observer.observe(container);
    }

    const events = chart.events;
    if (!events.length) {
        container.replaceChildren(Object.assign(document.createElement('p'), {className: 'muted', textContent: 'No points yet.'}));
        return;
    }

    const width = Math.max(280, container.clientWidth), height = 300;
    const margin = {top: 24, right: 52, bottom: 28, left: 44};
    const start = Math.min(chart.start, events[0][0]);
    const end = Math.max(chart.end, events[events.length - 1][0], start + 60000);
    const earlier = chart.earlier.map((run) => ({
        ...run, events: run.events.map(([ms, total]) => [chart.start + ms, total]).filter(([t]) => t <= end),
    }));
    const totalAt = (run, t) => run.events.findLast((e) => e[0] <= t)?.[1] ?? 0;
    const top = Math.max(...events.map((e) => e[1]), ...earlier.map((run) => totalAt(run, end)));
    const yStep = niceStep(top, 4);
    const yMax = Math.ceil(top / yStep) * yStep;
    const x = (t) => margin.left + (t - start) / (end - start) * (width - margin.left - margin.right);
    const y = (v) => height - margin.bottom - v / yMax * (height - margin.top - margin.bottom);

    const last = events[events.length - 1];
    const svg = svgElement('svg', {
        width, height, viewBox: `0 0 ${width} ${height}`, tabindex: 0, role: 'img',
        'aria-label': `Team points over time, ${last[1].toFixed(1)} points after ${events.length} gains.${earlier.map((run) => ` ${run.name} had ${totalAt(run, end).toFixed(1)} after the same time.`).join('')} Arrow keys step through them.`,
    });

    for (let v = 0; v <= yMax + yStep / 2; v += yStep) {
        svg.append(svgElement('line', {class: 'chart-grid', x1: margin.left, x2: width - margin.right, y1: y(v), y2: y(v)}));
        svg.append(svgElement('text', {class: 'chart-tick', x: margin.left - 8, y: y(v) + 4, 'text-anchor': 'end'},
            yStep < 1 ? v.toFixed(1) : Math.round(v).toLocaleString('en')));
    }

    // Whole minutes or hours, as many as fit.
    const MINUTE = 60000;
    const room = Math.max(2, Math.floor((width - margin.left - margin.right) / 70));
    const xStep = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440, 2880, 10080].map((m) => m * MINUTE)
        .find((step) => (end - start) / step <= room) ?? (end - start);
    for (let t = Math.ceil(start / xStep) * xStep; t <= end; t += xStep) {
        svg.append(svgElement('text', {class: 'chart-tick', x: x(t), y: height - 8, 'text-anchor': 'middle'},
            xStep >= 1440 * MINUTE ? CHART_DATE.format(t) : CHART_TIME.format(t)));
    }

    const steps = (from, points) => `M${x(from)},${y(0)}${points.map(([t, total]) => `H${x(t)}V${y(total)}`).join('')}H${x(end)}`;
    const line = steps(start, events);
    svg.append(svgElement('path', {class: 'chart-area', d: `${line}V${y(0)}Z`}));
    const lastY = y(last[1]);
    for (const run of earlier) svg.append(svgElement('path', {class: `chart-line chart-earlier chart-color-${run.color}`, d: steps(chart.start, run.events)}));
    svg.append(svgElement('path', {class: 'chart-line', d: line}));
    svg.append(svgElement('circle', {class: 'chart-dot', cx: x(end), cy: lastY, r: 4}));
    svg.append(svgElement('text', {class: 'chart-label', x: x(end) + 8, y: lastY + 4}, last[1].toFixed(1)));

    // Crosshair and tooltip. They follow the pointer, also where nothing was gained for long,
    // and snap to a gain close to it.
    const SNAP = 5;
    const crosshair = svgElement('line', {class: 'chart-crosshair', y1: margin.top, y2: height - margin.bottom, visibility: 'hidden'});
    const marker = svgElement('circle', {class: 'chart-dot', r: 4, visibility: 'hidden'});
    svg.append(crosshair, marker);
    const tooltip = document.createElement('div');
    tooltip.className = 'chart-tooltip';
    tooltip.hidden = true;

    let selected = null;
    // The gain at `index`, or a time after it and before the next one; -1 is before the first.
    const select = (index, t = events[index]?.[0]) => {
        selected = index;
        const visibility = index === null ? 'hidden' : 'visible';
        crosshair.setAttribute('visibility', visibility);
        marker.setAttribute('visibility', visibility);
        tooltip.hidden = index === null;
        if (index === null) return;
        const [gainedAt, total, user, problem, gain] = events[index] ?? [t, 0];
        crosshair.setAttribute('x1', x(t));
        crosshair.setAttribute('x2', x(t));
        marker.setAttribute('cx', x(t));
        marker.setAttribute('cy', y(total));
        const value = document.createElement('strong');
        value.textContent = `${total.toFixed(1)} points`;
        const detail = document.createElement('div');
        if (index >= 0) detail.textContent = `${gain >= 0 ? '+' : ''}${gain.toFixed(1)} ${user} · ${problem}${t === gainedAt ? '' : ` at ${CHART_TIME.format(gainedAt)}`}`;
        const when = document.createElement('div');
        when.className = 'muted';
        when.textContent = `${CHART_DATE.format(t)} ${CHART_TIME.format(t)}`;
        tooltip.replaceChildren(value, detail, when);
        if (t >= chart.start) tooltip.append(...earlier.map((run) => {
            const then = totalAt(run, t), ahead = total - then;
            return chartKey(run, `${run.name}: ${then.toFixed(1)} (${Math.abs(ahead).toFixed(1)} ${ahead < 0 ? 'behind' : 'ahead'})`, 'div');
        }));
        tooltip.style.top = `${svg.getBoundingClientRect().top - container.getBoundingClientRect().top + 8}px`;
        const left = x(t) + 12 + tooltip.offsetWidth > width ? x(t) - 12 - tooltip.offsetWidth : x(t) + 12;
        tooltip.style.left = `${Math.max(0, left)}px`;
    };
    svg.addEventListener('pointermove', (event) => {
        const pointer = event.clientX - svg.getBoundingClientRect().left;
        let nearest = 0;
        events.forEach((e, i) => {
            if (Math.abs(x(e[0]) - pointer) < Math.abs(x(events[nearest][0]) - pointer)) nearest = i;
        });
        if (Math.abs(x(events[nearest][0]) - pointer) <= SNAP) return select(nearest);
        const t = start + (pointer - margin.left) / (width - margin.left - margin.right) * (end - start);
        const then = Math.min(end, Math.max(start, t));
        select(events.findLastIndex((e) => e[0] <= then), then);
    });
    svg.addEventListener('pointerleave', () => select(null));
    svg.addEventListener('blur', () => select(null));
    svg.addEventListener('keydown', (event) => {
        const step = {ArrowLeft: -1, ArrowRight: 1}[event.key];
        if (!step) return;
        event.preventDefault();
        select(selected === null ? events.length - 1 : Math.min(events.length - 1, Math.max(0, selected + step)));
    });

    container.replaceChildren(svg, tooltip);
    if (earlier.length) {
        const legend = document.createElement('div');
        legend.className = 'chart-legend';
        const now = chartKey({}, `${chart.name} `);
        now.append(Object.assign(document.createElement('strong'), {textContent: last[1].toFixed(1)}));
        legend.append(now, ...earlier.map((run) => chartKey(run, `${run.name} ${totalAt(run, end).toFixed(1)}`)),
            Object.assign(document.createElement('span'), {className: 'muted', textContent: 'Earlier ones after the same time'}));
        container.prepend(legend);
    }
}
