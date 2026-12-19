from backend.models import Status, User, Submission, current_speedrun
from backend.extensions import socketio
from backend.scoring import Standings, epoch_ms
from datetime import datetime, timezone
from sqlalchemy.orm import defer
from zoneinfo import ZoneInfo

STOCKHOLM = ZoneInfo("Europe/Stockholm")

# Large and not needed for the queue, which is sent out all the time.
HEAVY = [defer(Submission.source_code), defer(Submission.details)]

def _local_time(dt, fmt="%H:%M"):
    """Submission times are stored naive-UTC; render them in Stockholm time."""
    return dt.replace(tzinfo=timezone.utc).astimezone(STOCKHOLM).strftime(fmt)

def kattis_url(submission):
    if not submission.submission_id:
        return None
    return f"https://open.kattis.com/submissions/{submission.submission_id}?tab=submitted-files"

def verdict_name(submission):
    """The verdict to display. Kattis calls a partial score plain "Accepted"."""
    if row_result(submission) == 'partial':
        return "Partially Accepted"
    return submission.status.value

def row_result(submission):
    """'success', 'partial' or 'failure' (how it is coloured), or None if it has no result."""
    if submission.score is None:
        return None
    if submission.score == 0:
        return 'failure'
    if submission.score >= 100:
        return 'success'
    # Some problems are scored out of something else, like 1. Without breakpoints
    # any accepted submission gets everything. Old speedruns didn't store those.
    if submission.speedrun.shared_points and not submission.breakpoints and submission.status == Status.ACCEPTED:
        return 'success'
    return 'partial'

def get_queue_emission_data():
    speedrun = current_speedrun()
    data = {
        "pending": [],
        "judged": []
    }
    # Display (and the worker) process hardest-first, so keep the 10 *hardest*
    # pending submissions — ordering ascending here would drop the hard ones.
    queued_submissions = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==False).options(*HEAVY).order_by(Submission.problem_difficulty.desc()).limit(10).all()

    for submission in queued_submissions:
        sub = {
            "problem_shortname": submission.problem_shortname,
            "language": submission.language,
            "user_name": User.query.get(submission.user_id).username,
            "submitted_at": _local_time(submission.time),
            "problem_difficulty": submission.problem_difficulty,
            "id": submission.id,
            "status": submission.status.value,
            "kattis_url": kattis_url(submission),
        }
        data["pending"].append(sub)

    judged_submissions = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==True).options(*HEAVY).order_by(Submission.time.desc()).limit(10).all()
    for submission in judged_submissions:
        sub = {
            "problem_shortname": submission.problem_shortname,
            "language": submission.language,
            "user_name": User.query.get(submission.user_id).username,
            "submitted_at": _local_time(submission.time),
            "problem_difficulty": submission.problem_difficulty,
            "id": submission.id,
            "result": row_result(submission),
            "verdict": verdict_name(submission),
            "message": submission.message,
            "run_time": submission.run_time,
            "score": submission.score,
            "kattis_url": kattis_url(submission),
        }
        data["judged"].append(sub)

    data["pending"].sort(key=lambda x: x["problem_difficulty"], reverse=True)
    data["now"] = epoch_ms(datetime.utcnow())
    data["next_token_at"] = epoch_ms(speedrun.next_token_at)
    data["starts_at"] = epoch_ms(speedrun.starts_at)
    data["ends_at"] = epoch_ms(speedrun.ends_at)

    standings = Standings(speedrun)
    data["user_scores"] = standings.scores
    data["team_total"] = standings.total
    data["chart"] = standings.chart(speedrun.ends_at if speedrun.has_ended else None)

    return data

def emit_update_queue():
    socketio.emit('queue_data', get_queue_emission_data())
