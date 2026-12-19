import os
import json
import re

from flask import current_app, render_template, request, redirect, url_for, flash, Blueprint
from flask_login import LoginManager, login_required, current_user

import submit

from backend.model.make_submission import SUFFIX_MAP
from backend.models import db, User, Submission, current_speedrun, get_full_solve
from backend.scraping.get_difficulty import get_difficulty
from backend.data_emit.queue_data import emit_update_queue
from backend.extensions import socketio

submit_bp = Blueprint('submit', __name__, template_folder='../../frontend/templates')
login_manager = LoginManager()
login_manager.init_app(submit_bp)

@submit_bp.route('/submit', methods=['GET', 'POST'])
@login_required
def show():
    if request.method == 'POST':
        # submit.js asks for JSON, to stay on the page.
        wants_json = request.accept_mimetypes.best == 'application/json'

        def refuse(message):
            if wants_json:
                return {'error': message}, 400
            flash(message, 'error')
            problem = request.form.get('shortname', '')
            if request.form.get('from_problem') and re.fullmatch(r'[a-z0-9]+', problem):
                return redirect(url_for('problems.show_problem', shortname=problem))
            return redirect(url_for('submit.show'))

        if not current_speedrun().has_started:
            return refuse("This speedrun hasn't started yet.")
        if current_speedrun().has_ended:
            return refuse('This speedrun has ended.')

        # One spelling per problem, as points are counted per shortname.
        shortname = request.form.get('shortname', '').strip().lower()
        language = request.form.get('language')
        code = request.form.get('code')
        uploaded = [f for f in request.files.getlist('files') if f and f.filename]

        if not shortname or not language:
            return refuse('Shortname and language are required.')

        if not re.fullmatch(r'[a-z0-9]+', shortname):
            return refuse('Invalid problem shortname.')

        solve = get_full_solve(current_speedrun().id, shortname)
        if solve:
            return refuse(f'{shortname} is already solved by {solve.user.username}.')

        # Prefer uploaded files (single or multi); fall back to the code textarea.
        if uploaded:
            files_payload = [
                {
                    'name': os.path.basename(f.filename),
                    'content': f.read().decode('utf-8', errors='replace'),
                }
                for f in uploaded
            ]
            names = [entry['name'] for entry in files_payload]
            if submit.guess_language_of_files(names) is None:
                return refuse(f"Can't tell the language from: {', '.join(names)}")
            language = submit.guess_language_of_files(names)
            source_code = json.dumps(files_payload)
        elif code:
            if language not in SUFFIX_MAP:
                return refuse('Unknown language.')
            source_code = code
        else:
            return refuse('Provide code or upload at least one file.')

        found = get_difficulty(shortname)
        if found is None:
            return refuse('Invalid problem shortname.')
        difficulty, breakpoints = found

        queued = Submission.query.filter_by(
            speedrun_id=current_speedrun().id, problem_shortname=shortname, judged=False).first()

        submission = Submission(
            problem_shortname=shortname,
            language=language,
            source_code=source_code,
            user_id=current_user.id,
            speedrun_id=current_speedrun().id,
            problem_difficulty=difficulty,
            breakpoints=json.dumps(breakpoints) if breakpoints else None
        )

        db.session.add(submission)
        db.session.commit()
        current_app.queue.checker.news.set()

        emit_update_queue()

        notice = None
        if queued:
            if queued.user_id == current_user.id:
                notice = f'You already had {shortname} in the queue. This one is skipped if that gets all the points.'
            else:
                notice = (f'{queued.user.username} also has {shortname} in the queue. '
                          'Yours is skipped if theirs gets all the points.')
        url = url_for('submission_result.show', submission_id=submission.id)
        if wants_json:
            return {'url': url, 'notice': notice}
        if notice:
            flash(notice, 'info')
        return redirect(url)

    return render_template('submit.html')
