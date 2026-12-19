"""Rebuild backend/data/kattis_problems_by_length.csv from open.kattis.com.

    python backend/scraping/scrape_lengths.py CACHE_DIR po knuth pobackup

The requests are split evenly over the given ssh hosts (which only need a bare
python3; nothing is written there). Each host fetches one page at a time, with a
pause in between. Pages are cached in CACHE_DIR, so an interrupted run can simply
be started again; use an empty directory for fresh data.

The CSV also has each problem's source and authors (separated by |).

Length = the statement's text without the sample tables, whitespace collapsed.
"""
import base64
import csv
import json
import os
import re
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from bs4 import BeautifulSoup

CSV_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_problems_by_length.csv')
BASE = 'https://open.kattis.com'

# Runs on the remote hosts, so standard library only. Prints one JSON line per page.
WORKER = r'''
import base64, http.client, json, sys, time, zlib
conn, failures = None, 0
for path in PATHS:
    for attempt in range(5):
        wait = 5 * 2 ** attempt
        try:
            if conn is None:
                conn = http.client.HTTPSConnection("open.kattis.com", timeout=30)
            conn.request("GET", path, headers={"User-Agent": "statement-length-script/1.0"})
            r = conn.getresponse()
            body, status = r.read(), r.status
            if r.getheader("Connection", "").lower() == "close":
                conn.close(); conn = None
            if status in (200, 404):
                print(json.dumps([path, status, base64.b64encode(zlib.compress(body)).decode()]), flush=True)
                failures = 0
                break
            if (r.getheader("Retry-After") or "").isdigit():
                wait = max(wait, int(r.getheader("Retry-After")))
            print(path, "HTTP", status, "- waiting", wait, file=sys.stderr, flush=True)
        except (OSError, http.client.HTTPException) as exc:
            conn = None
            print(path, repr(exc), "- waiting", wait, file=sys.stderr, flush=True)
        time.sleep(wait)
    else:
        failures += 1
        if failures == 3:
            sys.exit("giving up: too many failures in a row")
    time.sleep(0.25)
'''


def cache_path(cache, path):
    return os.path.join(cache, re.sub(r'[^A-Za-z0-9._-]', '_', path))


def fetch_on_host(host, paths, cache):
    program = f"PATHS = {json.dumps(paths)}\n{WORKER}"
    proc = subprocess.Popen(['ssh', '-o', 'BatchMode=yes', '-o', 'ServerAliveInterval=15', host, 'python3 -'],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    proc.stdin.write(program)
    proc.stdin.close()
    for n, line in enumerate(proc.stdout, 1):
        path, status, body = json.loads(line)
        target = cache_path(cache, path)
        with open(target + '.tmp', 'wb') as f:
            f.write(zlib.decompress(base64.b64decode(body)) if status == 200 else b'')
        os.replace(target + '.tmp', target)
        if n % 200 == 0:
            print(f"[{host}] {n}/{len(paths)}", flush=True)
    if proc.wait() != 0:
        print(f"[{host}] stopped early (exit {proc.returncode})", flush=True)


def fetch(paths, hosts, cache):
    todo = [p for p in paths if not os.path.exists(cache_path(cache, p))]
    print(f"fetching {len(todo)} pages ({len(paths) - len(todo)} cached)", flush=True)
    with ThreadPoolExecutor(len(hosts)) as pool:
        list(pool.map(lambda i: fetch_on_host(hosts[i], todo[i::len(hosts)], cache), range(len(hosts))))
    missing = [p for p in paths if not os.path.exists(cache_path(cache, p))]
    if missing:
        sys.exit(f"{len(missing)} pages missing, e.g. {missing[:5]}; run again to retry them")


def read(cache, path):
    with open(cache_path(cache, path), encoding='utf-8') as f:
        return f.read()


def list_problems(html):
    """``{shortname: (name, difficulty)}`` from one page of the problem list."""
    problems = {}
    for row in BeautifulSoup(html, 'lxml').select('tbody tr'):
        link = row.select_one('a[href^="/problems/"]')
        difficulty = row.select_one('.difficulty_number')
        if link and difficulty:
            problems[link['href'].split('/')[2]] = (
                ' '.join(link.get_text().split()), ' '.join(difficulty.get_text().split()))
    return problems


def measure(html):
    """``(characters, words)`` of a problem page, or None without a statement."""
    body = BeautifulSoup(html, 'lxml').select_one('div.problembody')
    if body is None:
        return None
    for sample in body.select('table.sample'):
        sample.decompose()
    words = body.get_text(' ').split()
    return len(' '.join(words)), len(words)


def origin(html):
    """``(source, [author, ...])`` of a problem page. The source is most often a contest."""
    card = BeautifulSoup(html, 'lxml').select_one('.metadata-license-card')
    names = [[' '.join(link.get_text().split()) for link in card.select(f'a[href^="/problem-{kind}/"]')] if card else []
             for kind in ('sources', 'authors')]
    return names[0][0] if names[0] else '', names[1]


def read_problem(args):
    html = read(*args)
    return measure(html), origin(html)


def main():
    cache, hosts = sys.argv[1], sys.argv[2:]
    os.makedirs(cache, exist_ok=True)

    # Read the list in batches until a page comes back empty.
    problems, page, done = {}, 0, False
    while not done:
        batch = [f'/problems?page={p}' for p in range(page, page + 30)]
        fetch(batch, hosts, cache)
        for path in batch:
            found = list_problems(read(cache, path))
            problems.update(found)
            done = done or not found
        page += 30
    print(f"{len(problems)} problems listed", flush=True)

    names = sorted(problems)
    paths = [f'/problems/{name}' for name in names]
    fetch(paths, hosts, cache)
    with ProcessPoolExecutor() as pool:
        sizes, origins = zip(*pool.map(read_problem, [(cache, p) for p in paths], chunksize=50))
    origins = dict(zip(names, origins))

    skipped = [name for name, size in zip(names, sizes) if not size or not size[0]]
    if skipped:
        print(f"skipped {len(skipped)} without a statement: {' '.join(skipped)}")
    rows = sorted((size[0], name, size[1]) for name, size in zip(names, sizes) if size and size[0])
    with open(CSV_PATH, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['rank', 'shortname', 'url', 'length_chars', 'words', 'difficulty', 'name', 'source', 'authors'])
        for rank, (chars, name, words) in enumerate(rows, 1):
            title, difficulty = problems[name]
            source, authors = origins[name]
            writer.writerow([rank, name, f'{BASE}/problems/{name}', chars, words, difficulty, title, source, '|'.join(authors)])
    print(f"wrote {len(rows)} problems")


if __name__ == '__main__':
    main()
