import csv
import gzip
import hashlib
import json
import os
import re
from functools import lru_cache

from flask import Blueprint, Response, abort, current_app, render_template, request, send_file
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from backend.data_emit.queue_data import HEAVY, _local_time, row_result, verdict_name
from backend.models import Status, Submission, count_ahead, current_speedrun
from backend.scoring import Standings
from backend.scraping import statements

problems = Blueprint('problems', __name__, template_folder='../../frontend/templates')

# Every Kattis problem. Columns: rank, shortname, url, length_chars, words, difficulty, name,
# source (often a contest), authors (separated by |)
_CSV_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_problems_by_length.csv')
# Size of the shortest accepted solution on Kattis. Columns: shortname, bytes, language
_SOLUTIONS_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_shortest_solutions.csv')


@lru_cache(maxsize=1)
def all_problems():
    """{shortname: problem}. From the CSVs, so it is as new as the last scrape."""
    with open(_SOLUTIONS_PATH, newline='', encoding='utf-8') as f:
        solutions = {row['shortname']: row for row in csv.DictReader(f)}
    with open(_CSV_PATH, newline='', encoding='utf-8') as f:
        return {row['shortname']: {
            'name': row['name'],
            'difficulty': row['difficulty'],
            'length': int(row['length_chars']),
            'solution': solutions.get(row['shortname']),
            'source': row['source'] or None,
            'authors': row['authors'].split('|') if row['authors'] else [],
        } for row in csv.DictReader(f)}


@lru_cache(maxsize=1)
def problem_list():
    """``(gzipped JSON, version)`` of all problems for problems.js, which does the
    searching: [[shortname, name, difficulty, statement length, solution bytes, language,
    source, authors], ...]"""
    rows = [[shortname, p['name'], p['difficulty'], p['length'],
             int(p['solution']['bytes']) if p['solution'] else None,
             p['solution']['language'] if p['solution'] else None,
             p['source'], p['authors']]
            for shortname, p in all_problems().items()]
    data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()
    return gzip.compress(data, 9, mtime=0), hashlib.sha256(data).hexdigest()[:12]


def team_status(speedrun):
    """{shortname: {'state', 'queued', 'user', 'id', 'points', 'of'}} of the problems the team did
    something with. state: solved, partial (some points left), queued or tried."""
    status = {}
    for shortname, judged, verdict in (
            Submission.query.with_entities(Submission.problem_shortname, Submission.judged, Submission.status)
            .filter(Submission.speedrun_id == speedrun.id)):
        if not judged:
            status[shortname] = {'state': 'queued', 'queued': True}
        elif verdict not in (Status.ERROR, Status.ALREADY_SOLVED):
            status.setdefault(shortname, {'state': 'tried'})
    for shortname, submission in Standings(speedrun).best.items():
        status[shortname] = {
            'state': 'solved' if submission.is_full_solve else 'partial',
            'queued': status.get(shortname, {}).get('queued', False),
            'user': submission.user.username,
            'id': submission.id,
            'points': submission.points,
            'of': submission.problem_difficulty,
        }
    return status


def team_warnings(submissions, status, me):
    """What to know before spending time on a problem: [sentence]. Takes the newest
    submission first, as in show_problem(). me: the username of who reads it, or None."""
    warnings = []
    if status and status['state'] == 'solved':
        return [f"Already solved by {'you' if status['user'] == me else status['user']}. Another submission gives no points."]
    waiting = [s for s in submissions if s['waiting']]
    for s in reversed(waiting):
        place = f"#{s['place']} in the queue" if s['place'] else 'being judged right now'
        warnings.append(f"{'You' if s['user'] == me else s['user']} already submitted this, it's {place}.")
    if status and status['state'] == 'partial':
        warnings.append(f"{'You' if status['user'] == me else status['user']} already got {status['points']:.1f} of the {status['of']:.1f} points.")
    failed = {}
    for s in submissions:
        if s['failed'] and s['user'] != me:   # you know about your own
            failed.setdefault(s['user'], s['verdict'])
    if failed:
        warnings.append('Already tried by ' + ', '.join(f'{user} ({verdict})' for user, verdict in failed.items()) + '.')
    return warnings


def _cache():
    return os.path.join(current_app.instance_path, 'statements')


@problems.route('/problems', methods=['GET'])
def show():
    return render_template('problems.html', status=team_status(current_speedrun()), version=problem_list()[1])


@problems.route('/problems/list.json', methods=['GET'])
def list_json():
    data, version = problem_list()
    if 'gzip' in request.headers.get('Accept-Encoding', ''):
        response = Response(data, mimetype='application/json', headers={'Content-Encoding': 'gzip'})
    else:
        response = Response(gzip.decompress(data), mimetype='application/json')
    response.headers['Vary'] = 'Accept-Encoding'
    # The page asks for a certain version, so that one never changes.
    response.headers['Cache-Control'] = \
        'public, max-age=31536000, immutable' if request.args.get('v') == version else 'no-cache'
    return response


@problems.route('/problems/status.json', methods=['GET'])
def status_json():
    return team_status(current_speedrun())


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
            'place': count_ahead(s) + 1 if s.status == Status.WAITING else None,
            'waiting': not s.judged,
            'failed': s.judged and s.status not in (Status.ACCEPTED, Status.ERROR, Status.ALREADY_SOLVED),
        }
        for s in Submission.query
        .filter(Submission.speedrun_id == speedrun.id, Submission.problem_shortname == shortname)
        .options(*HEAVY, joinedload(Submission.user))
        .order_by(Submission.id.desc())
    ]
    status = team_status(speedrun).get(shortname)
    warnings = team_warnings(submissions, status, getattr(current_user, 'username', None))
    if request.args.get('fragment'):
        return render_template('_problem_team.html', submissions=submissions, status=status, warnings=warnings)

    problem = all_problems().get(shortname)
    statement = error = None
    # Only participants: it is Kattis' material, and this keeps crawlers from making
    # us fetch everything.
    if current_user.is_authenticated:
        if request.headers.get('Sec-Purpose', '').startswith('prefetch') and not statements.is_cached(_cache(), shortname):
            # Only hovered over; not worth a request to Kattis.
            abort(503)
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
        submissions=submissions, status=status, warnings=warnings,
        waiting=[difficulty for difficulty, in Submission.query.with_entities(Submission.problem_difficulty)
                 .filter_by(speedrun_id=speedrun.id, judged=False)])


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
