"""Shared helpers: config, JSON files, logging and the local LLM call."""
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / 'prompts'
DATA = ROOT / 'data'
VIDEOS = DATA / 'videos'
JOBS = DATA / 'jobs'
STOP = threading.Event()


def load_config():
    return json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def log(text):
    print(f'[{now()}] {text}', file=sys.stderr, flush=True)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False)
                          .encode('utf-8')).hexdigest()[:16]


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save_json(path, value):
    """Write atomically, so a reader never sees half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


class Stopped(Exception):
    """A stop was requested."""


class Truncated(ValueError):
    """The output hit max_tokens. At temperature 0 a retry gives the same result."""

    def __init__(self, partial=''):
        super().__init__('LLM output truncated at max_tokens.')
        self.partial = partial


def strip_fences(text):
    text = (text or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    return text


# ---------------------------------------------------------------- live analyses first
# While a visitor's video is waiting or being analyzed, its runner keeps a marker file
# data/live_active/<job id> holding its pid. Background work (the collection build) waits
# before each model call while such a marker exists, so the shared model server serves the
# visitor first. A marker whose process is gone is removed here, so nothing waits forever.
LIVE_DIR = DATA / 'live_active'
BACKGROUND = threading.Event()  # set by background runners


def live_active():
    """True while a visitor's live analysis is waiting or running."""
    if not LIVE_DIR.exists():
        return False
    for marker in list(LIVE_DIR.iterdir()):
        try:
            pid = int(marker.read_text().strip())
            alive = b'pipeline.run_video' in Path(f'/proc/{pid}/cmdline').read_bytes()
        except (OSError, ValueError):
            alive = False
        if alive:
            return True
        marker.unlink(missing_ok=True)
    return False


def yield_to_live():
    """Background runners: wait while a visitor's analysis is active."""
    if not BACKGROUND.is_set() or not live_active():
        return
    log('Pausing: a visitor\'s video is being analyzed.')
    while live_active() and not STOP.is_set():
        STOP.wait(5)
    log('Resuming.')


def chat(c, prompt, max_tokens, schema=None, system=None, name='output'):
    """One chat call to the local server. Returns (content, usage)."""
    messages = ([dict(role='system', content=system)] if system else []) + \
        [dict(role='user', content=prompt)]
    payload = dict(model=c['llm_model'], messages=messages, temperature=0,
                   max_tokens=max_tokens, stream=False,
                   chat_template_kwargs={'enable_thinking': c['enable_thinking']})
    if schema:
        payload['response_format'] = {'type': 'json_schema',
                                      'json_schema': {'name': name, 'schema': schema}}
    request = urllib.request.Request(c['llm_endpoint'], data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=c['llm_timeout_seconds']) as response:
        body = json.load(response)
    choice = body['choices'][0]
    content = choice['message'].get('content') or ''
    if choice.get('finish_reason') == 'length':
        raise Truncated(content)
    return content, body.get('usage', {})


def ask_json(c, prompt, max_tokens, schema=None, system=None, validate=None, name='output'):
    """chat() + JSON parsing + optional validation, with retries for transient errors.
    Truncation is raised at once; the caller decides what to do with it."""
    last = None
    for attempt in range(c['llm_attempts']):
        yield_to_live()
        if STOP.is_set():
            raise Stopped()
        try:
            content, usage = chat(c, prompt, max_tokens, schema=schema, system=system, name=name)
            value = json.loads(strip_fences(content))
            return (validate(value) if validate else value), usage
        except Truncated:
            raise
        except Exception as exc:  # connection, timeout, malformed or invalid reply
            last = exc
            if attempt + 1 < c['llm_attempts']:
                if STOP.wait(2 + 3 * attempt):
                    raise Stopped()
    raise RuntimeError(f'LLM failed after {c["llm_attempts"]} attempts: '
                       f'{type(last).__name__}: {str(last)[:300]}')


class Timer:
    def __init__(self):
        self.started = time.perf_counter()

    def seconds(self):
        return round(time.perf_counter() - self.started, 1)
