"""Import a finished speedrun from another app.db into the live one.

    python3 backend/import_speedrun.py LIVE_DB SOURCE_DB "June 2025" [--start "2025-06-07 11:55"] [--dry-run]

Standard library only. STOP THE SERVICE FIRST: the live speedrun gets a new id,
and a submission arriving in between would land in the wrong speedrun.

- All judged submissions in SOURCE_DB become one past speedrun. Unjudged ones have
  no verdict and are skipped (the worker would send them to Kattis).
- The live speedrun (highest id) is moved up so it stays the highest; the import
  takes its old id. Nothing else that exists is changed.
- Users are matched by exact username, otherwise created. Password hashes and
  tokens are not copied.
- Columns the source lacks become NULL. Old scoring is kept (shared_points = 0), and so
  are the breakpoints that gave the points in January 2026.
- --start, in UTC: when it really started, if there were tests before that. Otherwise
  the first submission counts.
- Refuses a source that overlaps with what is already there, so running it twice
  (or on a copy of the live DB) does nothing.
"""
import json
import os
import re
import sqlite3
import sys
from datetime import datetime


def columns(conn, table):
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def old_breakpoints(status, score, breakpoints_json, earned):
    """What gives the points a submission had in January 2026, as in Submission.breakpoints."""
    if status != 'ACCEPTED' or earned is None:
        return None
    if breakpoints_json:
        return json.dumps(sorted([b['score'], b['difficulty']] for b in json.loads(breakpoints_json)))
    # Everything or nothing, though the score wasn't 100.
    return None if score == 100 else json.dumps([[0, earned]])


def main():
    args = [a for a in sys.argv[1:] if a != '--dry-run']
    dry_run = '--dry-run' in sys.argv
    start = None
    if '--start' in args:
        at = args.index('--start')
        start = f'{datetime.strptime(args[at + 1], "%Y-%m-%d %H:%M")}.000000'
        del args[at:at + 2]
    if len(args) != 3:
        sys.exit(__doc__)
    live_path, source_path, name = args
    for path in (live_path, source_path):
        if not os.path.isfile(path):
            sys.exit(f"no such file: {path}")

    source = sqlite3.connect(f'file:{os.path.abspath(source_path)}?mode=ro', uri=True)
    have = columns(source, 'submission')
    if not have:
        sys.exit("source has no submission table")
    wanted = ['language', 'time', 'problem_shortname', 'submission_id', 'message',
              'problem_difficulty', 'source_code', 'status', 'run_time', 'score']
    select = ', '.join(f's.{c}' if c in have else f'NULL AS {c}' for c in wanted)
    old = ['submission_url', 'breakpoints_json', 'earned_difficulty']
    select += ''.join(f', s.{c}' if c in have else f', NULL AS {c}' for c in old)
    judged = 's.judged = 1' if 'judged' in have else "s.status NOT IN ('WAITING', 'RUNNING')"
    rows = source.execute(
        f'SELECT u.username, {select} FROM submission s JOIN user u ON u.id = s.user_id '
        f'WHERE {judged} ORDER BY s.time, s.id').fetchall()
    links, breakpoints = [], []
    for row in rows:
        row = dict(zip(['username', *wanted, *old], row))
        id = re.search(r'/submissions/(\d+)', row['submission_url'] or '')
        links.append(row['submission_id'] or (int(id.group(1)) if id else None))
        breakpoints.append(old_breakpoints(row['status'], row['score'], row['breakpoints_json'], row['earned_difficulty']))
    rows = [(*row[:1 + wanted.index('submission_id')], link, *row[2 + wanted.index('submission_id'):1 + len(wanted)])
            for row, link in zip(rows, links)]
    total = source.execute('SELECT COUNT(*) FROM submission').fetchone()[0]
    if not rows:
        sys.exit(f"nothing to import: {total} submissions, none judged")

    live = sqlite3.connect(live_path, isolation_level=None, timeout=10)
    if 'speedrun_id' not in columns(live, 'submission'):
        sys.exit("live DB is outdated; run `flask upgrade_db` first")

    live.execute('BEGIN IMMEDIATE')
    try:
        existing = set(live.execute(
            'SELECT u.username, s.time, s.problem_shortname FROM submission s JOIN user u ON u.id = s.user_id'))
        overlap = sum((r[0], r[2], r[3]) in existing for r in rows)
        if overlap:
            raise SystemExit(f'nothing imported: {overlap} of {len(rows)} submissions are already there')
        if live.execute('SELECT 1 FROM speedrun WHERE name = ?', (name,)).fetchone():
            raise SystemExit(f"nothing imported: a speedrun called '{name}' already exists")

        current = live.execute('SELECT MAX(id) FROM speedrun').fetchone()[0]
        if current is None:
            raise SystemExit('live DB has no speedrun')

        if not dry_run:
            backup_path = f'{live_path}.bak-import-{datetime.now():%Y%m%d-%H%M%S}'
            # Through its own connection: this one holds the write lock, which also
            # keeps anyone else from writing between the backup and the import.
            reader = sqlite3.connect(f'file:{os.path.abspath(live_path)}?mode=ro', uri=True)
            backup = sqlite3.connect(backup_path)
            reader.backup(backup)
            backup.close()
            reader.close()
            print(f'backup: {backup_path}')

        new_id = current
        live.execute('UPDATE speedrun SET id = ? WHERE id = ?', (current + 1, current))
        moved = live.execute('UPDATE submission SET speedrun_id = ? WHERE speedrun_id = ?',
                             (current + 1, current)).rowcount

        run = {'id': new_id, 'name': name}
        if 'shared_points' in columns(live, 'speedrun'):
            run['shared_points'] = 0
        if start:
            run['starts_at'] = start
        live.execute(f"INSERT INTO speedrun ({', '.join(run)}) VALUES ({', '.join('?' * len(run))})",
                     list(run.values()))

        users = dict(live.execute('SELECT username, id FROM user'))
        matched, created = [], []
        for username in dict.fromkeys(r[0] for r in rows):
            if username in users:
                matched.append(username)
            else:
                users[username] = live.execute('INSERT INTO user (username) VALUES (?)', (username,)).lastrowid
                created.append(username)

        into = ['user_id', 'speedrun_id', 'judged'] + wanted
        if 'breakpoints' in columns(live, 'submission'):
            into.append('breakpoints')
        elif any(breakpoints):
            raise SystemExit('live DB is outdated; run `flask upgrade_db` first')
        live.executemany(
            f"INSERT INTO submission ({', '.join(into)}) VALUES ({', '.join('?' * len(into))})",
            [[users[r[0]], new_id, 1, *r[1:], b][:len(into)] for r, b in zip(rows, breakpoints)])

        print(f"'{name}' -> id {new_id}: {len(rows)} submissions, {rows[0][2]} to {rows[-1][2]} UTC"
              f" ({total - len(rows)} unjudged skipped)")
        print(f'live speedrun moved from id {current} to {current + 1} with {moved} submissions')
        print(f'matched users: {matched}\ncreated users: {created}')
        if rows and all(r[10] is None for r in rows):
            print('WARNING: the source has no scores, so its leaderboard will be all zeros')
        live.execute('ROLLBACK' if dry_run else 'COMMIT')
        print('dry run, nothing written' if dry_run else 'done')
    except BaseException:
        if live.in_transaction:
            live.execute('ROLLBACK')
        raise


if __name__ == '__main__':
    main()
