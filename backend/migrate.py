import os
import sqlite3
from datetime import datetime


def upgrade_db(path):
    """Add support for several speedruns to a database from before they existed.

    Everything already submitted becomes one speedrun, named after the month it
    started in. Does nothing if the database is already up to date. Returns a
    message saying what was done.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} does not exist; run `flask init_db` first")

    conn = sqlite3.connect(path, isolation_level=None)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(submission)")}
        if 'speedrun_id' in columns:
            return "Database is already up to date."

        backup_path = f"{path}.bak-{datetime.now():%Y%m%d-%H%M%S}"
        backup = sqlite3.connect(backup_path)
        conn.backup(backup)
        backup.close()

        conn.execute("BEGIN IMMEDIATE")
        try:
            first = conn.execute("SELECT MIN(time) FROM submission").fetchone()[0]
            started = datetime.fromisoformat(first) if first else datetime.now()
            name = started.strftime('%B %Y')

            conn.execute("ALTER TABLE speedrun ADD COLUMN name VARCHAR(64) NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE submission ADD COLUMN speedrun_id INTEGER REFERENCES speedrun (id)")
            conn.execute("UPDATE speedrun SET name = ?", (name,))
            moved = conn.execute("UPDATE submission SET speedrun_id = (SELECT MAX(id) FROM speedrun)").rowcount
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return f"Saved {moved} submissions as speedrun '{name}'. Backup: {backup_path}"
    finally:
        conn.close()
