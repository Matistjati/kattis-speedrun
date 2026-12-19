// Draws the queue page from a `queue_data` payload. A plain script rather than a
// module, so queue.html can call renderQueue() while the page is still being
// parsed: the data is there from the first paint instead of flashing in.

const VERDICT_ABBR = {
    'Accepted': 'AC',
    'Partially Accepted': 'PAC',
    'Wrong Answer': 'WA',
    'Time Limit Exceeded': 'TLE',
    'Run Time Error': 'RTE',
    'Memory Limit Exceeded': 'MLE',
    'Output Limit Exceeded': 'OLE',
    'Compile Error': 'CE',
    'Judge Error': 'JE',
    'Illegal Function': 'IF',
    'Already Solved': 'Skipped',
    'Sample Mismatch': 'Sample',
};

// Usernames and error messages are whatever people typed: never put them in
// innerHTML without this.
const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const userCell = (name) => `<td class="col-user" title="${escapeHtml(name)}">${escapeHtml(name)}</td>`;

// Difficulty as a coloured badge, using Kattis' easy/medium/hard bands.
const difficultyCell = (d) => {
    const tier = d < 2.8 ? 'easy' : d < 5.5 ? 'medium' : 'hard';
    return `<td class="col-num"><span class="diff-badge diff-${tier}">${Number(d).toFixed(1)}</span></td>`;
};

const problemCell = (shortname) =>
    `<td class="col-wrap"><a href="/problems/${encodeURIComponent(shortname)}">${escapeHtml(shortname)}</a></td>`;

// Short verdict code, with the full name (or what went wrong) on hover. Opens the
// result, see submission_result.js.
const verdictCell = (verdict, id, message) =>
    `<td title="${escapeHtml(message || verdict)}"><a href="/submission/${id}" class="result-link">${VERDICT_ABBR[verdict] ?? verdict}</a></td>`;

// -1 is for "unknown".
const cpuCell = (time) => `<td class="col-num">${time === null || time < 0 ? '–' : time}</td>`;

// "2 d 03:04:05", "03:04:05"
function formatDuration(ms) {
    const total = Math.max(0, Math.ceil(ms / 1000));
    const pad = (n) => String(n).padStart(2, '0');
    const days = Math.floor(total / 86400);
    return (days ? `${days} d ` : '')
        + [Math.floor(total / 3600) % 24, Math.floor(total / 60) % 60, total % 60].map(pad).join(':');
}

let clock = null;

// [label, value] of the time tile, or null when neither start nor end is set.
function speedrunTime(now) {
    const {starts_at, ends_at} = clock;
    if (starts_at && now < starts_at) return ['Starts in', formatDuration(starts_at - now)];
    if (ends_at) return now < ends_at ? ['Ends in', formatDuration(ends_at - now)] : ['Speedrun', 'Ended'];
    return starts_at ? ['Time elapsed', formatDuration(now - starts_at)] : null;
}

// The tiles that count; runs every second between updates.
function tick() {
    if (!clock) return;
    const now = Date.now() + clock.offset;
    const token_wait = clock.next_token_at - now;
    document.getElementById('token-countdown').textContent =
        clock.next_token_at && token_wait > 0 ? `in ${Math.ceil(token_wait / 1000)} s` : 'Available';
    const time = speedrunTime(now);
    document.getElementById('time-tile').hidden = !time;
    if (time) {
        document.getElementById('time-label').textContent = time[0];
        document.getElementById('time-value').textContent = time[1];
    }
}
setInterval(tick, 1000);

function renderQueue(data) {
    let queue_element = document.getElementById('waiting-submissions');
    let judging_element = document.getElementById('judged-submissions');
    queue_element.innerHTML = '';
    judging_element.innerHTML = '';

    data["pending"].forEach(element => {
        const submission = document.createElement('tr');
        submission.innerHTML = `
            ${difficultyCell(element.problem_difficulty)}
            ${problemCell(element.problem_shortname)}
            ${userCell(element.user_name)}
            <td>${element.submitted_at}</td>
            ${verdictCell(element.status, element.id)}
        `;
        queue_element.appendChild(submission);
    });

    data["judged"].forEach(element => {
        const submission = document.createElement('tr');
        submission.innerHTML = `
            ${difficultyCell(element.problem_difficulty)}
            ${problemCell(element.problem_shortname)}
            ${userCell(element.user_name)}
            <td>${element.submitted_at}</td>
            ${verdictCell(element.verdict, element.id, element.message)}
            <td class="col-num">${element.score ?? '–'}</td>
            ${cpuCell(element.run_time)}
        `;
        if (element.result) submission.className = `verdict-${element.result}`;

        judging_element.appendChild(submission);
    });

    let leaderboard = document.getElementById('leaderboard');
    leaderboard.innerHTML = '';

    data["user_scores"].forEach(([user_name,score]) => {
        const entry = document.createElement('li');
        entry.innerHTML = `<a class="lb-name" href="/submissions?user=${encodeURIComponent(user_name)}">${escapeHtml(user_name)}</a>`
            + `<small class="muted">${data["user_solves"]?.[user_name] ?? 0} solved</small><span class="lb-score">${Number(score).toFixed(1)}</span>`;
        leaderboard.appendChild(entry);
    });

    document.getElementById('queued').textContent = data["queued"];
    document.getElementById('queue-wait').textContent = data["queued"] > 1 ? waitText(data["queued"]) : '';
    document.getElementById('team-total').textContent = Number(data["team_total"]).toFixed(1);
    // Count by the server's clock; the visitor's may be off.
    clock = {offset: data["now"] - Date.now(), next_token_at: data["next_token_at"], starts_at: data["starts_at"], ends_at: data["ends_at"]};
    tick();

    drawPointsChart(document.getElementById('points-chart'), {...data["chart"], end: data["chart"].end ?? data["now"]});
}
