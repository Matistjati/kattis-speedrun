import { connectSocket } from './socketio.js';

const VERDICT_ABBR = {
    'Accepted': 'AC',
    'Wrong Answer': 'WA',
    'Time Limit Exceeded': 'TLE',
    'Run Time Error': 'RTE',
    'Memory Limit Exceeded': 'MLE',
    'Output Limit Exceeded': 'OLE',
    'Compile Error': 'CE',
    'Judge Error': 'JE',
    'Illegal Function': 'IF',
};

// Difficulty as a coloured badge, using Kattis' easy/medium/hard bands.
const difficultyCell = (d) => {
    const tier = d < 2.8 ? 'easy' : d < 5.5 ? 'medium' : 'hard';
    return `<td class="col-num"><span class="diff-badge diff-${tier}">${Number(d).toFixed(1)}</span></td>`;
};

const problemCell = (shortname) =>
    `<td class="col-wrap"><a href="https://open.kattis.com/problems/${encodeURIComponent(shortname)}" target="_blank" rel="noopener">${shortname}</a></td>`;

// Short verdict code, with the full name on hover. Links to the submission on
// Kattis once there is one.
const verdictCell = (verdict, url) => {
    const text = VERDICT_ABBR[verdict] ?? verdict;
    const content = url ? `<a href="${url}" target="_blank" rel="noopener">${text}</a>` : text;
    return `<td title="${verdict}">${content}</td>`;
};

const socket = connectSocket([
        ['queue_data', (data) => {
            let queue_element = document.getElementById('waiting-submissions');
            let judging_element = document.getElementById('judged-submissions');
            queue_element.innerHTML = '';
            judging_element.innerHTML = '';

            data["pending"].forEach(element => {
                const submission = document.createElement('tr');
                submission.innerHTML = `
                    ${difficultyCell(element.problem_difficulty)}
                    ${problemCell(element.problem_shortname)}
                    <td>${element.user_name}</td>
                    <td>${element.submitted_at}</td>
                    ${verdictCell(element.status)}
                `;
                queue_element.appendChild(submission);
            });

            data["judged"].forEach(element => {
                const submission = document.createElement('tr');
                submission.innerHTML = `
                    ${difficultyCell(element.problem_difficulty)}
                    ${problemCell(element.problem_shortname)}
                    <td>${element.user_name}</td>
                    <td>${element.submitted_at}</td>
                    ${verdictCell(element.verdict, element.kattis_url)}
                    <td class="col-num">${element.score}</td>
                    <td class="col-num">${element.run_time}</td>
                `;
                if (element.score == 100) submission.className = 'verdict-success';
                else if (element.score == 0) submission.className = 'verdict-failure';
                else submission.className = 'verdict-partial';

                judging_element.appendChild(submission);
            });

            console.log(data["user_scores"]);
            let leaderboard = document.getElementById('leaderboard');
            leaderboard.innerHTML = '';

            data["user_scores"].forEach(([user_name,score]) => {
                const entry = document.createElement('li');
                entry.innerHTML = `<span class="lb-name">${user_name}</span><span class="lb-score">${Number(score).toFixed(1)}</span>`;
                leaderboard.appendChild(entry);
            });

            let refresh_counter = document.getElementById('refresh-counter');
            console.log(refresh_counter)
            console.log(data)
            if (data["token_refresh"] < 0) refresh_counter.innerHTML = 'At least one token available';
            else refresh_counter.innerHTML = `Time till refresh: ${data["token_refresh"]} seconds`;

            console.log('Queue update:', data);
        }]
    ]
)
socket.emit('get_queue_data');
