from backend.models import User, Submission, current_speedrun
from backend.extensions import socketio
from backend.scoring import Standings, epoch_ms
from collections import Counter
from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.orm import defer
import threading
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
    # The score says little by itself: maxclique is scored out of 5, others out of 1.
    # Most old speedruns didn't store what it takes to get everything.
    if submission.is_full_solve if submission.speedrun.shared_points or submission.breakpoints else submission.score >= 100:
        return 'success'
    return 'partial'

def get_queue_emission_data(earlier=False):
    """earlier: with the earlier speedruns in the chart. Only for the page itself; they
    don't change, and this is sent out all the time."""
    speedrun = current_speedrun()
    data = {
        "pending": [],
        "judged": []
    }
    # Display (and the worker) process hardest-first, so keep the 10 *hardest*
    # pending submissions — ordering ascending here would drop the hard ones.
    waiting = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==False)
    data["queued"] = waiting.count()
    # For how long another one would wait, see waitText()
    data["waiting"] = [difficulty for difficulty, in waiting.with_entities(Submission.problem_difficulty)]
    queued_submissions = waiting.options(*HEAVY).order_by(Submission.problem_difficulty.desc()).limit(10).all()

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

    judged_submissions = Submission.query.filter(Submission.speedrun_id==speedrun.id, Submission.judged==True).options(*HEAVY).order_by(
        func.coalesce(Submission.judged_at, Submission.time).desc(), Submission.id.desc()).limit(10).all()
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
    data["user_solves"] = Counter(s.user.username for s in standings.best.values() if s.is_full_solve)
    data["chart"] = standings.chart(speedrun.ends_at if speedrun.has_ended else None, earlier)

    return data

_emitting = threading.Lock()
_last_sent = None   # (speedrun id, what _problem_states() gave)

def _problem_states(speedrun):
    """{shortname: everything the pages show about the team's submissions to it}"""
    rows = (Submission.query
            .with_entities(Submission.id, Submission.problem_shortname, Submission.judged, Submission.status,
                           Submission.score, Submission.submission_id, Submission.problem_difficulty)
            .filter(Submission.speedrun_id == speedrun.id).order_by(Submission.id).all())
    # In the order of get_top_submission()
    waiting = sorted((s for s in rows if not s.judged), key=lambda s: (s.submission_id is None, -s.problem_difficulty, s.id))
    place = {s.id: number for number, s in enumerate(waiting)}
    states = {}
    for s in rows:
        states.setdefault(s.problem_shortname, []).append((s.id, s.status, s.score, s.submission_id, place.get(s.id)))
    return states

def emit_update_queue():
    """Tells everyone. `changed` are the problems for which something is different since the
    last time, so that a page doesn't have to ask for news when there are none. Without it
    (the first time) anything can be."""
    global _last_sent
    with _emitting:
        speedrun = current_speedrun()
        states = _problem_states(speedrun)
        data = get_queue_emission_data()
        if _last_sent and _last_sent[0] == speedrun.id:
            before = _last_sent[1]
            data['changed'] = [name for name in states.keys() | before.keys() if states.get(name) != before.get(name)]
        _last_sent = speedrun.id, states
        socketio.emit('queue_data', data)
