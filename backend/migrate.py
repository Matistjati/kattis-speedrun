import os
import sqlite3
from datetime import datetime


def _columns(conn, table):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_speedruns(conn):
    """Everything submitted so far becomes one speedrun, named after the month it
    started in."""
    first = conn.execute("SELECT MIN(time) FROM submission").fetchone()[0]
    started = datetime.fromisoformat(first) if first else datetime.now()
    name = started.strftime('%B %Y')
    conn.execute("ALTER TABLE speedrun ADD COLUMN name VARCHAR(64) NOT NULL DEFAULT ''")
    conn.execute("ALTER TABLE submission ADD COLUMN speedrun_id INTEGER REFERENCES speedrun (id)")
    conn.execute("UPDATE speedrun SET name = ?", (name,))
    moved = conn.execute("UPDATE submission SET speedrun_id = (SELECT MAX(id) FROM speedrun)").rowcount
    return f"Saved {moved} submissions as speedrun '{name}'."


def _add_shared_points(conn, live_run):
    """Speedruns so far keep the scoring they were held with, except a live one."""
    conn.execute("ALTER TABLE submission ADD COLUMN breakpoints TEXT")
    conn.execute("ALTER TABLE speedrun ADD COLUMN shared_points BOOLEAN NOT NULL DEFAULT 0")
    if live_run:
        conn.execute("UPDATE speedrun SET shared_points = 1 WHERE id = (SELECT MAX(id) FROM speedrun)")
    return "Added Kattis breakpoints and shared points."


def _add_times(conn):
    conn.execute("ALTER TABLE speedrun ADD COLUMN ends_at DATETIME")
    conn.execute("ALTER TABLE speedrun ADD COLUMN next_token_at DATETIME")
    # Replaced by next_token_at
    conn.execute("ALTER TABLE speedrun DROP COLUMN time_till_next_submission_token")
    return "Added end times and token times."


def _add_start(conn):
    conn.execute("ALTER TABLE speedrun ADD COLUMN starts_at DATETIME")
    return "Added start times."


def _add_details(conn):
    conn.execute("ALTER TABLE submission ADD COLUMN details TEXT")
    return "Added test case results."


def _add_settings(conn):
    conn.execute('ALTER TABLE "user" ADD COLUMN default_language VARCHAR(32)')
    return "Added user settings."


def _drop_pins(conn):
    """PINs were tried for an hour in December 2026."""
    conn.execute('ALTER TABLE "user" DROP COLUMN pin_hash')
    return "Dropped PINs."


def _add_judged_at(conn):
    conn.execute("ALTER TABLE submission ADD COLUMN judged_at DATETIME")
    return "Added when submissions were judged."


def upgrade_db(path):
    """Bring a database up to the current schema, in one transaction and after
    backing it up. Does nothing if it already is. Returns a message."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} does not exist; run `flask init_db` first")

    conn = sqlite3.connect(path, isolation_level=None)
    try:
        columns = _columns(conn, 'submission')
        single_run = 'speedrun_id' not in columns
        has_times = 'ends_at' in _columns(conn, 'speedrun')
        has_start = 'starts_at' in _columns(conn, 'speedrun')
        has_settings = 'default_language' in _columns(conn, 'user')
        has_pins = 'pin_hash' in _columns(conn, 'user')
        if not single_run and {'breakpoints', 'details', 'judged_at'} <= columns and has_times and has_start \
                and has_settings and not has_pins:
            return "Database is already up to date."

        backup_path = f"{path}.bak-{datetime.now():%Y%m%d-%H%M%S}"
        backup = sqlite3.connect(backup_path)
        conn.backup(backup)
        backup.close()

        conn.execute("BEGIN IMMEDIATE")
        try:
            done = []
            if single_run:
                done.append(_add_speedruns(conn))
            if 'breakpoints' not in columns:
                done.append(_add_shared_points(conn, live_run=not single_run))
            if not has_times:
                done.append(_add_times(conn))
            if not has_start:
                done.append(_add_start(conn))
            if 'details' not in columns:
                done.append(_add_details(conn))
            if 'judged_at' not in columns:
                done.append(_add_judged_at(conn))
            if not has_settings:
                done.append(_add_settings(conn))
            if has_pins:
                done.append(_drop_pins(conn))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return f"{' '.join(done)} Backup: {backup_path}"
    finally:
        conn.close()
