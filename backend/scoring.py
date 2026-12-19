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

    def chart(self, end=None, earlier=True):
        """What chart.js needs. Times are in ms; end is None for "until now".
        earlier: with the speedruns before it, which a page only needs once."""
        chart = {
            'name': self.speedrun.name,
            'start': epoch_ms(self.starts_at or self.first_time),
            'end': epoch_ms(end),
            'events': [[epoch_ms(t), round(total, 2), name, problem, round(gain, 2)]
                       for t, total, name, problem, gain in self.timeline],
        }
        if earlier:
            chart['earlier'] = _earlier(self.speedrun, self.starts_at or self.first_time)
        return chart


MAX_EARLIER = 3       # as many colours as chart.js has
_earlier_cache = {}   # speedrun id -> (number of judged submissions, events)


def _earlier(speedrun, start):
    """The speedruns before this one, to compare with in the chart, latest first: [{name,
    color, events: [[ms since its start, total], ...]}]."""
    if start is None:
        return []
    # By when they were held; imported ones don't have their ids in that order.
    held = func.coalesce(SpeedRun.starts_at, func.min(Submission.time))
    earlier = (SpeedRun.query.join(Submission).filter(SpeedRun.id != speedrun.id)
               .group_by(SpeedRun.id).having(held < start).order_by(held).all())
    charts = []
    for number, run in enumerate(earlier):
        if number < len(earlier) - MAX_EARLIER:
            continue
        judged = Submission.query.filter_by(speedrun_id=run.id, judged=True).count()
        cached = _earlier_cache.get(run.id)
        if cached is None or cached[0] != judged:
            standings = Standings(run)
            began = standings.starts_at or standings.first_time
            cached = _earlier_cache[run.id] = judged, [
                [max(0, int((t - began).total_seconds() * 1000)), round(total, 1)] for t, total, *_ in standings.timeline]
        # The same colour on every page.
        charts.append({'name': run.name, 'color': number % MAX_EARLIER, 'events': cached[1]})
    return charts[::-1]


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
