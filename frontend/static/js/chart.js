// Step chart of the team's points over time, as inline SVG, with the previous speedrun
// as far as it was after the same time.
//
// chart: {name, start, end, events: [[ms, total, username, shortname, gain], ...],
//         previous: {name, events: [[ms since its start, total], ...]} or null}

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

function drawPointsChart(container, chart) {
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
    const previous = chart.previous && {
        name: chart.previous.name,
        events: chart.previous.events.map(([ms, total]) => [chart.start + ms, total]).filter(([t]) => t <= end),
    };
    const previousAt = (t) => previous.events.findLast((e) => e[0] <= t)?.[1] ?? 0;
    const top = Math.max(...events.map((e) => e[1]), previous ? previousAt(end) : 0);
    const yStep = niceStep(top, 4);
    const yMax = Math.ceil(top / yStep) * yStep;
    const x = (t) => margin.left + (t - start) / (end - start) * (width - margin.left - margin.right);
    const y = (v) => height - margin.bottom - v / yMax * (height - margin.top - margin.bottom);

    const last = events[events.length - 1];
    const svg = svgElement('svg', {
        width, height, viewBox: `0 0 ${width} ${height}`, tabindex: 0, role: 'img',
        'aria-label': `Team points over time, ${last[1].toFixed(1)} points after ${events.length} gains.${previous ? ` ${previous.name} had ${previousAt(end).toFixed(1)} after the same time.` : ''} Arrow keys step through them.`,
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
    if (previous) {
        const total = previousAt(end), totalY = y(total);
        svg.append(svgElement('path', {class: 'chart-line chart-previous', d: steps(chart.start, previous.events)}));
        // Next to the other number, not on top of it.
        const side = totalY >= lastY ? 1 : -1;
        const labelY = Math.abs(totalY - lastY) < 16 ? lastY + side * 16 : totalY;
        svg.append(svgElement('text', {class: 'chart-label chart-previous', x: x(end) + 8, y: labelY + 4}, total.toFixed(1)));
    }
    svg.append(svgElement('path', {class: 'chart-line', d: line}));
    svg.append(svgElement('circle', {class: 'chart-dot', cx: x(end), cy: lastY, r: 4}));
    svg.append(svgElement('text', {class: 'chart-label', x: x(end) + 8, y: lastY + 4}, last[1].toFixed(1)));

    // Crosshair and tooltip, snapping to the nearest gain.
    const crosshair = svgElement('line', {class: 'chart-crosshair', y1: margin.top, y2: height - margin.bottom, visibility: 'hidden'});
    const marker = svgElement('circle', {class: 'chart-dot', r: 4, visibility: 'hidden'});
    svg.append(crosshair, marker);
    const tooltip = document.createElement('div');
    tooltip.className = 'chart-tooltip';
    tooltip.hidden = true;

    let selected = null;
    const select = (index) => {
        selected = index;
        const visibility = index === null ? 'hidden' : 'visible';
        crosshair.setAttribute('visibility', visibility);
        marker.setAttribute('visibility', visibility);
        tooltip.hidden = index === null;
        if (index === null) return;
        const [t, total, user, problem, gain] = events[index];
        crosshair.setAttribute('x1', x(t));
        crosshair.setAttribute('x2', x(t));
        marker.setAttribute('cx', x(t));
        marker.setAttribute('cy', y(total));
        const value = document.createElement('strong');
        value.textContent = `${total.toFixed(1)} points`;
        const detail = document.createElement('div');
        detail.textContent = `${gain >= 0 ? '+' : ''}${gain.toFixed(1)} ${user} · ${problem}`;
        const when = document.createElement('div');
        when.className = 'muted';
        when.textContent = `${CHART_DATE.format(t)} ${CHART_TIME.format(t)}`;
        tooltip.replaceChildren(value, detail, when);
        if (previous && t >= chart.start) {
            const then = previousAt(t), ahead = total - then;
            const compared = document.createElement('div');
            compared.className = 'chart-compared';
            compared.textContent = `${previous.name}: ${then.toFixed(1)} (${Math.abs(ahead).toFixed(1)} ${ahead < 0 ? 'behind' : 'ahead'})`;
            tooltip.append(compared);
        }
        const left = x(t) + 12 + tooltip.offsetWidth > width ? x(t) - 12 - tooltip.offsetWidth : x(t) + 12;
        tooltip.style.left = `${Math.max(0, left)}px`;
    };
    svg.addEventListener('pointermove', (event) => {
        const pointer = event.clientX - svg.getBoundingClientRect().left;
        let nearest = 0;
        events.forEach((e, i) => {
            if (Math.abs(x(e[0]) - pointer) < Math.abs(x(events[nearest][0]) - pointer)) nearest = i;
        });
        select(nearest);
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
    if (previous) {
        const legend = document.createElement('div');
        legend.className = 'chart-legend';
        for (const [name, type] of [[chart.name, ''], [`${previous.name}, after the same time`, 'chart-previous']]) {
            const item = document.createElement('span');
            item.className = type;
            item.textContent = name;
            legend.append(item);
        }
        container.prepend(legend);
    }
}
