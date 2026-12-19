from flask import Blueprint, render_template, request
from sqlalchemy.orm import joinedload

from backend.data_emit.queue_data import HEAVY, _local_time, row_result, verdict_name
from backend.models import Submission, current_speedrun, db

submissions = Blueprint('submissions', __name__, template_folder='../../frontend/templates')


def _rows(after=0):
    """The live speedrun's submissions from id `after` on, for submissions.js, and all
    without a verdict: an older one can be back in the queue."""
    query = (
        Submission.query
        .filter(Submission.speedrun_id == current_speedrun().id, db.or_(Submission.id >= after, Submission.judged == False))
        .options(*HEAVY, joinedload(Submission.user))
        .order_by(Submission.id)
    )
    return [{
        'id': s.id,
        'problem': s.problem_shortname,
        'user': s.user.username,
        'time': _local_time(s.time, '%d %b %H:%M'),
        'difficulty': s.problem_difficulty,
        'language': s.language,
        'judged': s.judged,
        'verdict': verdict_name(s),
        'result': row_result(s),
        'message': s.message,
        'score': s.score,
        'run_time': s.run_time,
    } for s in query]


@submissions.route('/submissions', methods=['GET'])
def show():
    return render_template('submissions.html', rows=_rows())


@submissions.route('/submissions/list.json', methods=['GET'])
def list_json():
    """?after=ID leaves out the older ones, which the page already has."""
    return _rows(request.args.get('after', 0, type=int))
