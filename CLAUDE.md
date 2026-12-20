# CLAUDE.md

Guidance for working in this repository.

## What this is

A live "Kattis speedrun" contest app: users log in with just a username, submit
solutions to [Kattis](https://open.kattis.com) problems, and a background worker relays
each submission to Kattis, records the verdict, and broadcasts an updated queue +
leaderboard to all connected clients over WebSocket.

Flask + Flask-SQLAlchemy (SQLite) + Flask-Login + Flask-SocketIO. Submissions are
relayed to Kattis through the vendored `kattis-cli/submit.py`.

## Running it

```bash
source environ.sh                 # sets FLASK_APP=backend.app:create_app, PYTHONPATH=.:./kattis-cli
python3.12 backend/app.py         # serves on 0.0.0.0:5000 (debug reloader on)
```

- **Use `python3.12`, not `python3`.** On this machine bare `python3` is 3.10 and lacks
  the dependencies; the project's packages (Flask, lxml 6.x, etc.) live under 3.12, which
  is also what the `flask` CLI uses.
- First-time DB setup: `flask init_db` creates the schema and seeds the first `SpeedRun`
  row. The DB lives at `instance/app.db`.
- **Start a new speedrun:** `flask new_speedrun "December 2026"`. The newest `SpeedRun` row
  is the live one; the previous one moves to `/history`. Safe while the server is running.
  Add `--start` / `--end "2026-12-20 18:00"` (Stockholm time) for countdowns.
- `flask set_start "2026-12-19 12:35"` (or `none`) changes the live one's start. Before it,
  `/submit` refuses; the points chart begins there.
- `flask set_end "2026-12-20 18:00"` (or `none`) changes the live one's end. After it,
  `/submit` refuses; what is already queued still gets judged.
- `flask upgrade_db` migrates an older DB to the current schema (backs it up
  first, no-op if already current). `deploy.sh` runs it on every deploy.
- **Kattis auth:** submissions require `~/.kattisrc` (the `[user]` token + `[kattis]`
  URLs). Without it, the worker keeps waiting and nothing is judged.
- The background judging thread starts in `app.py`'s `__main__` block (gated on
  `WERKZEUG_RUN_MAIN`), so it runs under the reloader child — look for
  `[main] Starting queue runner` in the log.

## Deployment (speedrun.progolymp.se)

Deployed on the `po` host (`webmaster@37.152.61.245`, alias `po` in `~/.bashrc`) at
`~/dev/kattis-speedrun`, served at **https://speedrun.progolymp.se**.

- **Production entry point:** `serve.py` — starts the judging thread and runs
  `socketio.run(..., debug=False, allow_unsafe_werkzeug=True)` (the `__main__` reloader
  gate means a plain import wouldn't start the worker). Binds `127.0.0.1:5000` (override
  via `HOST`/`PORT`).
- **systemd:** `/etc/systemd/system/kattis-speedrun.service` (runs as `webmaster`, the
  venv python, `Restart=on-failure`, enabled at boot).
- **nginx:** `/etc/nginx/sites-available/speedrun.nginx` proxies to `:5000` with a
  dedicated `/socket.io` location carrying the WebSocket upgrade headers. TLS via certbot
  (auto-renew); HTTP→HTTPS redirect. HTTPS is required because `SESSION_COOKIE_SECURE=True`.
- **Kattis auth:** `.kattisrc` lives in the **project root** (the service's cwd) on the
  server, not `~`. `submit.py`'s `get_config()` checks cwd first; `.kattisrc` is gitignored.
- **Deploy is git-based.** The server dir is a clone tracking `origin/master`. Commit +
  push, then run the deploy script on the host (uses your forwarded SSH agent — go through
  the `po` alias, which is `ssh -A`):
  ```bash
  git push origin master
  ssh -A po 'cd ~/dev/kattis-speedrun && ./deploy.sh'
  ```
  `./undo.sh` (on the laptop) lists, or undoes and deploys, what was changed on 19 December 2026
  while nobody was watching (the commits between two tags).
  `deploy.sh` does `git pull --ff-only`, `pip install -r requirements.txt` into the venv,
  stops the service, runs `flask upgrade_db`, and starts it again. `instance/` (DB + secret key) and
  `.kattisrc` are gitignored, so the pull never touches the live DB or the Kattis token.
- **Sync the DB up** (overwrites the server's, e.g. seeding from local): stop the service
  first for a clean SQLite copy —
  `sudo systemctl stop kattis-speedrun`, `rsync instance/app.db …:~/dev/kattis-speedrun/instance/app.db`,
  `sudo systemctl start kattis-speedrun`.
- Logs: `ssh -A po 'journalctl -u kattis-speedrun -f'`.

## Architecture

- `backend/app.py` — app factory (`create_app`), blueprint registration, `/` and
  `/debug/db` routes, the SocketIO handlers, `init_db` CLI command, and
  `load_secret_key()` (see gotchas). Starts the judging thread.
- `backend/models.py` — `User` (username-only, no password), `Submission` (belongs to a
  `SpeedRun`), `SpeedRun`, the `Status` enum, and `current_speedrun()` (highest id).
  Anything live (queue, leaderboard, shortest unsolved) must filter on its id.
- `backend/scoring.py` — `Standings(speedrun)` replays the submissions in order: leaderboard,
  team total, best submission per problem, and the points-over-time chart.
- `backend/migrate.py` — `upgrade_db()`, the schema migration.
- `backend/import_speedrun.py` — imports an old speedrun from another `app.db` as history
  (stop the service first; see its docstring).
- `backend/login/` — `login.py` (username-only, auto-creates the account on first login),
  `logout.py`.
- `backend/model/`
  - `submit_route.py` — `/submit`: accepts the code textarea **or** uploaded files
    (single/multi). Uploaded files are stored in `Submission.source_code` as a JSON
    list `[{name, content}, ...]`; the textarea path stores a plain string.
  - `submission_queue.py` — `/queue` page.
  - `history.py` — `/history` (past speedruns) and `/history/<id>` (final leaderboard and
    all submissions).
  - `submissions.py` — `/submissions`: every submission of the live speedrun, filtered in the
    browser (`submissions.js`); updates only fetch from the oldest unjudged one on.
  - `settings.py` — `/settings`: the user's default language. Its context processor gives
    every submit form the languages (`SUFFIX_MAP`).
  - `problems.py` — `/problems` (search all of Kattis' problems, with what the team solved
    this speedrun; `problems.js` loads the whole list once and does all the filtering, as does
    `shortest_unsolved.js`; what they share is in `problem_list.js`) and `/problems/<shortname>` (statement, samples, the team's submissions and
    a submit form). The list comes from the CSVs in `backend/data/`, so it makes no requests.
  - `submission_result.py` — `/submission/<id>`, which the submit form opens in a dialog
    (`submit.js`; without JavaScript `/submit` redirects to it); follows the
    submission live (`submission_page.js`, `submission_progress` events): verdict, points, test cases and compiler
    output. Verdicts in the tables open it in a dialog (`submission_result.js`, which gets
    `?fragment=1`). Test cases come from `Submission.details`, saved from December 2026 on.
    `details.hints` is the "Debugging hints" tab of the submission's page on Kattis
    (`parse_hints()` in `submit.py`; not in their JSON). The page is public, so the source
    code and the hints, which quote it, are only included for logged-in users.
  - `eventhandler.py` — the worker loop. Picks (`get_top_submission()`) first what Kattis
    already has but wasn't judged (a restart; needs no token), then the hardest of the live
    speedrun. A failing submission backs off so others get through, and becomes `ERROR` with
    a `message` after 3 tries, or at once if no file has a known extension. When Kattis
    itself is down it just waits. Queued submissions to a problem with no points left become
    `ALREADY_SOLVED` without being sent (`/submit` refuses them up front). Doesn't contact Kattis while `next_token_at` is ahead.
  - `compile_check.py` — tests submissions here before they cost a token: compiles them (or
    checks the syntax) with Kattis' versions and flags, and runs them on the statement's
    samples (not for interactive problems). A crash stops them, and so does another output than
    the sample's (`SAMPLE_MISMATCH`; compared like Kattis' default validator, decimals
    leniently). That one is only a warning, since many problems allow several answers. Runs in locked-down Docker
    containers (images: `compilers/setup.sh`, run by `deploy.sh`), one at a time, also while
    there is no token. Fails open: no Docker, no image, a timeout or anything unclear, and
    Kattis decides. A stopped submission has `details.stopped_here` and a "Send to Kattis
    anyway" button, which puts the same submission back in the queue with `details.skip_check`. `details.samples` is how the samples went; a waiting
    submission that has it isn't tested again after a restart. Keep the versions in step
    with https://open.kattis.com/languages. After changing it, replay accepted submissions
    through `run()`: none may be stopped, other than mismatches where several answers are right.
  - `make_submission.py` — `write_submission_files()` materializes a submission to disk
    (uploads keep their filenames so Kattis detects the main file/language; pasted code is
    `solution` + `SUFFIX_MAP`, or the class name for Java), then calls `submit.submit()`.
- `backend/data_emit/queue_data.py` — builds the `queue_data` payload (pending, judged
  with `kattis_url`, leaderboard, token refresh) and emits it over SocketIO. Submission
  times are stored naive-UTC and rendered in `Europe/Stockholm` (DST-aware) by
  `_local_time()` at emit time — don't store local time. The pending list is the 10
  **hardest** unjudged submissions (`order_by(problem_difficulty.desc()).limit(10)`),
  matching the worker's hardest-first judging order; with >10 pending the easy tail is
  intentionally not shown.
  `changed` in the payload are the problems with news since the last one; pages only ask for
  more when it concerns them (every open tab used to, on every update).
  "Recent judged" goes by `Submission.judged_at`, which is set by itself (an event in `models.py`).
- `backend/scraping/get_difficulty.py` — scrapes a problem's difficulty (used as the
  queue priority). Difficulty can be a single value (`"3.4"`) or a range (`"1.7 - 1.9"`);
  it returns `(max, breakpoints)`, or `None` on a bad shortname, which `/submit` rejects with
  "Invalid problem shortname". For a range, the breakpoints (score → difficulty) come from
  the graph on the problem's `/statistics` page and are stored on the submission.
- `backend/scraping/statements.py` — fetches a problem's statement and pictures when somebody
  opens it, cleans the HTML, and keeps it in `instance/statements/` (safe to delete) for a
  week. One slow request at a time, so Kattis doesn't block the address the queue uses;
  never make it crawl. Only for logged-in users. The token login in `.kattisrc` may only submit
  and view submissions: every other page answers "Access denied." with it, so solved
  problems can't be read from the Kattis account.
- `backend/scraping/scrape_lengths.py` — rebuilds `backend/data/kattis_problems_by_length.csv`
  (names, difficulties, statement lengths, sources and authors behind `/problems` and `/shortest-unsolved`), spreading the requests over ssh hosts:
  `python backend/scraping/scrape_lengths.py CACHE_DIR po knuth pobackup`. Re-run it before a
  new speedrun, with an empty cache dir. Takes about half an hour.
- `backend/scraping/export_shortest_solutions.py` — rebuilds
  `backend/data/kattis_shortest_solutions.csv` (the "Shortest solution" view) from
  ccc-bot's database on `po`. Takes seconds; run it after `scrape_lengths.py`.
- `kattis-cli/submit.py` — vendored + customized: `submit(problem, files)` returns
  `(verdict, cpu_time, score, details, kattis_submission_id)` (or an int = seconds until the next
  submission token), instead of acting as a CLI. `on_submitted` gets the Kattis id before
  judging starts, so the link is saved even if the app restarts meanwhile.
- `frontend/static/js/verdicts.js` — on every page: tells you when your submissions are judged
  (`/submissions/mine.json`); localStorage has the ids of those that were waiting.
- `frontend/` — Jinja templates (`base.html` is the shared layout/nav) and static
  CSS/JS. `static/js/submit.js` handles drag-and-drop upload and infers shortname +
  language from filenames. `editor.js` turns its code box into an editor (CodeMirror 5 from a
  CDN; without it the plain textarea stays), and drafts are kept in localStorage per problem.
  `detect_language.js` sets the language from the code, but never once somebody picked one in the
  menu (kept with the draft). After changing its patterns, try it on the submissions in the DB. `static/js/queue_render.js` draws the
  queue/leaderboard: once inline from the data `/queue` is served with (so reloads don't
  flash empty tables), then on every socket update via `queue.js`. `chart.js` draws the points chart.
  The gifs are muted WebM videos in `static/img`: add one to the list in `base.html`, and `gifs.js`
  finds room for it.
  Usernames and messages are user input: go through `escapeHtml()` / `textContent`.

## Gotchas / conventions

- **Never run table-wide `DELETE` / `Model.query.delete()` on `instance/app.db`.** It is a
  live DB that can contain real user data at any time; this has caused data loss. To clean
  up your own test rows, delete by the exact usernames/ids you created, or use a throwaway
  DB for verification.
- `SECRET_KEY` is persisted to `instance/secret_key` (via `load_secret_key`, overridable
  with the `SECRET_KEY` env var) so a reload/restart doesn't invalidate everyone's session
  cookie. Don't go back to a per-start random key.
- Login is **username-only** on purpose — there are no passwords and no `/register`. First
  login with a new username auto-creates the account.
- Scoring follows Kattis (`Submission.points`): an accepted submission is worth the
  difficulty of the highest breakpoint its score reaches, or the plain difficulty when the
  problem has none. A full solve (AC rather than PAC, "already solved") is one that got all
  those points, whatever its score is: maxclique is scored out of 5. Each problem counts once per speedrun, and all its points go to the last
  user whose submission raised the score (`Standings`). Speedruns with
  `shared_points = False` (June 2026) keep the old rule: `(score / 100) * difficulty` of
  every user's own best. `queue_render.js` renders each leaderboard score to one
  decimal (`toFixed(1)`), right-aligned with `tabular-nums` via the `.lb-score` span.
- Editing `.py` files trips the Werkzeug reloader (brief restart); editing templates /
  CSS / JS is hot (no restart). Prefer the hot path for live tweaks — the app runs live.
- A standalone CLI submitter lives at `~/temp/openkattis/submit.py` (outside the repo):
  logs in username-only via `requests.Session`, then multipart-uploads file(s) to
  `/submit`, inferring shortname/language from filenames. Needs the
  `ngrok-skip-browser-warning` header against the ngrok URL.
- `instance/app.db` and `instance/secret_key` are gitignored.
