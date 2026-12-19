import csv
import os

from flask import Blueprint, render_template, request

from backend.models import Submission, current_speedrun
from backend.scoring import Standings

shortest_unsolved = Blueprint('shortest_unsolved', __name__, template_folder='../../frontend/templates')

# CSV of every Kattis problem pre-sorted ascending by statement length.
# Columns: rank, shortname, url, length_chars, words, difficulty, name
_CSV_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_problems_by_length.csv')
# Size of the shortest accepted solution on Kattis. Columns: shortname, bytes, language
_SOLUTIONS_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_shortest_solutions.csv')


SORTS = {'statement': 'Shortest statement', 'solution': 'Shortest solution', 'ratio': 'Points per byte'}


@shortest_unsolved.route('/shortest-unsolved', methods=['GET'])
def show():
    sort = request.args.get('sort')
    if sort not in SORTS:
        sort = 'statement'
    min_difficulty = request.args.get('min', type=float)
    max_difficulty = request.args.get('max', type=float)

    speedrun = current_speedrun()
    best = Standings(speedrun).best
    queued = {shortname for (shortname,) in
              Submission.query.with_entities(Submission.problem_shortname)
              .filter(Submission.speedrun_id == speedrun.id, Submission.judged == False)}
    with open(_SOLUTIONS_PATH, newline='', encoding='utf-8') as f:
        solutions = {row['shortname']: row for row in csv.DictReader(f)}

    problems = []
    with open(_CSV_PATH, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            shortname = row['shortname']
            if shortname in queued:
                continue
            # "3.4", or "1.7 - 1.9" when partial scores are worth less.
            difficulty = float(row['difficulty'].split(' - ')[-1])
            if min_difficulty is not None and difficulty < min_difficulty:
                continue
            if max_difficulty is not None and difficulty > max_difficulty:
                continue
            submission = best.get(shortname)
            points_left = submission.problem_difficulty - submission.points if submission else difficulty
            if points_left < 0.05:
                continue
            solution = solutions.get(shortname)
            problems.append({
                'shortname': shortname,
                'name': row['name'],
                'url': row['url'],
                'length_chars': int(row['length_chars']),
                'difficulty': row['difficulty'],
                'solution_bytes': int(solution['bytes']) if solution else None,
                'solution_language': solution['language'] if solution else None,
                # One solution is 0 bytes long; count it as 1.
                'points_per_byte': points_left / max(int(solution['bytes']), 1) if solution else None,
            })
    # The CSV is already sorted by statement length, which then breaks ties here.
    if sort != 'statement':
        problems = [p for p in problems if p['solution_bytes'] is not None]
    if sort == 'solution':
        problems.sort(key=lambda p: p['solution_bytes'])
    elif sort == 'ratio':
        problems.sort(key=lambda p: p['points_per_byte'], reverse=True)
    return render_template('shortest_unsolved.html', problems=problems[:20], sort=sort, sorts=SORTS,
                           min_difficulty=min_difficulty, max_difficulty=max_difficulty)
