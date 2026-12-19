import csv
import os
import re
from functools import lru_cache

from flask import Blueprint, abort, current_app, render_template, request, send_file
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from backend.data_emit.queue_data import HEAVY, _local_time, row_result, verdict_name
from backend.model.shortest_unsolved import _CSV_PATH, _SOLUTIONS_PATH
from backend.models import Status, Submission, current_speedrun
from backend.scoring import Standings
from backend.scraping import statements

problems = Blueprint('problems', __name__, template_folder='../../frontend/templates')

PER_PAGE = 50
STATUSES = {'': 'All', 'unsolved': 'Not solved', 'tried': 'Tried, not solved', 'solved': 'Solved'}
# label, key to sort by
SORTS = {
    'name': ('Name', lambda p: p['name'].lower()),
    'difficulty': ('Easiest first', lambda p: (p['max_difficulty'], p['name'].lower())),
    'hardest': ('Hardest first', lambda p: (-p['max_difficulty'], p['name'].lower())),
}


@lru_cache(maxsize=1)
def all_problems():
    """{shortname: problem}. From the CSVs, so it is as new as the last scrape."""
    with open(_SOLUTIONS_PATH, newline='', encoding='utf-8') as f:
        solutions = {row['shortname']: row for row in csv.DictReader(f)}
    with open(_CSV_PATH, newline='', encoding='utf-8') as f:
        return {row['shortname']: {
            'shortname': row['shortname'],
            'name': row['name'],
            'difficulty': row['difficulty'],
            'max_difficulty': float(row['difficulty'].split(' - ')[-1]),
            'solution': solutions.get(row['shortname']),
        } for row in csv.DictReader(f)}


def team_status(speedrun):
    """{shortname: {'state', 'user', 'id', 'points', 'of'}} of the problems the team did
    something with. state: solved, partial (some points left), queued or tried."""
    status = {}
    for shortname, judged, verdict in (
            Submission.query.with_entities(Submission.problem_shortname, Submission.judged, Submission.status)
            .filter(Submission.speedrun_id == speedrun.id)):
        if not judged:
            status[shortname] = {'state': 'queued'}
        elif verdict not in (Status.ERROR, Status.ALREADY_SOLVED):
            status.setdefault(shortname, {'state': 'tried'})
    for shortname, submission in Standings(speedrun).best.items():
        status[shortname] = {
            'state': 'solved' if submission.is_full_solve else 'partial',
            'user': submission.user.username,
            'id': submission.id,
            'points': submission.points,
            'of': submission.problem_difficulty,
        }
    return status


def _cache():
    return os.path.join(current_app.instance_path, 'statements')


@problems.route('/problems', methods=['GET'])
def show():
    search = request.args.get('q', '').strip()
    wanted = request.args.get('status', '')
    sort = request.args.get('sort', 'name')
    if sort not in SORTS:
        sort = 'name'
    low, high = request.args.get('min', type=float), request.args.get('max', type=float)
    status = team_status(current_speedrun())

    found = []
    for p in all_problems().values():
        state = status.get(p['shortname'], {}).get('state')
        if wanted == 'solved' and state != 'solved' or wanted == 'unsolved' and state == 'solved':
            continue
        if wanted == 'tried' and state not in ('tried', 'partial'):
            continue
        if low is not None and p['max_difficulty'] < low or high is not None and p['max_difficulty'] > high:
            continue
        if search and not all(word in f"{p['name']} {p['shortname']}".lower() for word in search.lower().split()):
            continue
        found.append(p)
    found.sort(key=SORTS[sort][1])
    if search:
        # What was typed exactly goes first.
        found.sort(key=lambda p: search.lower() not in (p['shortname'], p['name'].lower()))

    pages = max(1, -(-len(found) // PER_PAGE))
    page = min(max(1, request.args.get('page', 1, type=int)), pages)
    filters = {'q': search or None, 'status': wanted or None, 'sort': sort, 'min': low, 'max': high}
    return render_template(
        'problems.html', problems=found[(page - 1) * PER_PAGE:page * PER_PAGE], count=len(found), page=page, pages=pages,
        status=status, filters=filters, statuses=STATUSES, sorts=SORTS,
        solved=sum(s['state'] == 'solved' for s in status.values()), total=len(all_problems()))


@problems.route('/problems/<shortname>', methods=['GET'])
def show_problem(shortname):
    if not re.fullmatch('[a-z0-9]+', shortname):
        abort(404)
    speedrun = current_speedrun()
    submissions = [
        {
            'id': s.id,
            'user': s.user.username,
            'time': _local_time(s.time),
            'verdict': verdict_name(s),
            'message': s.message,
            'result': row_result(s),
            'score': s.score,
        }
        for s in Submission.query
        .filter(Submission.speedrun_id == speedrun.id, Submission.problem_shortname == shortname)
        .options(*HEAVY, joinedload(Submission.user))
        .order_by(Submission.id.desc())
    ]
    status = team_status(speedrun).get(shortname)
    if request.args.get('fragment'):
        return render_template('_problem_team.html', submissions=submissions, status=status)

    problem = all_problems().get(shortname)
    statement = error = None
    # Only participants: it is Kattis' material, and this keeps crawlers from making
    # us fetch everything.
    if current_user.is_authenticated:
        try:
            statement = statements.get_statement(_cache(), shortname)
        except statements.NotFound:
            abort(404)
        except statements.Unavailable as exc:
            print(f"[statements] {shortname}: {exc}")
            error = True
    elif problem is None:
        abort(404)
    return render_template(
        'problem.html', shortname=shortname, problem=problem, statement=statement, error=error,
        name=(statement or {}).get('title') or (problem or {}).get('name') or shortname,
        difficulty=(statement or {}).get('difficulty') or (problem or {}).get('difficulty'),
        submissions=submissions, status=status)


@problems.route('/problems/<shortname>/file/<path:name>', methods=['GET'])
@login_required
def file(shortname, name):
    """Pictures and downloads, at the same path as on Kattis."""
    if not re.fullmatch('[a-z0-9]+', shortname):
        abort(404)
    try:
        path, mimetype = statements.get_file(_cache(), shortname, name)
    except statements.NotFound:
        abort(404)
    except statements.Unavailable as exc:
        print(f"[statements] {shortname}/{name}: {exc}")
        abort(503)
    response = send_file(path, mimetype=mimetype, as_attachment=not mimetype.startswith('image/'),
                         download_name=os.path.basename(name), max_age=86400)
    # Not our own content: nothing in it may run as if it were.
    response.headers['Content-Security-Policy'] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
