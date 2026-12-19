import submit
import os
import json
import re
import tempfile
from datetime import datetime, timedelta

from backend.data_emit.queue_data import emit_update_queue
from backend.extensions import socketio
from backend.models import Submission, db, current_speedrun, get_status_name_from_value

# Languages for pasted code. submit.py tells the language from the suffix.
SUFFIX_MAP = {
    'Python 3': '.py',
    'C++': '.cpp',
    'Rust': '.rs',
    'APL': '.apl',
    'Bash': '.sh',
    'C': '.c',
    'C#': '.cs',
    'Go': '.go',
    'Haskell': '.hs',
    'Java': '.java',
    'JavaScript (Node.js)': '.js',
    'Julia': '.jl',
    'Kotlin': '.kt',
    'Perl': '.pm',
    'PHP': '.php',
    'Ruby': '.rb',
    'Uiua': '.ua',
}
DEFAULT_LANGUAGE = 'Python 3'


def uploaded_files(submission: Submission):
    """The files of an upload, [{"name": ..., "content": ...}, ...], or None if
    the code came from the textarea."""
    try:
        parsed = json.loads(submission.source_code)
    except (ValueError, TypeError):
        return None
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and 'name' in parsed[0]:
        return parsed
    return None


def submission_files(submission: Submission):
    """[(name, contents)] of a submission, which is either an upload (the names are
    kept, so Kattis can tell the main file and the language) or code from the textarea."""
    uploaded = uploaded_files(submission)
    if uploaded:
        return [(os.path.basename(entry.get('name') or 'file'), entry.get('content', '')) for entry in uploaded]

    name = 'solution'
    if submission.language == 'Java':
        # The file has to be called what the public class is.
        match = re.search(r'\bpublic\s+(?:final\s+)?class\s+(\w+)', submission.source_code) \
            or re.search(r'\bclass\s+(\w+)', submission.source_code)
        name = match.group(1) if match else 'Main'
    # Browsers send pasted lines with \r\n, which Bash for one can't read.
    return [(name + SUFFIX_MAP.get(submission.language, '.txt'), submission.source_code.replace('\r\n', '\n'))]


def write_submission_files(submission: Submission):
    """Writes them to disk for Kattis. Returns the paths."""
    directory = tempfile.mkdtemp(prefix='kattis-sub-')
    paths = []
    for name, content in submission_files(submission):
        path = os.path.join(directory, name)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(content)
        paths.append(path)
    return paths


def submit_to_kattis(submission: Submission):
    """Relay a submission and record the verdict. Returns False if there was no
    token; raises like submit.submit() if something went wrong."""
    print(f"about to judge {submission.problem_shortname}")

    def save_kattis_id(kattis_submission_id):
        # Right away, so the link is there during judging and survives a restart.
        submission.submission_id = kattis_submission_id
        db.session.commit()
        emit_update_queue()

    def show_progress(tests):
        socketio.emit('submission_progress', {'id': submission_id, 'tests': tests})

    submission_id = submission.id
    if submission.submission_id:
        # Interrupted while judging; submitting again would cost another token.
        res = submit.judgement(submission.submission_id, on_progress=show_progress)
    else:
        files = write_submission_files(submission)
        res = submit.submit(submission.problem_shortname, files, on_submitted=save_kattis_id, on_progress=show_progress)
    if not isinstance(res, tuple):
        # One extra, as Kattis rounds the number of seconds.
        current_speedrun().next_token_at = datetime.utcnow() + timedelta(seconds=res + 1)
        db.session.commit()
        print(f"next token in {res} seconds")
        return False
    verdict, cpu_time, score, details, _ = res

    if not len(score):
        if verdict == 'Accepted':
            score = 100
        else:
            score = 0
    else:
        score = float(score)

    # cpu_time can be a plain number ("0.05"), a TLE marker ("> 1.00" with a
    # non-breaking space), or empty; pull out the numeric part, else default -1.
    cpu_match = re.search(r'[\d.]+', cpu_time) if isinstance(cpu_time, str) else None
    cpu_time = float(cpu_match.group()) if cpu_match else -1

    submission.status = get_status_name_from_value(verdict)
    submission.run_time = cpu_time
    submission.score = score
    # What we found out ourselves, see compile_check.py, stays.
    samples = json.loads(submission.details or '{}').get('samples')
    details = {**({'samples': samples} if samples else {}), **(details or {})}
    submission.details = json.dumps(details) if details else None
    submission.judged = True
    db.session.add(submission)
    db.session.commit()
    return True

if __name__ == "__main__":
    # Example usage
    example_submission = Submission(
        user_id=1,
        language='Python 3',
        problem_shortname='hello',
        source_code='print("Hello, World!")',
        problem_difficulty=1.0
    )
    submit_to_kattis(example_submission)
