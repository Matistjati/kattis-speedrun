from collections import defaultdict
from datetime import timezone

from sqlalchemy import func
from sqlalchemy.orm import defer, joinedload

from backend.models import SpeedRun, Status, Submission


class Standings:
    """The state of a speedrun, from going through its submissions in order.

    scores    [(username, points)], best first
    best      {shortname: the submission with the team's best score}
    total     the team's points, each problem counted once
    timeline  [(time, total, username, shortname, gain)], whenever total changed
    """

    def __init__(self, speedrun):
        self.best = {}
        self.total = 0
        self.timeline = []
        submissions = (
            Submission.query
            .filter(Submission.speedrun_id == speedrun.id, Submission.judged == True)
            .options(defer(Submission.source_code), defer(Submission.details), joinedload(Submission.user))
            .order_by(Submission.id)
            .all()
        )
        self.speedrun = speedrun
        self.starts_at = speedrun.starts_at
        self.first_time = min((s.time for s in submissions), default=None)
        self.last_time = max((s.time for s in submissions), default=None)
        points = _shared_points if speedrun.shared_points else _own_points

        own_best = defaultdict(dict)   # username -> {shortname: submission}
        for submission in submissions:
            name, problem = submission.user.username, submission.problem_shortname
            own = own_best[name]
            if problem not in own or (submission.score or 0) > (own[problem].score or 0):
                own[problem] = submission
            if submission.status != Status.ACCEPTED:
                continue
            previous = self.best.get(problem)
            if previous is None or submission.score > previous.score:
                self.best[problem] = submission
                gain = points(submission) - (points(previous) if previous else 0)
                if gain:
                    self.total += gain
                    self.timeline.append((submission.time, self.total, name, problem, gain))

        scores = dict.fromkeys(own_best, 0)
        if speedrun.shared_points:
            # A problem's points count once, for the last person to raise its score.
            for submission in self.best.values():
                scores[submission.user.username] += points(submission)
        else:
            for name, own in own_best.items():
                scores[name] = sum(points(submission) for submission in own.values())
        self.scores = sorted(scores.items(), key=lambda x: x[1], reverse=True)

    def chart(self, end=None):
        """What chart.js needs. Times are in ms; end is None for "until now"."""
        return {
            'name': self.speedrun.name,
            'previous': _previous(self.speedrun, self.starts_at or self.first_time),
            'start': epoch_ms(self.starts_at or self.first_time),
            'end': epoch_ms(end),
            'events': [[epoch_ms(t), round(total, 2), name, problem, round(gain, 2)]
                       for t, total, name, problem, gain in self.timeline],
        }


_previous_cache = {}   # speedrun id -> (number of judged submissions, chart)


def _previous(speedrun, start):
    """The speedrun before this one, to compare with in the chart: its name and
    [[ms since its start, total], ...], or None."""
    if start is None:
        return None
    # By when they were held; imported ones don't have their ids in that order.
    held = func.coalesce(SpeedRun.starts_at, func.min(Submission.time))
    previous = (SpeedRun.query.join(Submission).filter(SpeedRun.id != speedrun.id)
                .group_by(SpeedRun.id).having(held < start).order_by(held.desc()).first())
    if previous is None:
        return None
    # The chart is sent out all the time, and this hardly ever changes.
    judged = Submission.query.filter_by(speedrun_id=previous.id, judged=True).count()
    cached = _previous_cache.get(previous.id)
    if cached is None or cached[0] != judged:
        standings = Standings(previous)
        start = standings.starts_at or standings.first_time
        cached = _previous_cache[previous.id] = judged, [
            [max(0, int((t - start).total_seconds() * 1000)), round(total, 1)] for t, total, *_ in standings.timeline]
    return {'name': previous.name, 'events': cached[1]} if cached[1] else None


def points_of(submission):
    """What a submission is worth by the rules of its speedrun."""
    return (_shared_points if submission.speedrun.shared_points else _own_points)(submission)


def _shared_points(submission):
    return submission.points


def _own_points(submission):
    """The rule up to June 2026. In January 2026 breakpoints counted, like now."""
    if submission.breakpoints:
        return submission.points
    return (submission.score or 0) / 100 * submission.problem_difficulty


def epoch_ms(dt):
    """Naive UTC, as stored, to what JavaScript uses."""
    return None if dt is None else int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
