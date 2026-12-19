#!/usr/bin/env python
import argparse
import configparser
import os
import re
import requests
import sys
import time

from lxml.html import fragment_fromstring

_DEFAULT_CONFIG = '/usr/local/etc/kattisrc'
_LANGUAGE_GUESS = {
    '.4th': 'Forth',
    '.c': 'C',
    '.c++': 'C++',
    '.cc': 'C++',
    '.c#': 'C#',
    '.cpp': 'C++',
    '.cs': 'C#',
    '.cxx': 'C++',
    '.cbl': 'COBOL',
    '.cob': 'COBOL',
    '.cpy': 'COBOL',
    '.forth': 'Forth',
    '.frt': 'Forth',
    '.fs': 'F#',
    '.fth': 'Forth',
    '.go': 'Go',
    '.hs': 'Haskell',
    '.java': 'Java',
    '.js': 'JavaScript (Node.js)',
    '.ts': 'TypeScript',
    '.kt': 'Kotlin',
    '.lisp': 'Common Lisp',
    '.cl': 'Common Lisp',
    '.m': 'Objective-C',
    '.ml': 'OCaml',
    '.pas': 'Pascal',
    '.php': 'PHP',
    '.pl': 'Prolog',
    '.py': 'Python 3',
    '.pyc': 'Python 3',
    '.rb': 'Ruby',
    '.rkt': 'Racket',
    '.rs': 'Rust',
    '.scala': 'Scala',
    '.f90': 'Fortran',
    '.f': 'Fortran',
    '.for': 'Fortran',
    '.sh': 'Bash',
    '.apl': 'APL',
    '.ss': 'Gerbil',
    '.jl': 'Julia',
    '.vb': 'Visual Basic',
    '.dart': 'Dart',
    '.zig': 'Zig',
    '.swift': 'Swift',
    '.nim': 'Nim',
    '.lua': 'Lua',
    '.pm': 'Perl',
    '.sno': 'SNOBOL',
    '.odin': 'Odin',
    '.a68': 'Algol 68',
    '.cr': 'Crystal',
    '.sim': 'Simula 67',
    '.d': 'D',
    '.mod': 'Modula-2',
    '.st': 'Smalltalk',
    '.adb': 'Ada',
    '.ads': 'Ada',
    '.erl': 'Erlang',
    '.ex': 'Elixir',
    '.ua': 'Uiua',
}

_GUESS_MAINCLASS = { 'Elixir', 'Erlang', 'Java', 'Kotlin', 'Modula-2', 'Scala' }
_GUESS_MAINFILE = {
    'Ada', 'Algol 68', 'APL', 'Bash', 'Crystal', 'Dart', 'Forth', 'Gerbil', 'JavaScript (Node.js)',
    'JavaScript (SpiderMonkey)', 'Julia', 'Common Lisp', 'Lua', 'Nim', 'Octave', 'Pascal', 'Perl', 'PHP',
	'Python 2', 'Python 3', 'Racket', 'Ruby', 'Rust', 'Simula', 'Smalltalk', 'SNOBOL', 'TypeScript', 'Zig',
}

_HEADERS = { 'User-Agent': 'kattis-cli-submit' }

_RUNNING_STATUS = 5
_COMPILE_ERROR_STATUS = 8
_ACCEPTED_STATUS = 16
_STATUS_MAP = {
    0: 'New', # <invalid value>
    1: 'New',
    2: 'Waiting for compile',
    3: 'Compiling',
    4: 'Waiting for run',
    _RUNNING_STATUS: 'Running',
    6: 'Judge Error',
    # 7: '<invalid value>',
    _COMPILE_ERROR_STATUS: 'Compile Error',
    9: 'Run Time Error',
    10: 'Memory Limit Exceeded',
    11: 'Output Limit Exceeded',
    12: 'Time Limit Exceeded',
    13: 'Illegal Function',
    14: 'Wrong Answer',
    # 15: '<invalid value>',
    _ACCEPTED_STATUS: 'Accepted',
}


class ConfigError(Exception):
    pass


class KattisUnavailable(Exception):
    """Nothing wrong with the submission itself; worth trying again."""


class SubmissionRefused(Exception):
    """Kattis answered, but didn't take the submission."""


class UnknownLanguage(SubmissionRefused):
    """Will never work: no file has an extension Kattis knows."""


class StillJudging(Exception):
    """No verdict after JUDGING_TIMEOUT seconds."""


JUDGING_TIMEOUT = 300


def get_url(cfg, option, default):
    if cfg.has_option('kattis', option):
        return cfg.get('kattis', option)
    else:
        hostname = cfg.get('kattis', 'hostname')
        return f'https://{hostname}/{default}'


def get_config():
    """Returns a ConfigParser object for the .kattisrc file(s)
    """
    cfg = configparser.ConfigParser()
    if os.path.exists(_DEFAULT_CONFIG):
        cfg.read(_DEFAULT_CONFIG)

    try:
        file = __file__
    except NameError:
        file = sys.argv[0]

    if not cfg.read([os.path.join(os.getcwd(), '.kattisrc'),
                     os.path.join(os.path.expanduser("~"), '.kattisrc'),
                     os.path.join(os.path.dirname(file), '.kattisrc'),
                     os.path.join(os.path.dirname(os.path.realpath(file)), '.kattisrc')]):
        raise ConfigError('''\
I failed to read in a config file from your home directory or from the
same directory as this script. To download a .kattisrc file please visit
https://<kattis>/download/kattisrc

The file should look something like this:
[user]
username: yourusername
token: *********

[kattis]
hostname: <kattis>
loginurl: https://<kattis>/login
submissionurl: https://<kattis>/submit
submissionsurl: https://<kattis>/submissions''')
    return cfg


def is_python2(files):
    python2 = re.compile(r'^\s*\bprint\b *[^ \(\),\]]|\braw_input\b')
    for filename in files:
        try:
            with open(filename) as f:
                for index, line in enumerate(f):
                    if index == 0 and line.startswith('#!'):
                        if 'python2' in line:
                            return True
                        if 'python3' in line:
                            return False
                    if python2.search(line.split('#')[0]):
                        return True
        except UnicodeDecodeError:
            pass
        except IOError:
            return False
    return False


def guess_language(ext, files):
    if ext == ".C":
        return "C++"
    ext = ext.lower()
    if ext == ".h":
        if any(f.endswith(".c") for f in files):
            return "C"
        else:
            return "C++"
    if ext == ".py":
        if is_python2(files):
            return "Python 2"
        else:
            return "Python 3"
    return _LANGUAGE_GUESS.get(ext, None)


def guess_mainfile(language, files):
    for filename in files:
        if os.path.splitext(os.path.basename(filename))[0] in ['main', 'Main']:
            return filename
    for filename in files:
        try:
            with open(filename) as f:
                conts = f.read()
                if language in ['Java', 'Rust', 'Scala', 'Kotlin'] and re.search(r' main\s*\(', conts):
                    return filename
                if language == 'Pascal' and re.match(r'^\s*[Pp]rogram\b', conts):
                    return filename
        except UnicodeDecodeError:
            pass
        except IOError:
            pass
    return files[0]


def guess_mainclass(language, files):
    if language in _GUESS_MAINFILE and len(files) > 1:
        return os.path.basename(guess_mainfile(language, files))
    if language in _GUESS_MAINCLASS:
        mainfile = os.path.basename(guess_mainfile(language, files))
        name = os.path.splitext(mainfile)[0]
        if language == 'Kotlin':
            return name[0].upper() + name[1:] + 'Kt'
        return name
    return None


def login(login_url, username, password=None, token=None):
    """Log in to Kattis.

    At least one of password or token needs to be provided.

    Returns a requests.Response with cookies needed to be able to submit
    """
    login_args = {'user': username, 'script': 'true'}
    if password:
        login_args['password'] = password
    if token:
        login_args['token'] = token

    return requests.post(login_url, data=login_args, headers=_HEADERS, timeout=30)


def login_from_config(cfg):
    """Log in to Kattis using the access information in a kattisrc file

    Returns a requests.Response with cookies needed to be able to submit
    """
    username = cfg.get('user', 'username')
    password = token = None
    try:
        password = cfg.get('user', 'password')
    except configparser.NoOptionError:
        pass
    try:
        token = cfg.get('user', 'token')
    except configparser.NoOptionError:
        pass
    if password is None and token is None:
        raise ConfigError('''\
Your .kattisrc file appears corrupted. It must provide a token (or a
KATTIS password).

Please download a new .kattisrc file''')

    loginurl = get_url(cfg, 'loginurl', 'login')
    return login(loginurl, username, password, token)


def _submit(submit_url, cookies, problem, language, files, mainclass):
    """Make a submission.

    The url_opener argument is an OpenerDirector object to use (as
    returned by the login() function)

    Returns the requests.Result from the submission
    """

    data = {'submit': 'true',
            'submit_ctr': 2,
            'language': language,
            'mainclass': mainclass,
            'problem': problem,
            'script': 'true'}

    sub_files = []
    for f in files:
        with open(f, 'rb') as sub_file:
            sub_files.append(('sub_file[]',
                              (os.path.basename(f),
                               sub_file.read(),
                               'application/octet-stream')))

    return requests.post(submit_url, data=data, files=sub_files, cookies=cookies, headers=_HEADERS, timeout=60)


def confirm_or_die(problem, language, files, mainclass):
    print('Problem:', problem)
    print('Language:', language)
    print('Files:', ', '.join(files))
    if mainclass:
        if language in _GUESS_MAINFILE:
            print('Main file:', mainclass)
        else:
            print('Mainclass:', mainclass)
    print('Submit (y/N)?')
    if sys.stdin.readline().upper()[:-1] != 'Y':
        print('Cancelling')
        sys.exit(1)


def get_submission_url(submit_response, cfg):
    m = re.search(r'Submission ID: (\d+)', submit_response)
    if m:
        submissions_url = get_url(cfg, 'submissionsurl', 'submissions')
        submission_id = m.group(1)
        return f'{submissions_url}/{submission_id}'


def get_submission_status(submission_url, cookies):
    reply = requests.get(submission_url + '?json', cookies=cookies, headers=_HEADERS, timeout=30)
    reply.raise_for_status()
    return reply.json()


_RED_COLOR = 31
_GREEN_COLOR = 32
_YELLOW_COLOR = 33
def color(s, c):
    return f'\x1b[{c}m{s}\x1b[0m'


def judgement_details(status):
    """What Kattis shows about a finished submission besides the verdict:
    {'tests': [result or None if it wasn't run, ...], 'feedback': compiler output or ''}.
    show_judgement() adds 'hints', see parse_hints()."""
    tests = [None if title.endswith('not checked') else title.split(': ', 1)[-1]
             for title in re.findall(r'title="(Test case [^"]*)"', status.get('row_html') or '')]
    feedback = ''
    if status.get('feedback_html'):
        root = fragment_fromstring(status['feedback_html'], create_parent=True)
        blocks = root.findall('.//pre') or [root]
        feedback = '\n'.join(block.text_content().strip() for block in blocks)
    return {'tests': tests, 'feedback': feedback[:20000]}


def _clip(text, limit=20000):
    return text if len(text) <= limit else text[:limit] + '\n... (cut off)'


def parse_hints(page):
    """The "Debugging hints" tab of a submission's page on Kattis, or None without one.

    Returns {'general': [hint, ...], 'cases': [{'title': 'Test case 1/64' or '',
    'sections': [{'title': 'Your output', 'text': ...}, ...]}, ...]}.
    """
    found = fragment_fromstring(page, create_parent=True).xpath('//*[@id="debugging_hints"]')
    if not found:
        return None
    root = found[0]
    cases = []
    for box in root.xpath('.//*[contains(@class, "problem_input") and not(contains(@class, "problem_input_source"))]'):
        # What isn't about certain test cases, like compiler output, has no case.
        case = box.xpath('ancestor::*[@data-testcase-key][1]')
        title = case[0].xpath('string(.//h2)').strip().rstrip(':') if case else ''
        if not cases or cases[-1]['title'] != title:
            cases.append({'title': title, 'sections': []})
        # Leaves out the marker for a missing final newline.
        source = box.xpath('.//*[contains(@class, "problem_input_source")]')
        cases[-1]['sections'].append({
            'title': box.xpath('string(preceding::h3[1])').strip(),
            'text': _clip((source[0] if source else box).text_content()),
        })
    general = [' '.join(li.text_content().split()) for li in root.xpath('.//ul/li')]
    return {'general': general, 'cases': cases} if general or cases else None


def get_hints(submission_url, cookies):
    reply = requests.get(submission_url, cookies=cookies, headers=_HEADERS, timeout=10)
    reply.raise_for_status()
    return parse_hints(reply.text)


def show_judgement(submission_url, login_reply, on_progress=None):
    shown = None
    deadline = time.time() + JUDGING_TIMEOUT
    while True:
        if time.time() > deadline:
            raise StillJudging(submission_url)
        status = get_submission_status(submission_url, login_reply.cookies)
        status_id = status['status_id']
        testcases_done = status['testcase_index']
        testcases_total = status['row_html'].count('<i') - 1

        status_text = _STATUS_MAP.get(status_id, f'Unknown status {status_id}')

        if on_progress and status_id == _RUNNING_STATUS and testcases_done != shown:
            shown = testcases_done
            try:
                on_progress(judgement_details(status)['tests'])
            except Exception as err:
                print(f"Couldn't show the progress: {err!r}")

        if status_id < _RUNNING_STATUS:
            print(f'\r{status_text}...', end='')
        else:
            print('\rTest cases: ', end='')

        if status_id == _COMPILE_ERROR_STATUS:
            print(f'\r{color(status_text, _RED_COLOR)}', end='')
            try:
                root = fragment_fromstring(status['feedback_html'], create_parent=True)
                error = root.find('.//pre').text
                print(color(':', _RED_COLOR))
                print(error, end='')
            except:
                pass
        elif status_id < _RUNNING_STATUS:
            print(f'\r{status_text}...', end='')
        else:
            print('\rTest cases: ', end='')

            if testcases_total == 0:
                print('???', end='')
            else:
                progress = ''
                for i in re.findall(r'<i class="([\w\- ]*)" title', status['row_html']):
                    if 'is-empty' in i: break
                    if 'accepted' in i: progress += color('.', _GREEN_COLOR)
                    if 'rejected' in i: progress += color('x', _RED_COLOR)

                # NB: We need to do the following math since len(color('.', _SOME_COLOR)) == 10
                if status_id == _RUNNING_STATUS:
                    progress = progress[:10*(testcases_done - 1)] + color('?', _YELLOW_COLOR)
                print(f'[{progress}{" " * (9*testcases_done + testcases_total - len(progress))}]  {testcases_done} / {testcases_total}', end='')

        sys.stdout.flush()

        if status_id > _RUNNING_STATUS:
            # Done
            print()
            success = status_id == _ACCEPTED_STATUS
            cpu_time = None
            score = ''
            try:
                root = fragment_fromstring(status['row_html'], create_parent=True)
                cpu_time = root.xpath('.//*[@data-type="cpu"]')[0].text_content()
                try:
                    score = re.findall(r'\(([\d\.]+)\)', root.xpath('.//*[@data-type="status"]')[0].text_content())[0]
                except:
                    score = ''
                status_text += " (" + cpu_time + ', ' + score + ")" if score else " (" + cpu_time + ")"
            except:
                pass
            if cpu_time is None:
                if success:
                    # Without the row there's no telling a partial score from a full one.
                    raise ValueError("Couldn't read the score of an accepted submission")
                cpu_time = ''
            if status_id != _COMPILE_ERROR_STATUS:
                print(color(status_text, _GREEN_COLOR if success else _RED_COLOR))
            try:
                details = judgement_details(status)
            except Exception as err:
                # Nice to have; never worth losing a verdict over.
                print(f"Couldn't read the details: {err!r}")
                details = None
            if details and not (success and score in ('', '100')):
                try:
                    details['hints'] = get_hints(submission_url, login_reply.cookies)
                except Exception as err:
                    print(f"Couldn't read the debugging hints: {err!r}")
            return (_STATUS_MAP.get(status_id, f'Unknown status {status_id}'), cpu_time.replace("\xa0s", '').replace("s", ""), score, details)

        time.sleep(0.25)


def _login():
    """Returns (cfg, login reply), raising KattisUnavailable if it didn't work."""
    cfg = get_config()
    try:
        login_reply = login_from_config(cfg)
    except requests.exceptions.RequestException as err:
        raise KattisUnavailable(f'Login connection failed: {err}')
    if login_reply.status_code != 200:
        raise KattisUnavailable(f'Login failed (HTTP {login_reply.status_code})')
    return cfg, login_reply


def guess_language_of_files(files):
    """Language of the first file with a known extension, or None."""
    for file in files:
        language = guess_language(os.path.splitext(os.path.basename(file))[1], files)
        if language:
            return language
    return None


def submit(problem, files, on_submitted=None, on_progress=None):
    """Submit and wait for the verdict.

    on_submitted(submission_id) is called before waiting for the verdict, and
    on_progress(tests), see judgement_details(), while it is being judged.
    Returns what judgement() does, or an int: the number of seconds until there
    is a submission token again. Raises UnknownLanguage, SubmissionRefused,
    KattisUnavailable or StillJudging.
    """
    language = guess_language_of_files(files)
    if language is None:
        raise UnknownLanguage("Can't tell the language from: " + ', '.join(os.path.basename(f) for f in files))
    mainclass = guess_mainclass(language, files)
    files = sorted(list(set(files)))

    cfg, login_reply = _login()
    try:
        result = _submit(get_url(cfg, 'submissionurl', 'submit'),
                         login_reply.cookies,
                         problem.lower(),
                         language,
                         files,
                         mainclass)
    except requests.exceptions.RequestException as err:
        raise KattisUnavailable(f'Submit connection failed: {err}')
    if result.status_code >= 500 or result.status_code == 429:
        raise KattisUnavailable(f'Submit failed (HTTP {result.status_code})')
    if result.status_code != 200:
        raise SubmissionRefused(f'Kattis refused the submission (HTTP {result.status_code})')

    plain_result = result.content.decode('utf-8').replace('<br />', '\n')
    if "out of submission tokens" in plain_result:
        # The other variant (too many unjudged submissions) doesn't say how long.
        match = re.search(r'regenerate in (\d+)', plain_result)
        return int(match.group(1)) if match else 10

    submission_url = get_submission_url(plain_result, cfg)
    if not submission_url:
        raise SubmissionRefused(plain_result.strip() or 'Kattis refused the submission')
    submission_id = int(submission_url.rsplit('/', 1)[1])
    if on_submitted:
        on_submitted(submission_id)
    return judgement(submission_id, on_progress)


def judgement(submission_id, on_progress=None):
    """Wait for the verdict of something already submitted.

    Returns (verdict, cpu_time, score, details, submission_id), see judgement_details().
    """
    cfg, login_reply = _login()
    submission_url = f"{get_url(cfg, 'submissionsurl', 'submissions')}/{submission_id}"
    try:
        res = show_judgement(submission_url, login_reply, on_progress)
    except requests.exceptions.RequestException as err:
        raise KattisUnavailable(f'Lost the connection while judging: {err}')
    print(f"res={res[:3]}")
    return res + (submission_id,)
