import csv
import os

from flask import Blueprint, render_template, request

from backend.models import Submission, Status, current_speedrun

shortest_unsolved = Blueprint('shortest_unsolved', __name__, template_folder='../../frontend/templates')

# CSV of every Kattis problem pre-sorted ascending by statement length.
# Columns: rank, shortname, url, length_chars, words, difficulty, name
_CSV_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_problems_by_length.csv')
# Size of the shortest accepted solution on Kattis. Columns: shortname, bytes, language
_SOLUTIONS_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'kattis_shortest_solutions.csv')


def _excluded_shortnames():
    """Shortnames to hide: problems already Accepted in the live speedrun, plus
    those with a submission still waiting in its queue (unjudged)."""
    rows = (
        Submission.query
        .with_entities(Submission.problem_shortname)
        .filter(Submission.speedrun_id == current_speedrun().id)
        .filter(
            (Submission.status == Status.ACCEPTED) | (Submission.judged == False)
        )
        .distinct()
        .all()
    )
    return {shortname for (shortname,) in rows}


@shortest_unsolved.route('/shortest-unsolved', methods=['GET'])
def show():
    sort = 'solution' if request.args.get('sort') == 'solution' else 'statement'
    excluded = _excluded_shortnames()
    with open(_SOLUTIONS_PATH, newline='', encoding='utf-8') as f:
        solutions = {row['shortname']: row for row in csv.DictReader(f)}

    problems = []
    with open(_CSV_PATH, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['shortname'] in excluded:
                continue
            solution = solutions.get(row['shortname'])
            problems.append({
                'shortname': row['shortname'],
                'name': row['name'],
                'url': row['url'],
                'length_chars': int(row['length_chars']),
                'difficulty': row['difficulty'],
                'solution_bytes': int(solution['bytes']) if solution else None,
                'solution_language': solution['language'] if solution else None,
            })
    # The CSV is already sorted by statement length, which then breaks ties here.
    if sort == 'solution':
        problems = [p for p in problems if p['solution_bytes'] is not None]
        problems.sort(key=lambda p: p['solution_bytes'])
    return render_template('shortest_unsolved.html', problems=problems[:20], sort=sort)
