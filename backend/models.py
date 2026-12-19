import json
from datetime import datetime
from enum import Enum
import threading
import secrets

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()

class SpeedRun(db.Model):
    """One contest. The newest row is the live one; older rows are history."""
    __tablename__ = 'speedrun'
    id            = db.Column(db.Integer, primary_key=True)
    name          = db.Column(db.String(64), nullable=False)
    # True: a problem's points go to one person, see scoring.py. False for
    # speedruns from before that rule: everyone scores their own best submission.
    shared_points = db.Column(db.Boolean, default=True, nullable=False)
    # Naive UTC, like all times. No start = open since it was created, no end = open
    # until the next speedrun is created.
    starts_at = db.Column(db.DateTime)
    ends_at = db.Column(db.DateTime)
    # When Kattis gives the shared account its next token; past or None = has one.
    next_token_at = db.Column(db.DateTime)

    @property
    def has_started(self):
        return self.starts_at is None or self.starts_at <= datetime.utcnow()

    @property
    def has_ended(self):
        return self.ends_at is not None and self.ends_at <= datetime.utcnow()


class User(UserMixin, db.Model):
    __tablename__ = 'user'
    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(64), unique=True, nullable=False)
    last_login = db.Column(db.DateTime, nullable=True)
    default_language = db.Column(db.String(32))   # preselected for pasted code


class Status(Enum):
    WAITING = "Waiting"
    RUNNING = "Running"
    ERROR = "Error"
    ACCEPTED = "Accepted"
    REJECTED = "Rejected"
    JUDGE_ERROR = "Judge Error"
    COMPILE_ERROR = "Compile Error"
    RUN_TIME_ERROR = "Run Time Error"
    MEMORY_LIMIT_EXCEEDED = "Memory Limit Exceeded"
    OUTPUT_LIMIT_EXCEEDED = "Output Limit Exceeded"
    TIME_LIMIT_EXCEEDED = "Time Limit Exceeded"
    ILLEGAL_FUNCTION = "Illegal Function"
    WRONG_ANSWER = "Wrong Answer"
    # Never sent to Kattis:
    ALREADY_SOLVED = "Already Solved"
    SAMPLE_MISMATCH = "Sample Mismatch"  # see compile_check.py


def get_status_name_from_value(value: str) -> str:
    for status in Status:
        if status.value == value:
            return status.name
    raise ValueError(f"No matching enum member for value: {value}")

class Submission(db.Model):
    __tablename__ = 'submission'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    speedrun_id = db.Column(db.Integer, db.ForeignKey('speedrun.id'), nullable=False)
    language = db.Column(db.String(32), nullable=False)
    time = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    problem_shortname = db.Column(db.String(64), nullable=False)
    submission_id = db.Column(db.Integer)
    message = db.Column(db.String(256))
    problem_difficulty = db.Column(db.Float, nullable=False)
    # JSON [[score, difficulty], ...] when the difficulty depends on the score
    breakpoints = db.Column(db.Text)
    source_code = db.Column(db.Text, nullable=False)
    status = db.Column(db.Enum(Status), default=Status.WAITING, nullable=False)
    run_time = db.Column(db.Float)
    score = db.Column(db.Float)
    # JSON {"tests": [...], "feedback": "...", "hints": {...}} from Kattis, see
    # judgement_details()
    details = db.Column(db.Text)
    judged = db.Column(db.Boolean, default=False, nullable=False)
    # None for those from before December 19, 2026, 16:00
    judged_at = db.Column(db.DateTime)

    user = db.relationship('User', backref='submissions')
    speedrun = db.relationship('SpeedRun', backref='submissions')
    
    @property
    def points(self):
        """Points this is worth on Kattis: the difficulty of the highest
        breakpoint the score reaches, or the plain difficulty without any."""
        if self.status != Status.ACCEPTED:
            return 0
        if not self.breakpoints:
            return self.problem_difficulty
        breakpoints = json.loads(self.breakpoints)
        # The lowest breakpoint is passed by every accepted submission.
        return max(difficulty for score, difficulty in breakpoints
                   if self.score >= score or score == breakpoints[0][0])

    @property
    def points_left(self):
        """What a better submission to the same problem could still add."""
        return self.problem_difficulty - self.points

    @property
    def is_full_solve(self):
        """Got all the points there are, whatever the score is."""
        return self.status == Status.ACCEPTED and self.points_left < 0.05

    def __repr__(self):
        return f'<Submission {self.id} by {self.user_id} for {self.problem_shortname}>'


@db.event.listens_for(Submission, 'before_update')
def _set_judged_at(mapper, connection, submission):
    if db.inspect(submission).attrs.judged.history.has_changes():
        submission.judged_at = datetime.utcnow() if submission.judged else None


def current_speedrun():
    return SpeedRun.query.order_by(SpeedRun.id.desc()).first()


def get_full_solve(speedrun_id, shortname):
    """The submission that took all points of a problem, or None."""
    best = Submission.query.filter_by(
        speedrun_id=speedrun_id, problem_shortname=shortname, status=Status.ACCEPTED, judged=True,
    ).order_by(Submission.score.desc(), Submission.id).first()
    return best if best and best.is_full_solve else None


def count_ahead(submission):
    """How many submissions are sent to Kattis before a waiting one, see get_top_submission()."""
    return Submission.query.filter(
        Submission.judged == False, Submission.speedrun_id == submission.speedrun_id,
        db.or_(Submission.submission_id.is_not(None),
               Submission.problem_difficulty > submission.problem_difficulty,
               db.and_(Submission.problem_difficulty == submission.problem_difficulty, Submission.id < submission.id)),
        Submission.id != submission.id,
    ).count()


def get_top_submission(skip=(), only_submitted=False):
    """The unjudged submission to handle next, leaving out the ids in skip.

    First those Kattis already has (interrupted while judging; they need no
    token), then the live speedrun before older ones, then the hardest.
    only_submitted: nothing but the first kind.
    """
    query = Submission.query.filter(Submission.judged == False, Submission.id.not_in(list(skip)))
    if only_submitted:
        query = query.filter(Submission.submission_id.is_not(None))
    return query.order_by(
        Submission.submission_id.is_(None),
        Submission.speedrun_id.desc(),
        Submission.problem_difficulty.desc(),
        Submission.id,
    ).first()
