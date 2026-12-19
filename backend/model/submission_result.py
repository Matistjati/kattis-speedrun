import json

from flask import Blueprint, abort, render_template, request

from backend.data_emit.queue_data import _local_time, kattis_url, row_result, verdict_name
from backend.models import Status, Submission, db
from backend.scoring import points_of

submission_result = Blueprint('submission_result', __name__, template_folder='../../frontend/templates')


@submission_result.route('/submission/<int:submission_id>', methods=['GET'])
def show(submission_id):
    """One submission's result. With ?fragment=1 only the part that goes in the
    dialog of submission_result.js."""
    submission = db.session.get(Submission, submission_id)
    if submission is None:
        abort(404)

    details = json.loads(submission.details) if submission.details else {}
    tests = details.get('tests') or []
    template = '_submission_result.html' if request.args.get('fragment') else 'submission_result.html'
    return render_template(
        template,
        s=submission,
        verdict=verdict_name(submission),
        result=row_result(submission),
        time=_local_time(submission.time, '%d %b %Y %H:%M:%S'),
        points=points_of(submission) if submission.judged else None,
        tests=tests,
        passed=sum(test == 'Accepted' for test in tests),
        feedback=details.get('feedback'),
        sent=submission.status != Status.ALREADY_SOLVED,
        kattis_url=kattis_url(submission),
    )
