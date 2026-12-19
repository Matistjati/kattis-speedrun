"""Rebuild backend/data/kattis_shortest_solutions.csv: the size of the shortest
accepted solution to each problem, as scraped from Kattis by ccc-bot.

    python backend/scraping/export_shortest_solutions.py po

Only reads ccc-bot's database. Covers the problems in kattis_problems_by_length.csv,
so run scrape_lengths.py first when refreshing both.
"""
import csv
import json
import os
import subprocess
import sys

DATA = os.path.join(os.path.dirname(__file__), '..', 'data')

REMOTE = r'''
import json, os, sqlite3
path = os.path.expanduser("~/ccc-bot/db/kattis.db")
db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=20)
result = {}
for name in NAMES:
    # The newest scrape of the problem; older ones stay in the table.
    latest = db.execute("SELECT MAX(timestamp) FROM problem_toplist WHERE shortname = ?", (name,)).fetchone()[0]
    row = db.execute("""SELECT value, language FROM problem_toplist
                        WHERE shortname = ? AND timestamp = ? AND kind = 'shortest'
                        ORDER BY rank LIMIT 1""", (name, latest)).fetchone()
    if row and row[0] is not None:
        result[name] = [int(row[0]), row[1]]
print(json.dumps(result))
'''

host = sys.argv[1]
with open(os.path.join(DATA, 'kattis_problems_by_length.csv'), encoding='utf-8') as f:
    names = [row['shortname'] for row in csv.DictReader(f)]
output = subprocess.run(['ssh', '-o', 'BatchMode=yes', host, 'python3 -'], check=True, text=True,
                        input=f"NAMES = {json.dumps(names)}\n{REMOTE}", stdout=subprocess.PIPE).stdout
solutions = json.loads(output)

with open(os.path.join(DATA, 'kattis_shortest_solutions.csv'), 'w', newline='', encoding='utf-8') as f:
    writer = csv.writer(f, lineterminator='\n')
    writer.writerow(['shortname', 'bytes', 'language'])
    for name in sorted(solutions):
        writer.writerow([name, *solutions[name]])
print(f"wrote {len(solutions)} of {len(names)} problems; missing: {' '.join(sorted(set(names) - set(solutions)))}")
