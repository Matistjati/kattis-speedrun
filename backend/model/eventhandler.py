import time
from datetime import datetime

import submit
from sqlalchemy.orm import defer

from backend.models import get_full_solve, get_top_submission, Status, Submission, db, current_speedrun
from backend.model.compile_check import Checker
from backend.model.make_submission import submit_to_kattis
from backend.data_emit.queue_data import emit_update_queue

MAX_FAILURES = 3


class EventHandler:
    """The worker loop: relays one submission at a time to Kattis."""

    def __init__(self, app):
        self.app = app
        self.failures = {}   # submission id -> number of failed tries
        self.retry_at = {}   # submission id -> time.time() of the next try
        self.paused_until = 0
        self.checker = Checker(app)

    def run(self):
        while True:
            try:
                with self.app.app_context():
                    self.judge_next()
            except (Exception, SystemExit) as exc:
                # Nothing may kill the thread.
                print(f"[queue] unexpected error: {exc!r}")
            time.sleep(1)

    def judge_next(self):
        self._skip_solved()
        now = time.time()
        if now < self.paused_until:
            return
        next_token_at = current_speedrun().next_token_at
        submission = get_top_submission(
            skip=[id for id, when in self.retry_at.items() if when > now],
            only_submitted=next_token_at is not None and next_token_at > datetime.utcnow(),
        )
        if submission is None:
            return

        id = submission.id
        if submission.submission_id is None and not self.checker.check(id):
            emit_update_queue()
            return
        print(f"Judging submission {id} for problem {submission.problem_shortname} by user {submission.user_id}")
        submission.status = Status.RUNNING
        db.session.commit()
        emit_update_queue()
        try:
            if not submit_to_kattis(submission):
                self._put_back(id)
        except (submit.KattisUnavailable, submit.ConfigError) as exc:
            # Not this submission's fault: wait a bit, however long it takes.
            print(f"[queue] Kattis unavailable: {exc}")
            self.paused_until = time.time() + 15
            self._put_back(id)
        except submit.StillJudging:
            # Let others through and look again later. Still shown as running.
            db.session.rollback()
            self.retry_at[id] = time.time() + 30
        except (Exception, SystemExit) as exc:
            self.failures[id] = self.failures.get(id, 0) + 1
            print(f"[queue] submission {id} failed, try {self.failures[id]}: {exc!r}")
            if isinstance(exc, submit.UnknownLanguage) or self.failures[id] >= MAX_FAILURES:
                self._give_up(id, str(exc) or repr(exc))
            else:
                self.retry_at[id] = time.time() + 10 * self.failures[id]
                self._put_back(id)
        emit_update_queue()

    def _skip_solved(self):
        """Don't spend tokens on queued submissions that can't add any points."""
        waiting = Submission.query.filter_by(judged=False, submission_id=None).options(defer(Submission.source_code)).all()
        skipped = False
        for submission in waiting:
            solve = get_full_solve(submission.speedrun_id, submission.problem_shortname)
            if solve:
                print(f"[queue] skipping {submission.id}, {submission.problem_shortname} is already solved")
                submission.status = Status.ALREADY_SOLVED
                submission.message = f"Already solved by {solve.user.username}"
                submission.judged = True
                skipped = True
        if skipped:
            db.session.commit()
            emit_update_queue()

    def _put_back(self, id):
        db.session.rollback()
        db.session.get(Submission, id).status = Status.WAITING
        db.session.commit()

    def _give_up(self, id, reason):
        db.session.rollback()
        submission = db.session.get(Submission, id)
        submission.status = Status.ERROR
        submission.message = reason[:250]
        submission.score = 0
        submission.run_time = -1
        submission.judged = True
        db.session.commit()
