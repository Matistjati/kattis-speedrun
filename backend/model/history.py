from flask import Blueprint, abort, redirect, render_template, url_for
from sqlalchemy import func
from sqlalchemy.orm import defer, joinedload

from backend.data_emit.queue_data import _local_time, row_result, verdict_name
from backend.scoring import Standings
from backend.models import SpeedRun, Submission, current_speedrun, db

history = Blueprint('history', __name__, template_folder='../../frontend/templates')


def _summary(speedrun):
    standings = Standings(speedrun)
    count, users, first, last = (
        db.session.query(
            func.count(Submission.id),
            func.count(func.distinct(Submission.user_id)),
            func.min(Submission.time),
            func.max(Submission.time),
        )
        .filter(Submission.speedrun_id == speedrun.id)
        .one()
    )
    start = speedrun.starts_at or first
    return {
        'id': speedrun.id,
        'name': speedrun.name,
        'submissions': count,
        'participants': users,
        'start': _local_time(start, '%d %b %Y %H:%M') if start else None,
        'end': _local_time(last, '%d %b %Y %H:%M') if last else None,
        'leaderboard': standings.scores,
        'total': standings.total,
        'chart': standings.chart(standings.last_time),
    }


@history.route('/history', methods=['GET'])
def show():
    past = (
        SpeedRun.query
        .filter(SpeedRun.id != current_speedrun().id)
        .outerjoin(Submission)
        .group_by(SpeedRun.id)
        # By when they were held; imported ones don't have their ids in that order.
        .order_by(func.min(Submission.time).desc(), SpeedRun.id.desc())
        .all()
    )
    return render_template('history.html', speedruns=[_summary(s) for s in past])


@history.route('/history/<int:speedrun_id>', methods=['GET'])
def show_speedrun(speedrun_id):
    speedrun = db.session.get(SpeedRun, speedrun_id)
    if speedrun is None:
        abort(404)
    if speedrun.id == current_speedrun().id:
        return redirect(url_for('submission_queue.show'))

    submissions = (
        Submission.query
        .filter(Submission.speedrun_id == speedrun.id)
        .options(defer(Submission.source_code), defer(Submission.details), joinedload(Submission.user))
        .order_by(Submission.time.desc())
        .all()
    )
    rows = [
        {
            'difficulty': s.problem_difficulty,
            'problem': s.problem_shortname,
            'id': s.id,
            'result': row_result(s),
            'user': s.user.username,
            'time': _local_time(s.time, '%d %b %H:%M'),
            'verdict': verdict_name(s),
            'message': s.message,
            'score': s.score,
            'run_time': s.run_time,
        }
        for s in submissions
    ]
    return render_template('history_speedrun.html', speedrun=_summary(speedrun), submissions=rows)
