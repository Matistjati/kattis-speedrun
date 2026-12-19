"""Tries submissions here before they go to Kattis, so that a typo doesn't cost a
submission token: compiles them, and runs them on the samples of the problem.

Compilers and flags are those of https://open.kattis.com/languages, in the containers
of compilers/setup.sh. A clear error stops a submission, and so does another answer than
that of a sample, which its author can overrule: many problems allow several answers.
Interactive problems have no samples to run. Whenever the test itself
doesn't work (no Docker or image, too slow, out of memory) Kattis gets to decide.
"""
import json
import math
import os
import re
import signal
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
MAX_OUTPUT = 10_000_000   # bytes per sample; more is for Kattis to judge
MAX_SHOWN = 20_000        # characters of a text on the submission's page

# What the scripts below exit with. Anything else says nothing about the program.
COMPILE_ERROR = 3
CRASHED = 4
MISMATCH = 5   # only of run()
PASSED = 0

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

# Without Kattis' -g, which only makes it slower. For $HEADER see ready_header().
_CPP = ('-O2 -o /tmp/out -std=gnu++23 -static -lrt -Wl,-u,_IO_wfile_doallocate '
        '-Wl,--whole-archive -lpthread -Wl,--no-whole-archive')

# language: (image, exit code for an error in the program, file endings, command, how to
# run it). "$@" is the files, $1 the main one. /src is read-only, /tmp is not.
COMPILERS = {
    'Python 3': ('pypy:3.11-slim', 1, '.py .py3', 'pypy3 -c "$PYTHON_SYNTAX" "$@"', 'pypy3 "$1"'),
    'C++': ('speedrun-gcc', 1, '.cpp .cc .C .cxx .c++', f'g++ $HEADER {_CPP} "$@"', '/tmp/out'),
    'C': ('gcc:15.2.0', 1, '.c', 'gcc -g -O2 -o /tmp/out -std=gnu23 -static "$@" -lm', '/tmp/out'),
    'Rust': ('rust:1.96.1-slim', 1, '.rs',
             'rustc -C opt-level=3 -C target-cpu=native --crate-type bin --edition 2021 "$1" -o /tmp/out', '/tmp/out'),
    'Java': ('eclipse-temurin:25-jdk', 1, '.java',
             'javac -J-Xmx700m -encoding UTF-8 -sourcepath /src -cp "/src/*" -d /tmp "$@"',
             'java -Xmx700m -Xss64m -XX:+UseSerialGC -cp "/tmp:/src/*" "$(basename "$1" .java)"'),
    'Kotlin': ('speedrun-kotlin', 1, '.kt', 'kotlinc -J-Xmx700m -d /tmp/out "$@"',
               'kotlin -J-Xmx700m -J-Xss64m -cp /tmp/out "$(basename /tmp/out/*Kt.class .class)"'),
    'C#': ('speedrun-csharp', 1, '.cs',
           'cp -r /project /tmp/ && cp "$@" /tmp/project/ && cd /tmp/project && dotnet build --no-restore -v quiet --configuration Release',
           'dotnet /tmp/project/bin/Release/net*/kattis.dll'),
    'Go': ('speedrun-go', 1, '.go', 'go build -o /tmp/out "$@"', '/tmp/out'),
    'Haskell': ('haskell:9.10-slim-bookworm', 1, '.hs',
                'ghc -v0 -O2 -ferror-spans -threaded -rtsopts -outputdir /tmp/o -o /tmp/out "$@"', '/tmp/out'),
    'JavaScript (Node.js)': ('node:24-alpine', 1, '.js', 'node -c "$@"', 'node "$1"'),
    'Ruby': ('ruby:4.0-slim', 1, '.rb', 'for f in "$@"; do ruby -c "$f" || exit; done', 'ruby "$1"'),
    'Perl': ('perl:5.40-slim', 255, '.pl .pm', 'perl -c "$1"', 'perl "$1"'),
    'PHP': ('php:8.5.4-cli-alpine', 255, '.php',
            'for f in "$@"; do php -n -d display_errors=stderr -d html_errors=0 -l "$f" || exit; done',
            'php -n -d display_errors=stderr -d html_errors=0 -d memory_limit=-1 "$1"'),
    'Bash': ('bash:5.3', 2, '.sh', 'bash -n "$@"', 'bash "$1"'),
}

# The test's fault, or possibly: Kattis may have the header or module.
NOT_SURE = re.compile(
    r"Killed signal|No space left on device|Cannot allocate memory|OutOfMemoryError|internal compiler error|"
    r"Could not find or load main class|Read-only file system|No such file or directory|Could not find module|Can't locate \S+ in @INC")

# $1 is the exit code for an error, $2 the command, $3 how to run it, then come the files.
# Prints the compiler's output, or "<sample> <exit code> <bytes>\n<output>" per sample.
SCRIPT = r'''
error=$1; command=$2; run=$3; shift 3
ulimit -s unlimited 2>/dev/null
(eval "$command") > /tmp/output 2>&1
code=$?
if [ $code != 0 ]; then
    head -c 20000 /tmp/output
    [ $code = "$error" ] && exit 3
    exit 9
fi
report() {
    echo "$(basename "$input") $code $(wc -c < "$1")"
    cat "$1"
}
for input in /samples/*; do
    [ -f "$input" ] || break
    timeout -s KILL $SAMPLE_TIMEOUT sh -c "exec $run" sh "$@" < "$input" 2> /tmp/output > /tmp/answer
    code=$?
    # Too slow or too large; that's for Kattis.
    [ $code = 137 ] && exit 0
    [ "$(wc -c < /tmp/answer)" -gt $MAX_OUTPUT ] && exit 0
    if [ $code != 0 ]; then
        tail -c 20000 /tmp/output > /tmp/end
        report /tmp/end
        exit 4
    fi
    report /tmp/answer
done
exit 0
'''


def is_interactive(html):
    return bool(re.search('interacti(ve|on)', html, re.I))


def samples_of(html):
    """The samples of a statement: [(input, output)], [] for interactive problems. The
    output is None if there is no text to compare with."""
    if not html or is_interactive(html):
        return []
    samples = []
    for table in fromstring(f'<div>{html}</div>').xpath('//table[contains(concat(" ", @class, " "), " sample ")]'):
        titles = [th.text_content().strip() for th in table.xpath('.//th')]
        cells = table.xpath('.//td')
        if len(titles) != 2 or not titles[0].startswith('Sample Input') or len(cells) != 2:
            return []
        # A line break right after <pre> isn't part of the text. No <pre>: no input.
        texts = [''.join(re.sub(r'^\r?\n', '', pre.text_content()) for pre in cell.xpath('.//pre')) for cell in cells]
        samples.append((texts[0], texts[1] if texts[1].strip() else None))
    return samples


DECIMAL = re.compile(r'[+-]?(\d+\.\d*|\.\d+|\d+(?=[eE]))([eE][+-]?\d+)?')


def has_decimals(samples):
    return any(DECIMAL.fullmatch(word) for _, expected in samples if expected for word in expected.split())


def same_output(output, expected, decimals=True):
    """Compares like Kattis' usual checker: only the words, in any case. How exact decimals
    must be depends on the problem, so those only have to be close. decimals: whether the
    problem has any, then 16.0 is as good as 16."""
    def same(word, wanted):
        if word.lower() == wanted.lower():
            return True
        if not decimals:
            return False
        try:
            return math.isclose(float(word), float(wanted), rel_tol=1e-4, abs_tol=1e-4)
        except ValueError:
            return False
    output, expected = output.split(), expected.split()
    return len(output) == len(expected) and all(map(same, output, expected))


def _sample_results(output):
    """What SCRIPT printed for the samples: [(number, exit code, text)]."""
    results = []
    while output:
        first, _, output = output.partition(b'\n')
        number, code, size = map(int, first.split())
        results.append((number, code, output[:size].decode('utf-8', 'replace')))
        output = output[size:]
    return results


NOTHING_BEFORE = re.compile(r'\ufeff?(?>\s+|//.*|/\*[\s\S]*?\*/|#\s*pragma\s+GCC\b.*)*+#\s*include\s*<bits/stdc\+\+\.h>')


def ready_header(code):
    """g++'s option to start with the header that compilers/gcc has compiled beforehand, for
    C++ that begins with it anyway. Without the option a #pragma before it, which many
    templates have, makes gcc read all of the header again."""
    if not NOTHING_BEFORE.match(code):
        return ''
    return '-include bits/extc++.h' if re.search(r'^\s*#\s*include\s*<bits/extc\+\+\.h>', code, re.M) else '-include bits/stdc++.h'


def run(language, files, samples=()):
    """Returns (COMPILE_ERROR, compiler output), (CRASHED, (sample number, exit code,
    error output)), (MISMATCH, ([(sample number, output)], number of samples run)),
    (PASSED, number of samples run), or None when nothing can be said. It doesn't
    run them all if one takes too long. samples: as from samples_of()."""
    if language not in COMPILERS:
        return None
    image, error, endings, command, execute = COMPILERS[language]
    names = [name for name, _ in files if os.path.splitext(name)[1] in endings.split()]
    if not names:
        return None
    main = os.path.basename(submit.guess_mainfile(language, names)) if len(names) > 1 else names[0]
    names.sort(key=lambda name: name != main)

    header = ready_header(dict(files)[main]) if language == 'C++' and len(names) == 1 else ''
    container = f'speedrun-check-{uuid.uuid4().hex}'
    with tempfile.TemporaryDirectory(prefix='speedrun-check-') as root:
        os.chmod(root, 0o755)   # the container has another user
        for directory, contents in (('src', files), ('samples', [(f'{i:03}', text) for i, (text, _) in enumerate(samples, 1)])):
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
                '-e', f'MAX_OUTPUT={MAX_OUTPUT}', '-e', f'HEADER={header}',
                '--entrypoint', 'timeout', image, '-s', 'KILL', str(TIMEOUT),
                'sh', '-c', SCRIPT, 'sh', str(error), command, execute, *(f'/src/{name}' for name in names),
            ], stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT + 15)
        except subprocess.TimeoutExpired:
            subprocess.run(['docker', 'kill', container], capture_output=True, timeout=15)
            print(f'[check] {language}: the container hung')
            return None
    output = done.stdout.decode('utf-8', 'replace').strip()
    if done.returncode == COMPILE_ERROR and not NOT_SURE.search(output):
        return COMPILE_ERROR, output
    if done.returncode in (0, CRASHED):
        results = _sample_results(done.stdout)
        if done.returncode == CRASHED:
            number, code, text = results[-1]
            return None if NOT_SURE.search(text) and language != 'Python 3' else (CRASHED, (number, code, text.strip()))
        decimals = has_decimals(samples)
        wrong = [(number, text) for number, _, text in results
                 if samples[number - 1][1] is not None and not same_output(text, samples[number - 1][1], decimals)]
        return (MISMATCH, (wrong, len(results))) if wrong else (PASSED, len(results))
    print(f'[check] {language}: no answer, exit {done.returncode}: {(output or done.stderr.decode("utf-8", "replace"))[-300:]!r}')
    return None


class Checker:
    """Tests what is in the queue as soon as it comes, also while there is no token."""

    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()   # one at a time
        self.passed = {}               # submission id -> whether Kattis may have it
        self.news = threading.Event()  # set when there is something to test, to start at once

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
            self.news.wait(0.5)
            self.news.clear()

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

    def forget(self, id):
        """It was stopped, but goes to Kattis after all. Not with the lock, which is held
        during a test."""
        self.passed.pop(id, None)

    def is_waiting(self, submission):
        return submission.status == Status.WAITING and submission.language in COMPILERS and submission.id not in self.passed

    def _check(self, id):
        submission = db.session.get(Submission, id)
        language, files = submission.language, submission_files(submission)
        shortname, details = submission.problem_shortname, submission.details
        db.session.commit()   # nothing open in the DB during the test
        # Sent anyway, or tested already: the results of one that waits are only saved when it
        # passed, so after a restart the queue isn't tested all over again.
        if details and json.loads(details).keys() & {'skip_check', 'samples'}:
            return True
        samples = []
        not_run = None if language in COMPILERS else f"can't run {language} here"
        if language in COMPILERS:
            try:
                html = statements.get_statement(os.path.join(self.app.instance_path, 'statements'), shortname)['html'] or ''
                samples = samples_of(html)
                if not samples:
                    not_run = 'interactive problem' if is_interactive(html) else 'no samples found'
            except (statements.NotFound, statements.Unavailable) as exc:
                print(f'[check] no samples for {shortname}: {exc}')
                not_run = "couldn't get the samples"
        start = time.time()
        kind, output = run(language, files, samples) or (None, None)
        print(f'[check] {id} ({language}, {len(samples)} samples) took {time.time() - start:.1f} s: {kind or "fine"}')

        submission = db.session.get(Submission, id)
        if submission.judged:   # meanwhile, as already solved
            return False
        # For the submission's page: {'of', and 'passed' or 'crashed'}, or {'not_run': why}.
        summary = {'of': len(samples)}
        if kind == COMPILE_ERROR:
            summary = {'not_run': "didn't compile"}
        elif not_run or kind is None:
            summary = {'not_run': not_run or "couldn't test it here"}
        elif kind == CRASHED:
            summary['crashed'] = output[0]
        else:
            wrong, ran = ([], output) if kind == PASSED else output
            summary['passed'] = ran - len(wrong)
            if ran < len(samples):
                summary['slow'] = ran + 1
        if kind in (None, PASSED):
            submission.details = json.dumps({'samples': summary})
            db.session.commit()
            return True
        if kind == COMPILE_ERROR:
            submission.status = Status.COMPILE_ERROR
            submission.message = "Didn't compile here, so it wasn't sent to Kattis."
            cases = [{'title': None, 'sections': [{'title': 'Compiler output', 'text': output}]}]
        elif kind == CRASHED:
            number, code, output = output
            submission.status = Status.RUN_TIME_ERROR
            submission.message = f"Crashed on sample {number} here, so it wasn't sent to Kattis."
            reason = f' ({signal.strsignal(code - 128)})' if 128 < code < 128 + signal.SIGSYS else ''
            cases = [{'title': None, 'sections': [
                {'title': f'Sample input {number}', 'text': samples[number - 1][0]},
                {'title': f'Error output, exit code {code}{reason}', 'text': output},
            ]}]
        else:
            numbers = ', '.join(str(number) for number, _ in wrong)
            submission.status = Status.SAMPLE_MISMATCH
            submission.message = (f"Doesn't match sample {'output' if len(wrong) == 1 else 'outputs'} {numbers}, so it wasn't sent to "
                                  'Kattis. If the problem allows several answers, send it anyway.')[:256]
            cases = [{'title': f'Sample {number}' if len(wrong) > 1 else None, 'sections': [
                {'title': f'Sample input {number}', 'text': samples[number - 1][0]},
                {'title': 'Your output', 'text': text},
                {'title': 'Sample output', 'text': samples[number - 1][1]},
            ]} for number, text in wrong]
        for case in cases:
            for section in case['sections']:
                if len(section['text']) > MAX_SHOWN:
                    section['text'] = section['text'][:MAX_SHOWN] + '\n[...]'
        submission.details = json.dumps({'stopped_here': True, 'samples': summary, 'hints': {'general': [], 'cases': cases}})
        submission.score = 0
        submission.run_time = -1
        submission.judged = True
        db.session.commit()
        return False
