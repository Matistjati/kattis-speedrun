import json

from flask import Blueprint, abort, render_template, request
from flask_login import current_user

from backend.data_emit.queue_data import _local_time, kattis_url, row_result, verdict_name
from backend.model.make_submission import SUFFIX_MAP, uploaded_files
from backend.models import Status, Submission, count_ahead, db
from backend.scoring import epoch_ms, points_of

submission_result = Blueprint('submission_result', __name__, template_folder='../../frontend/templates')


def _source_files(submission):
    """[(name, code)], as submitted."""
    uploaded = uploaded_files(submission)
    if uploaded:
        return [(f.get('name') or 'file', f.get('content', '')) for f in uploaded]
    return [(submission.problem_shortname + SUFFIX_MAP.get(submission.language, '.txt'), submission.source_code)]


@submission_result.route('/submission/<int:submission_id>', methods=['GET'])
def show(submission_id):
    """One submission's result. With ?fragment=1 only the part that goes in the
    dialog of submission_result.js."""
    submission = db.session.get(Submission, submission_id)
    if submission is None:
        abort(404)

    details = json.loads(submission.details) if submission.details else {}
    tests = details.get('tests') or []
    # The page is public, the code is only for participants. Stack traces and
    # compiler output quote it.
    participant = current_user.is_authenticated
    hints = details.get('hints') or {}
    feedback = details.get('feedback')
    if any(section['title'] == 'Compiler output' for case in hints.get('cases', []) for section in case['sections']):
        feedback = None   # it's the same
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
        feedback=feedback if participant else None,
        hints=hints if participant else None,
        has_hints=bool(hints or feedback),
        sent=submission.status != Status.ALREADY_SOLVED,
        kattis_url=kattis_url(submission),
        ahead=count_ahead(submission) if submission.status == Status.WAITING else None,
        token_at=epoch_ms(submission.speedrun.next_token_at) if submission.status == Status.WAITING else None,
        files=_source_files(submission) if participant else None,
    )
