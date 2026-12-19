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


def _samples_tile(samples, checking):
    """(value, explanation, 'success', 'failure' or None) of what running the samples here
    gave, or None for submissions from before that. samples: see compile_check.py."""
    if checking:
        return 'Running…', 'here, before it goes to Kattis', None
    if not samples:
        return None
    anyway = ', sent anyway' if samples.get('anyway') else ''
    if 'of' not in samples:
        return 'Not run', samples.get('not_run', 'sent anyway'), None
    if 'crashed' in samples:
        return '✗ Crashed', f"on sample {samples['crashed']}{anyway}", 'failure'
    passed, of = samples['passed'], samples['of']
    if passed == of:
        return f'✓ {passed} of {of}', 'passed', 'success'
    failed = samples.get('slow', of + 1) - 1 - passed
    slow = f", sample {samples['slow']} was too slow here" if 'slow' in samples else ''
    if not failed:
        return f'{passed} of {of}', f'passed{slow}', None
    return f'✗ {passed} of {of}', f'passed{slow}{anyway}', 'failure'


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
    checking = not details.get('skip_check') and current_app.queue.checker.is_waiting(submission)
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
        checking=checking,
        samples=_samples_tile(details.get('samples'), checking),
        kattis_url=kattis_url(submission),
        ahead=count_ahead(submission) if submission.status == Status.WAITING else None,
        token_at=epoch_ms(submission.speedrun.next_token_at) if submission.status == Status.WAITING else None,
        files=_source_files(submission) if participant else None,
    )


@submission_result.route('/submission/<int:submission_id>/send', methods=['POST'])
@login_required
def send_anyway(submission_id):
    """Puts a submission that our own test stopped back in the queue, to go to Kattis untested.
    Answers the dialog (submission_result.js) with JSON, a plain form with a redirect."""
    dialog = request.accept_mimetypes.best == 'application/json'
    submission = db.session.get(Submission, submission_id)
    details = json.loads(submission.details or '{}') if submission else {}
    url = url_for('submission_result.show', submission_id=submission_id)
    if details.get('skip_check'):   # somebody was faster
        return {'url': url} if dialog else redirect(url)
    if not details.get('stopped_here'):
        abort(404)
    speedrun = current_speedrun()
    solve = get_full_solve(speedrun.id, submission.problem_shortname)
    if submission.speedrun_id != speedrun.id or speedrun.has_ended:
        error = 'This speedrun has ended.'
    elif solve:
        error = f'{submission.problem_shortname} is already solved by {solve.user.username}.'
    else:
        submission.details = json.dumps({'skip_check': True, 'samples': {**details.get('samples', {}), 'anyway': True}})
        submission.status = Status.WAITING
        submission.message = submission.score = submission.run_time = None
        submission.judged = False
        current_app.queue.checker.forget(submission_id)
        db.session.commit()
        emit_update_queue()
        return {'url': url} if dialog else redirect(url)
    if dialog:
        return {'error': error}, 400
    flash(error, 'error')
    return redirect(url)
