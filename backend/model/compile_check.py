"""Tries submissions here before they go to Kattis, so that a typo doesn't cost a
submission token: compiles them, and runs Python on the samples of the problem.

Compilers and flags are those of https://open.kattis.com/languages, in the containers
of compilers/setup.sh. Only a clear error stops a submission. Whenever the test itself
doesn't work (no Docker or image, too slow, out of memory) Kattis gets to decide.
"""
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid

from lxml.html import fromstring

import submit
from backend.data_emit.queue_data import emit_update_queue
from backend.model.make_submission import submission_files
from backend.models import Status, Submission, db
from backend.scraping import statements

TIMEOUT = 45         # seconds for everything, in the container
SAMPLE_TIMEOUT = 5   # per sample

# What the scripts below exit with. Anything else says nothing about the program.
COMPILE_ERROR = 3
CRASHED = 4

# Python has no compiler of its own on that page, but Kattis does check the syntax.
PYTHON_SYNTAX = r'''
import sys, traceback
for name in sys.argv[1:]:
    try:
        compile(open(name, "rb").read(), name, "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as err:
        print("".join(traceback.format_exception_only(type(err), err)))
        sys.exit(1)
'''

_CPP = ('-g -O2 -o /tmp/out -std=gnu++23 -static -lrt -Wl,-u,_IO_wfile_doallocate '
        '-Wl,--whole-archive -lpthread -Wl,--no-whole-archive')

# language: (image, exit code for an error in the program, file endings, command).
# "$@" is the files, $1 the main one. /src is read-only, /tmp is not.
COMPILERS = {
    'Python 3': ('pypy:3.11-slim', 1, '.py .py3', 'pypy3 -c "$PYTHON_SYNTAX" "$@"'),
    'C++': ('gcc:15.2.0', 1, '.cpp .cc .C .cxx .c++', f'g++ {_CPP} "$@"'),
    'C': ('gcc:15.2.0', 1, '.c', 'gcc -g -O2 -o /tmp/out -std=gnu23 -static "$@" -lm'),
    'Rust': ('rust:1.96.1-slim', 1, '.rs',
             'rustc -C opt-level=3 -C target-cpu=native --crate-type bin --edition 2021 "$1" -o /tmp/out'),
    'Java': ('eclipse-temurin:25-jdk', 1, '.java',
             'javac -J-Xmx700m -encoding UTF-8 -sourcepath /src -cp "/src/*" -d /tmp "$@"'),
    'Kotlin': ('speedrun-kotlin', 1, '.kt', 'kotlinc -J-Xmx700m -d /tmp/out "$@"'),
    'C#': ('speedrun-csharp', 1, '.cs',
           'cp -r /project /tmp/ && cp "$@" /tmp/project/ && cd /tmp/project && dotnet build --no-restore -v quiet --configuration Release'),
    'Go': ('speedrun-go', 1, '.go', 'go build -o /tmp/out "$@"'),
    'Haskell': ('haskell:9.10-slim-bookworm', 1, '.hs',
                'ghc -v0 -O2 -ferror-spans -threaded -rtsopts -outputdir /tmp/o -o /tmp/out "$@"'),
    'JavaScript (Node.js)': ('node:24-alpine', 1, '.js', 'node -c "$@"'),
    'Ruby': ('ruby:4.0-slim', 1, '.rb', 'for f in "$@"; do ruby -c "$f" || exit; done'),
    'Perl': ('perl:5.40-slim', 255, '.pl .pm', 'perl -c "$1"'),
    'PHP': ('php:8.5.4-cli-alpine', 255, '.php',
            'for f in "$@"; do php -n -d display_errors=stderr -d html_errors=0 -l "$f" || exit; done'),
    'Bash': ('bash:5.3', 2, '.sh', 'bash -n "$@"'),
}

# The test's fault, or possibly: Kattis may have the header or module.
NOT_SURE = re.compile(
    r"Killed signal|No space left on device|Cannot allocate memory|OutOfMemoryError|internal compiler error|"
    r"Read-only file system|No such file or directory|Could not find module|Can't locate \S+ in @INC")

# $1 is the exit code for an error, $2 the command, then come the files.
SCRIPT = r'''
error=$1; command=$2; shift 2
ulimit -s unlimited 2>/dev/null
(eval "$command") > /tmp/output 2>&1
code=$?
if [ $code != 0 ]; then
    head -c 20000 /tmp/output
    [ $code = "$error" ] && exit 3
    exit 9
fi
for input in /samples/*; do
    [ -f "$input" ] || break
    timeout -s KILL $SAMPLE_TIMEOUT pypy3 "$1" < "$input" 2> /tmp/output > /dev/null
    code=$?
    # Too slow or too large; that's for Kattis.
    [ $code = 137 ] && exit 0
    if [ $code != 0 ]; then
        echo "$(basename "$input") $code"
        tail -c 20000 /tmp/output
        exit 4
    fi
done
exit 0
'''


def samples_of(html):
    """The sample inputs of a statement, [] for interactive problems."""
    if not html or re.search('interacti(ve|on)', html, re.I):
        return []
    samples = []
    for table in fromstring(f'<div>{html}</div>').xpath('//table[contains(concat(" ", @class, " "), " sample ")]'):
        titles = [th.text_content().strip() for th in table.xpath('.//th')]
        cells = table.xpath('.//td')
        if len(titles) != 2 or not titles[0].startswith('Sample Input') or len(cells) != 2:
            return []
        # A line break right after <pre> isn't part of the text. No <pre>: no input.
        samples.append(''.join(re.sub(r'^\r?\n', '', pre.text_content()) for pre in cells[0].xpath('.//pre')))
    return samples


def run(language, files, samples=()):
    """Returns (COMPILE_ERROR, compiler output), (CRASHED, (sample number, exit code,
    error output)), or None when nothing is wrong or nothing can be said."""
    if language not in COMPILERS:
        return None
    if language != 'Python 3':
        samples = ()
    image, error, endings, command = COMPILERS[language]
    names = [name for name, _ in files if os.path.splitext(name)[1] in endings.split()]
    if not names:
        return None
    main = os.path.basename(submit.guess_mainfile(language, names)) if len(names) > 1 else names[0]
    names.sort(key=lambda name: name != main)

    container = f'speedrun-check-{uuid.uuid4().hex}'
    with tempfile.TemporaryDirectory(prefix='speedrun-check-') as root:
        os.chmod(root, 0o755)   # the container has another user
        for directory, contents in (('src', files), ('samples', [(f'{i:03}', text) for i, text in enumerate(samples, 1)])):
            os.mkdir(os.path.join(root, directory), 0o755)
            for name, text in contents:
                path = os.path.join(root, directory, name)
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(text)
                os.chmod(path, 0o644)
        try:
            done = subprocess.run([
                'docker', 'run', '--rm', '--pull', 'never', '--name', container,
                # It is other people's code: no network, nothing to write to but a
                # RAM disk, no privileges, and not much of the machine.
                '--network', 'none', '--read-only', '--tmpfs', '/tmp:exec,mode=1777,size=400m',
                '--user', '65534:65534', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                '--memory', '1g', '--memory-swap', '1g', '--cpus', '1', '--pids-limit', '256',
                '--log-driver', 'none',
                '-v', f'{root}/src:/src:ro', '-v', f'{root}/samples:/samples:ro', '-w', '/src',
                '-e', 'HOME=/tmp', '-e', f'PYTHON_SYNTAX={PYTHON_SYNTAX}', '-e', f'SAMPLE_TIMEOUT={SAMPLE_TIMEOUT}',
                '--entrypoint', 'timeout', image, '-s', 'KILL', str(TIMEOUT),
                'sh', '-c', SCRIPT, 'sh', str(error), command, *(f'/src/{name}' for name in names),
            ], stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT + 15)
        except subprocess.TimeoutExpired:
            subprocess.run(['docker', 'kill', container], capture_output=True, timeout=15)
            print(f'[check] {language}: the container hung')
            return None
    output = done.stdout.decode('utf-8', 'replace').strip()
    if done.returncode == COMPILE_ERROR and not NOT_SURE.search(output):
        return COMPILE_ERROR, output
    if done.returncode == CRASHED:
        first, _, output = output.partition('\n')
        number, code = first.split()
        return CRASHED, (int(number), int(code), output.strip())
    if done.returncode:
        print(f'[check] {language}: no answer, exit {done.returncode}: {(output or done.stderr.decode("utf-8", "replace"))[-300:]!r}')
    return None


class Checker:
    """Tests what is in the queue as soon as it comes, also while there is no token."""

    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()   # one at a time
        self.passed = {}               # submission id -> whether Kattis may have it

    def loop(self):
        while True:
            try:
                with self.app.app_context():
                    next = Submission.query.filter(
                        Submission.judged == False, Submission.submission_id.is_(None),
                        Submission.id.not_in(list(self.passed)),
                    ).order_by(Submission.speedrun_id.desc(), Submission.problem_difficulty.desc(), Submission.id).first()
                    if next is not None:
                        self.check(next.id)
                        emit_update_queue()
            except (Exception, SystemExit) as exc:
                # Nothing may kill the thread.
                print(f'[check] unexpected error: {exc!r}')
            time.sleep(0.5)

    def check(self, id):
        """Whether to send it. If not, it has got its verdict."""
        with self.lock:
            if id not in self.passed:
                try:
                    self.passed[id] = self._check(id)
                except Exception as exc:
                    db.session.rollback()
                    print(f'[check] testing {id} failed: {exc!r}')
                    self.passed[id] = True
            return self.passed[id]

    def is_waiting(self, submission):
        return submission.status == Status.WAITING and submission.language in COMPILERS and submission.id not in self.passed

    def _check(self, id):
        submission = db.session.get(Submission, id)
        language, files = submission.language, submission_files(submission)
        shortname, details = submission.problem_shortname, submission.details
        db.session.commit()   # nothing open in the DB during the test
        if details and json.loads(details).get('skip_check'):
            return True
        samples = []
        if language == 'Python 3':
            try:
                samples = samples_of(statements.get_statement(os.path.join(self.app.instance_path, 'statements'), shortname)['html'])
            except (statements.NotFound, statements.Unavailable) as exc:
                print(f'[check] no samples for {shortname}: {exc}')
        start = time.time()
        result = run(language, files, samples)
        print(f'[check] {id} ({language}, {len(samples)} samples) took {time.time() - start:.1f} s: {result[0] if result else "fine"}')
        if result is None:
            return True

        submission = db.session.get(Submission, id)
        if submission.judged:   # meanwhile, as already solved
            return False
        kind, output = result
        if kind == COMPILE_ERROR:
            submission.status = Status.COMPILE_ERROR
            submission.message = "Didn't compile here, so it wasn't sent to Kattis."
            case = {'title': None, 'sections': [{'title': 'Compiler output', 'text': output}]}
        else:
            number, code, output = output
            submission.status = Status.RUN_TIME_ERROR
            submission.message = f"Crashed on sample {number} here, so it wasn't sent to Kattis."
            case = {'title': None, 'sections': [
                {'title': f'Sample input {number}', 'text': samples[number - 1]},
                {'title': f'Error output, exit code {code}', 'text': output},
            ]}
        submission.details = json.dumps({'stopped_here': True, 'hints': {'general': [], 'cases': [case]}})
        submission.score = 0
        submission.run_time = -1
        submission.judged = True
        db.session.commit()
        return False
