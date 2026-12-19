import json

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from backend.data_emit.queue_data import _local_time, emit_update_queue, kattis_url, row_result, verdict_name
from backend.model.make_submission import SUFFIX_MAP, uploaded_files
from backend.models import Status, Submission, count_ahead, current_speedrun, db, get_full_solve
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
        sent=submission.status != Status.ALREADY_SOLVED and not details.get('stopped_here'),
        stopped_here=details.get('stopped_here'),
        checking=current_app.queue.checker.is_waiting(submission),
        kattis_url=kattis_url(submission),
        ahead=count_ahead(submission) if submission.status == Status.WAITING else None,
        token_at=epoch_ms(submission.speedrun.next_token_at) if submission.status == Status.WAITING else None,
        files=_source_files(submission) if participant else None,
    )


@submission_result.route('/submission/<int:submission_id>/send', methods=['POST'])
@login_required
def send_anyway(submission_id):
    """Queues a copy of a submission that our own test stopped, to go to Kattis untested.
    Answers the dialog (submission_result.js) with JSON, a plain form with a redirect."""
    dialog = request.accept_mimetypes.best == 'application/json'
    old = db.session.get(Submission, submission_id)
    if old is None or not old.details or not json.loads(old.details).get('stopped_here'):
        abort(404)
    speedrun = current_speedrun()
    solve = get_full_solve(speedrun.id, old.problem_shortname)
    if old.speedrun_id != speedrun.id or speedrun.has_ended:
        error = 'This speedrun has ended.'
    elif solve:
        error = f'{old.problem_shortname} is already solved by {solve.user.username}.'
    else:
        new = Submission(
            details=json.dumps({'skip_check': True}),
            **{name: getattr(old, name) for name in ('user_id', 'speedrun_id', 'language', 'problem_shortname',
                                                    'problem_difficulty', 'breakpoints', 'source_code')})
        db.session.add(new)
        db.session.commit()
        emit_update_queue()
        url = url_for('submission_result.show', submission_id=new.id)
        return {'url': url} if dialog else redirect(url)
    if dialog:
        return {'error': error}, 400
    flash(error, 'error')
    return redirect(url_for('submission_result.show', submission_id=old.id))
