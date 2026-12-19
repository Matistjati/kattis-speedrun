from backend.models import User, Submission, Status, current_speedrun, db
from backend.extensions import socketio
from sqlalchemy import func, select
from sqlalchemy.orm import aliased, defer, joinedload
from datetime import timezone
from zoneinfo import ZoneInfo

STOCKHOLM = ZoneInfo("Europe/Stockholm")

def _local_time(dt, fmt="%H:%M"):
    """Submission times are stored naive-UTC; render them in Stockholm time."""
    return dt.replace(tzinfo=timezone.utc).astimezone(STOCKHOLM).strftime(fmt)

def kattis_url(submission):
    if not submission.submission_id:
        return None
    return f"https://open.kattis.com/submissions/{submission.submission_id}?tab=submitted-files"

def verdict_name(submission):
    """The verdict to display. Kattis calls a partial score plain "Accepted"."""
    if submission.score is not None and 0 < submission.score < 100:
        return "Partially Accepted"
    return submission.status.value

def get_leaderboard(speedrun):
    """``[(username, score)]``, best first, for one speedrun.

    Everyone submits through one Kattis account, so a problem's points count
    once: they go to the last person whose submission raised its score.
    """
    if not speedrun.shared_points:
        return _best_per_user_leaderboard(speedrun.id)

    submissions = (
        Submission.query
        .filter(Submission.speedrun_id == speedrun.id, Submission.judged == True)
        .options(defer(Submission.source_code), joinedload(Submission.user))
        .order_by(Submission.id)
        .all()
    )
    scores = {submission.user.username: 0 for submission in submissions}
    best = {}
    for submission in submissions:
        if submission.status != Status.ACCEPTED:
            continue
        previous = best.get(submission.problem_shortname)
        if previous is None or submission.score > previous.score:
            best[submission.problem_shortname] = submission
    for submission in best.values():
        scores[submission.user.username] += submission.points
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)

def _best_per_user_leaderboard(speedrun_id):
    """The rule up to June 2026: score/100 * difficulty of everyone's own best."""
    submission_with_ranks = (
        db.session.query(
            Submission.id,
            Submission.user_id,
            Submission.problem_shortname,
            Submission.problem_difficulty,
            Submission.score,
            func.row_number()
            .over(
                partition_by=(Submission.user_id, Submission.problem_shortname),
                order_by=Submission.score.desc()
            )
            .label('rnk')
        )
        .filter(Submission.speedrun_id == speedrun_id)
    ).subquery()

    top_submissions = (
        db.session.query(
            submission_with_ranks.c.user_id,
            ((submission_with_ranks.c.score / 100.0) * submission_with_ranks.c.problem_difficulty).label("weighted_score")
        )
        .filter(submission_with_ranks.c.rnk == 1)
        .subquery()
    )

    user_total_scores = (
        db.session.query(
            top_submissions.c.user_id,
            func.sum(top_submissions.c.weighted_score).label("total_score")
        )
        .group_by(top_submissions.c.user_id)
        .all()
    )

    scores = [(User.query.get(user_id).username, total_score or 0) for user_id, total_score in user_total_scores]
    scores.sort(key=lambda x: x[1], reverse=True)
    return scores

def get_queue_emission_data():
    speedrun = current_speedrun()
    data = {
        "pending": [],
        "judged": []
    }
    # Display (and the worker) process hardest-first, so keep the 10 *hardest*
    # pending submissions — ordering ascending here would drop the hard ones.
    queued_submissions = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==False).order_by(Submission.problem_difficulty.desc()).limit(10).all()

    for submission in queued_submissions:
        sub = {
            "problem_shortname": submission.problem_shortname,
            "language": submission.language,
            "user_name": User.query.get(submission.user_id).username,
            "submitted_at": _local_time(submission.time),
            "problem_difficulty": submission.problem_difficulty,
            "status": submission.status.value,
            "kattis_url": kattis_url(submission),
        }
        data["pending"].append(sub)

    judged_submissions = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==True).order_by(Submission.time.desc()).limit(10).all()
    for submission in judged_submissions:
        sub = {
            "problem_shortname": submission.problem_shortname,
            "language": submission.language,
            "user_name": User.query.get(submission.user_id).username,
            "submitted_at": _local_time(submission.time),
            "problem_difficulty": submission.problem_difficulty,
            "verdict": verdict_name(submission),
            "run_time": submission.run_time,
            "score": submission.score,
            "kattis_url": kattis_url(submission),
        }
        data["judged"].append(sub)

    data["pending"].sort(key=lambda x: x["problem_difficulty"], reverse=True)
    data["token_refresh"] = speedrun.time_till_next_submission_token

    data["user_scores"] = get_leaderboard(speedrun)

    return data

def emit_update_queue():
    socketio.emit('queue_data', get_queue_emission_data())
