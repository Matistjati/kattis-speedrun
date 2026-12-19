"""Problem pages of open.kattis.com, fetched the first time somebody opens one and
then kept in a cache directory.

Deliberately slow: one request at a time, with a pause in between, and none at all
for a while after a refusal. The queue shares its address with this, and nothing here
is worth getting that blocked. Uses no login; problem pages are public.
"""
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
from urllib.parse import urljoin

import requests
from lxml.html import fromstring, tostring

BASE = 'https://open.kattis.com'
PAUSE = 0.5            # seconds between requests
BACKOFF = 60           # seconds without requests after a refusal
MAX_AGE = 7 * 86400    # statements do get corrected
MAX_FILE = 30 * 1024 * 1024

# Everything else is unwrapped (its contents stay) or, for DROP, removed.
TAGS = set('a b blockquote br caption center cite code col colgroup dd div dl dt em figcaption figure h1 h2 h3 h4 h5 '
           'hr i img li ol p pre s small span strong sub sup table tbody td tfoot th thead tr tt u ul'.split())
DROP = set('script style iframe object embed form input button textarea select link meta base svg math template noscript'.split())
ATTRIBUTES = {'class', 'style', 'alt', 'title', 'colspan', 'rowspan', 'width', 'height', 'start', 'align', 'valign'}

_lock = threading.Lock()
_next_request = 0


class Unavailable(Exception):
    """Can't be had from Kattis right now."""


class NotFound(Exception):
    pass


def _get(url):
    global _next_request
    if not _lock.acquire(timeout=20):
        raise Unavailable('too many requests waiting')
    try:
        wait = _next_request - time.time()
        if wait > 5:
            raise Unavailable('pausing after a refusal')
        time.sleep(max(0, wait))
        try:
            reply = requests.get(url, timeout=15)
        except requests.RequestException as err:
            _next_request = time.time() + PAUSE
            raise Unavailable(str(err))
        _next_request = time.time() + (PAUSE if reply.status_code in (200, 404) else BACKOFF)
    finally:
        _lock.release()
    if reply.status_code == 404:
        raise NotFound(url)
    if reply.status_code != 200:
        raise Unavailable(f'HTTP {reply.status_code}')
    return reply


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f'{path}.{threading.get_ident()}.tmp'
    with open(temporary, 'wb') as f:
        f.write(data)
    os.replace(temporary, path)


def clean(body):
    """The statement as HTML that is safe to put in our own page."""
    for element in list(body.iterdescendants()):
        if not isinstance(element.tag, str) or element.tag in DROP:
            if element.getparent() is not None:
                element.drop_tree()
        elif element.tag not in TAGS:
            element.drop_tag()
    for element in body.iter():
        link = element.get('href') if element.tag == 'a' else element.get('src') if element.tag == 'img' else None
        for name in list(element.attrib):
            if name not in ATTRIBUTES or (name == 'style' and re.search(r'url|expression|position|[\\@]', element.get(name), re.I)):
                del element.attrib[name]
        if link is None:
            continue
        # Files of a problem have the same path here (see problems.py), so only
        # other links have to be made absolute.
        if not re.match(r'/problems/[a-z0-9]+/file/', link):
            link = urljoin(BASE, link)
            if not re.match(r'https?://', link):
                continue
        element.set('href' if element.tag == 'a' else 'src', link)
        if element.tag == 'a':
            element.set('target', '_blank')
            element.set('rel', 'noopener')
    return (body.text or '') + ''.join(tostring(child, encoding='unicode') for child in body)


def parse(html):
    page = fromstring(html)
    found = page.xpath('//div[contains(concat(" ", @class, " "), " problembody ")]')
    if not found:
        raise Unavailable('no statement on the page')

    def card(name):
        text = page.xpath(f'string((//*[contains(@class, "metadata-{name}-card")])[1]//*[contains(@class, "text-link")])')
        return ' '.join(text.split()) or None

    attachments = {}
    for link in page.xpath('//a[contains(@href, "/file/statement/attachments/")]'):
        href = link.get('href')
        if re.match(r'/problems/[a-z0-9]+/file/', href):
            attachments.setdefault(href, ' '.join(link.text_content().split()) or href.rsplit('/', 1)[1])
    difficulty = page.xpath('string((//*[contains(@class, "difficulty_number")])[1])')
    # Where it was first used, most often a contest: [name, link], or None.
    source = page.xpath('(//*[contains(@class, "metadata-license-card")]//a[starts-with(@href, "/problem-sources/")])[1]')
    return {
        'title': ' '.join(page.xpath('string(//h1)').split()),
        'difficulty': ' '.join(difficulty.split()),
        'time_limit': card('cpu'),
        'memory_limit': card('memory'),
        'source': [' '.join(source[0].text_content().split()), BASE + source[0].get('href')] if source else None,
        'attachments': [[href, name] for href, name in attachments.items()],
        'html': clean(found[0]),
    }


def is_cached(cache, shortname):
    path = os.path.join(cache, f'{shortname}.json')
    return os.path.exists(path) and time.time() - os.path.getmtime(path) < MAX_AGE


def get_statement(cache, shortname):
    """See parse(). Raises NotFound or Unavailable."""
    assert re.fullmatch('[a-z0-9]+', shortname)
    path = os.path.join(cache, f'{shortname}.json')
    cached = None
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            cached = json.load(f)
        if is_cached(cache, shortname):
            return cached
    try:
        statement = parse(_get(f'{BASE}/problems/{shortname}').text)
    except Unavailable:
        if cached:
            return cached
        raise
    _write(path, json.dumps(statement).encode())
    return statement


def get_file(cache, shortname, name):
    """``(path on disk, mime type)`` of a picture or download of a problem."""
    if not re.fullmatch(r'[A-Za-z0-9 ._+()/-]+', name) or '..' in name:
        raise NotFound(name)
    path = os.path.join(cache, 'files', hashlib.sha256(f'{shortname}/{name}'.encode()).hexdigest())
    if not os.path.exists(path):
        data = _get(f'{BASE}/problems/{shortname}/file/{name}').content
        if len(data) > MAX_FILE:
            raise Unavailable('too large')
        _write(path, data)
    return path, mimetypes.guess_type(name)[0] or 'application/octet-stream'
