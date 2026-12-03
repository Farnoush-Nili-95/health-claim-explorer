"""The demo website: analyze one video live, see its tuples, add it to the collection, and
browse the collection by topic, aspect, stance and the six axes.

    python -m uvicorn app.server:app --host 127.0.0.1 --port 8050 --no-access-log

Live videos run as separate processes (pipeline.run_video), one at a time; the pages poll
/api/jobs/<id>. The collection index is data/collection.sqlite3 (see pipeline/store.py).
"""
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
import zlib
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pipeline import store
from pipeline.common import JOBS, ROOT, VIDEOS, load_config, now, read_json, save_json
from pipeline.media import parse_video_id
from pipeline.taxonomy import (AXES, AXIS_KEYS, STANCES, TOPIC_NAMES, TOPICS, aspect_display,
                               aspects)

STATIC = Path(__file__).resolve().parent / 'static'
app = FastAPI(title='Health Claim Explorer demo')
app.mount('/static', StaticFiles(directory=STATIC), name='static')
store.init()


# ---------------------------------------------------------------- public access
# Public visitors come through a tunnel, which marks the request: Tailscale Funnel adds
# Tailscale-Funnel-Request and X-Forwarded-For; a Cloudflare tunnel adds Cf-Connecting-Ip.
# Local access (e.g. through SSH port forwarding) has neither.
MAX_ACTIVE_JOBS = 8          # waiting + running analyses, all visitors together
MAX_ACTIVE_PER_VISITOR = 5   # the form takes up to 5 links at a time


def is_public(request):
    h = request.headers
    return 'cf-connecting-ip' in h or 'tailscale-funnel-request' in h


def visitor(request):
    h = request.headers
    if 'cf-connecting-ip' in h:
        return h['cf-connecting-ip']
    if 'tailscale-funnel-request' in h:
        return h.get('x-forwarded-for', '').split(',')[0].strip() or 'funnel'
    return request.client.host if request.client else ''


# ---------------------------------------------------------------- password (public visitors)
# The public site is open only with a shared password. Local access (no tunnel header) needs none. The password is in
# data/site_password.txt (one line, mode 600); change it there, it is read on every check, and
# changing it logs everyone out. If the file is missing or empty, public visitors are refused.
# A correct login sets a cookie (HMAC of the password with data/site_secret) for 90 days (the whole review period).
PASSWORD_FILE = ROOT / 'data' / 'site_password.txt'
SECRET_FILE = ROOT / 'data' / 'site_secret'
AUTH_COOKIE = 'hce_auth'
AUTH_DAYS = 90   # covers the whole review period (Dec 4 -> Feb 10)
OPEN_PATHS = ('/login', '/static/styles.css')


def site_password():
    try:
        return PASSWORD_FILE.read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def site_secret():
    if not SECRET_FILE.exists():
        import secrets
        SECRET_FILE.write_text(secrets.token_hex(32))
        SECRET_FILE.chmod(0o600)
    return SECRET_FILE.read_bytes().strip()


def auth_token(password):
    import hmac, hashlib
    return hmac.new(site_secret(), password.encode('utf-8'), hashlib.sha256).hexdigest()


def logged_in(request):
    import hmac
    password = site_password()
    cookie = request.cookies.get(AUTH_COOKIE, '')
    return bool(password and cookie) and hmac.compare_digest(cookie, auth_token(password))


def safe_next(target):
    """Only a path on this site (no //host or scheme), so the login cannot redirect elsewhere."""
    return target if target.startswith('/') and not target.startswith('//') and '\\' not in target else '/'


@app.middleware('http')
async def require_password(request: Request, call_next):
    path = request.url.path
    if not is_public(request) or path in OPEN_PATHS or logged_in(request):
        return await call_next(request)
    if path.startswith('/api/'):
        return JSONResponse({'detail': 'Please log in.'}, status_code=401)
    from urllib.parse import quote
    target = path + (f'?{request.url.query}' if request.url.query else '')
    return Response(status_code=303, headers={'Location': f'/login?next={quote(target, safe="")}'})


def login_page(next_path, error=''):
    html = (STATIC / 'login.html').read_text(encoding='utf-8')
    import html as h
    html = html.replace('{{next}}', h.escape(next_path, quote=True))
    html = html.replace('{{error}}', f'<div class="notice bad">{h.escape(error)}</div>' if error else '')
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})


@app.get('/login')
def login_form(request: Request, next: str = '/'):
    return login_page(safe_next(next))


@app.post('/login')
async def login_submit(request: Request):
    import asyncio, hmac
    from urllib.parse import parse_qs
    form = parse_qs((await request.body()).decode('utf-8', 'replace'))
    given = (form.get('password') or [''])[0].strip()
    target = safe_next((form.get('next') or ['/'])[0])
    password = site_password()
    if not (password and hmac.compare_digest(given.encode('utf-8'), password.encode('utf-8'))):
        await asyncio.sleep(1.5)  # slows down guessing
        return login_page(target, 'Wrong password. Please try again.')
    response = Response(status_code=303, headers={'Location': target})
    response.set_cookie(AUTH_COOKIE, auth_token(password), max_age=AUTH_DAYS * 86400,
                        httponly=True, secure=is_public(request), samesite='lax')
    return response


def page(name):
    """An HTML page whose /static/ scripts and styles carry their file's modification time
    (?v=...), so a browser never runs an old cached script with a new page."""
    def versioned(m):
        path = STATIC / m.group(2)
        version = int(path.stat().st_mtime) if path.exists() else 0
        return f'{m.group(1)}="/static/{m.group(2)}?v={version}"'
    html = re.sub(r'(src|href)="/static/([^"?]+)"', versioned, (STATIC / name).read_text(encoding='utf-8'))
    return HTMLResponse(html, headers={'Cache-Control': 'no-cache'})


@app.middleware('http')
async def revalidate_static(request: Request, call_next):
    """Static files are checked with the server on every use (a cheap 304 when unchanged)."""
    response = await call_next(request)
    if request.url.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-cache'
    return response


@app.get('/')
def index():
    return page('index.html')


@app.get('/video')
def video_page():
    return page('video.html')


@app.get('/collection')
def collection_page():
    return page('collection.html')


@app.get('/set')
def set_page():
    return page('set.html')


# ---------------------------------------------------------------- reference data

@app.get('/api/taxonomy')
def taxonomy():
    return dict(
        topics=[dict(key=t, name=TOPIC_NAMES[t],
                     aspects=[dict(label=a, name=aspect_display(a)) for a in aspects(t)])
                for t in TOPICS],
        stances=list(STANCES),
        axes=[dict(key=k, name=name, labels=[dict(label=l, code=code) for l, code, _ in labels])
              for k, _, name, labels in AXES])


# ---------------------------------------------------------------- collection

def db():
    return closing(store.connect(readonly=True))


@app.get('/api/overview')
def overview():
    with db() as con:
        rows = con.execute('SELECT topic, COUNT(*) v, SUM(n_claims) c, SUM(duration_seconds) d '
                           'FROM videos GROUP BY topic').fetchall()
    by = {r['topic']: r for r in rows}
    return [dict(topic=t, name=TOPIC_NAMES[t], videos=by[t]['v'] if t in by else 0,
                 claims=(by[t]['c'] or 0) if t in by else 0) for t in TOPICS]


def check_topic(topic):
    if topic not in TOPICS:
        raise HTTPException(404, 'Unknown topic')


@app.get('/api/collection/{topic}')
def collection(topic: str, request: Request, added: str = ''):
    check_topic(topic)
    with db() as con:
        v = con.execute('SELECT COUNT(*) n, SUM(duration_seconds) d, SUM(n_claims) c FROM videos '
                        'WHERE topic=?', (topic,)).fetchone()
        rows = con.execute('SELECT aspect, stance, COUNT(*) n FROM claims WHERE topic=? '
                           'GROUP BY aspect, stance', (topic,)).fetchall()
        new = {}
        if added:
            for r in con.execute('SELECT aspect, COUNT(*) n FROM claims WHERE video_id=? '
                                 'GROUP BY aspect', (added,)):
                new[r['aspect']] = r['n']
        video = con.execute('SELECT title, n_claims FROM videos WHERE video_id=?', (added,)).fetchone() \
            if added else None
    counts = {a: dict(Positive=0, Negative=0, Neutral=0) for a in aspects(topic)}
    unlabeled = 0
    for r in rows:
        if r['aspect'] in counts and r['stance'] in STANCES:
            counts[r['aspect']][r['stance']] += r['n']
        else:
            unlabeled += r['n']
    items = [dict(label=a, name=aspect_display(a), **s, total=sum(s.values()), added=new.get(a, 0))
             for a, s in counts.items()]
    items.sort(key=lambda x: -x['total'])
    minutes = (v['d'] or 0) / 60
    return dict(topic=topic, name=TOPIC_NAMES[topic], videos=v['n'], claims=v['c'] or 0,
                can_edit=not is_public(request),
                minutes=round(minutes, 1),
                claims_per_minute=round((v['c'] or 0) / minutes, 1) if minutes else None,
                aspects_used=sum(1 for x in items if x['total']), aspects_total=len(items),
                unlabeled=unlabeled, aspects=items,
                added=dict(video_id=added, title=video['title'], claims=video['n_claims'],
                           aspects=len(new)) if video else None)


@app.get('/api/collection/{topic}/profile')
def profile(topic: str, aspect: str = ''):
    check_topic(topic)
    where, params = 'topic=?', [topic]
    if aspect:
        where += ' AND aspect=?'
        params.append(aspect)
    out = []
    with db() as con:
        n = con.execute(f'SELECT COUNT(*) FROM claims WHERE {where}', params).fetchone()[0]
        stance = {r[0]: r[1] for r in con.execute(
            f'SELECT stance, COUNT(*) FROM claims WHERE {where} GROUP BY stance', params)}
        for key, _, name, labels in AXES:
            got = {r[0]: r[1] for r in con.execute(
                f'SELECT {key}, COUNT(*) FROM claims WHERE {where} GROUP BY {key}', params)}
            rows = [dict(label=l, code=code, count=got.get(l, 0)) for l, code, _ in labels]
            rows = [r for r in rows if r['count']]
            rows.sort(key=lambda r: -r['count'])
            out.append(dict(key=key, name=name, rows=rows))
    return dict(topic=topic, aspect=aspect, name=aspect_display(aspect) if aspect else 'All aspects',
                claims=n, stance=stance, axes=out)


FILTERS = ['aspect', 'stance'] + AXIS_KEYS


@app.get('/api/collection/{topic}/claims')
def claims(topic: str, aspect: str = '', stance: str = '', logical: str = '',
           verifiability: str = '', evidence: str = '', certainty: str = '',
           temporality: str = '', focus: str = '', q: str = '', added: str = '',
           limit: int = 25, offset: int = 0):
    check_topic(topic)
    values = dict(aspect=aspect, stance=stance, logical=logical, verifiability=verifiability,
                  evidence=evidence, certainty=certainty, temporality=temporality, focus=focus)
    where, params = ['c.topic=?'], [topic]
    for key in FILTERS:
        if values[key]:
            where.append(f'c.{key}=?')
            params.append(values[key])
    if q.strip():
        where.append('instr(lower(c.claim), lower(?)) > 0')
        params.append(q.strip())
    sql_where = ' AND '.join(where)
    limit = max(1, min(limit, 100))
    with db() as con:
        con.create_function('mix', 2, mix, deterministic=True)
        total = con.execute(f'SELECT COUNT(*) FROM claims c WHERE {sql_where}', params).fetchone()[0]
        rows = con.execute(
            f'SELECT c.*, v.title, v.origin, (c.video_id = ?) AS is_new FROM claims c '
            f'JOIN videos v USING(video_id) WHERE {sql_where} '
            # A fixed shuffle, so each page shows claims from many videos. No newest-first
            # order: visitors' videos join automatically, and the list must not reveal what
            # someone analyzed recently. A visitor's own just-added video (?added=) still
            # comes first for that visitor, in the order it was said.
            f'ORDER BY is_new DESC, CASE WHEN is_new THEN c.idx ELSE mix(c.video_id, c.idx) END, '
            f'c.video_id, c.idx LIMIT ? OFFSET ?',
            [added] + params + [limit, max(0, offset)]).fetchall()
    return dict(total=total, offset=offset, claims=[dict(r) for r in rows])


def mix(video_id, idx):
    """A stable pseudo-random sort key (the same order on every request and restart). At
    collection sizes of a few hundred thousand claims per topic this still takes well under a
    second; past that, store it as an indexed column."""
    return zlib.crc32(f'{video_id}:{idx}'.encode())


VIDEO_SORTS = {'claims': 'v.n_claims DESC, v.title COLLATE NOCASE',
               'title': 'v.title COLLATE NOCASE, v.video_id',
               'shortest': 'v.duration_seconds, v.title COLLATE NOCASE',
               'longest': 'v.duration_seconds DESC, v.title COLLATE NOCASE'}


@app.get('/api/collection/{topic}/videos')
def collection_videos(topic: str, q: str = '', sort: str = 'claims', limit: int = 12,
                      offset: int = 0):
    """All videos of a topic, for browsing and adding to one's set: each with its stance mix
    and its two largest aspects. Never ordered by date, so the list does not reveal which
    videos visitors analyzed recently."""
    check_topic(topic)
    where, params = ['v.topic=?'], [topic]
    if q.strip():
        where.append('instr(lower(v.title), lower(?)) > 0')
        params.append(q.strip())
    sql_where = ' AND '.join(where)
    order = VIDEO_SORTS.get(sort, VIDEO_SORTS['claims'])
    limit = max(1, min(limit, 50))
    with db() as con:
        total = con.execute(f'SELECT COUNT(*) FROM videos v WHERE {sql_where}', params).fetchone()[0]
        rows = [dict(r) for r in con.execute(
            f'SELECT v.video_id, v.title, v.duration_seconds, v.n_claims FROM videos v '
            f'WHERE {sql_where} ORDER BY {order} LIMIT ? OFFSET ?',
            params + [limit, max(0, offset)])]
        ids = [r['video_id'] for r in rows]
        stats = con.execute(
            f'SELECT video_id, aspect, stance, COUNT(*) n FROM claims WHERE video_id IN '
            f'({",".join("?" * len(ids))}) GROUP BY video_id, aspect, stance', ids).fetchall() if ids else []
    per = {vid: dict(stance=dict(Positive=0, Neutral=0, Negative=0), aspects={}) for vid in ids}
    for r in stats:
        p = per[r['video_id']]
        if r['stance'] in p['stance']:
            p['stance'][r['stance']] += r['n']
        if r['aspect']:
            p['aspects'][r['aspect']] = p['aspects'].get(r['aspect'], 0) + r['n']
    for r in rows:
        p, n = per[r['video_id']], r['n_claims'] or 0
        top = sorted(p['aspects'].items(), key=lambda kv: -kv[1])[:2]
        r.update(topic=topic, stance=p['stance'],
                 top_aspects=[dict(label=a, name=aspect_display(a), share=round(k / n, 3) if n else 0)
                              for a, k in top])
    return dict(total=total, offset=offset, videos=rows)


# ---------------------------------------------------------------- videos

def video_path(video_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise HTTPException(404, 'Unknown video')
    path = VIDEOS / f'{video_id}.json'
    if not path.exists():
        raise HTTPException(404, 'This video has not been analyzed.')
    return path


def benchmark_ids():
    name = load_config().get('excluded_ids_file')
    path = Path(name) if name else None
    if not path or not path.is_file():
        return set()
    return {line.split('#', 1)[0].strip() for line in path.read_text(encoding='utf-8').splitlines()
            if line.split('#', 1)[0].strip()}


@app.get('/api/video/{video_id}')
def video(video_id: str, request: Request):
    data = read_json(video_path(video_id))
    data['can_edit_collection'] = not is_public(request)
    data['in_collection'] = store.in_collection(video_id)
    data['benchmark'] = video_id in benchmark_ids()
    for c in data.get('claims', []):
        c['aspect_name'] = aspect_display(c['aspect']) if c.get('aspect') else None
    with db() as con:
        data['collection_videos'] = con.execute('SELECT COUNT(*) FROM videos WHERE topic=?',
                                                (data['topic'],)).fetchone()[0]
    return data


@app.get('/api/video/{video_id}/tuples.json')
def tuples(video_id: str):
    data = read_json(video_path(video_id))
    out = dict(video_id=data['video_id'], url=data.get('url'), title=data.get('title'),
               topic=data['topic'], duration_seconds=data.get('duration_seconds'),
               tuples=[dict(claim=c['claim'], aspect=c.get('aspect'), stance=c.get('stance'),
                            **{k: c.get(k) for k in AXIS_KEYS}, start_time=c.get('start_time'),
                            end_time=c.get('end_time'), source_statement=c.get('source_statement'))
                       for c in data.get('claims', [])],
               provenance=data.get('provenance'))
    return Response(json.dumps(out, ensure_ascii=False, indent=1), media_type='application/json',
                    headers={'Content-Disposition': f'attachment; filename="{video_id}_tuples.json"'})


class VideoRef(BaseModel):
    video_id: str


@app.post('/api/collection/add')
def add(ref: VideoRef, request: Request):
    if is_public(request):
        raise HTTPException(403, 'The shared collection is read-only in the public demo.')
    path = video_path(ref.video_id)
    data = read_json(path)
    if data.get('status') != 'done':
        raise HTTPException(409, 'The video is not finished yet.')
    if ref.video_id in benchmark_ids():
        raise HTTPException(409, 'This is one of the 60 benchmark videos, which are kept out of '
                                 'the collection.')
    if store.in_collection(ref.video_id):
        return dict(ok=True, topic=data['topic'], video_id=ref.video_id, already=True)
    data['in_collection'] = True
    data['added_at'] = now()
    save_json(path, data)
    store.add_video(data, origin=data.get('origin', 'live'))
    return dict(ok=True, topic=data['topic'], video_id=ref.video_id)


@app.post('/api/collection/remove')
def remove(ref: VideoRef, request: Request):
    if is_public(request):
        raise HTTPException(403, 'The shared collection is read-only in the public demo.')
    path = video_path(ref.video_id)
    data = read_json(path)
    if data.get('origin') != 'live':
        raise HTTPException(409, 'Only videos added from the live demo can be removed.')
    data['in_collection'] = False
    save_json(path, data)
    store.remove_video(ref.video_id)
    return dict(ok=True)


EXAMPLES = ROOT / 'data' / 'examples.json'


@app.get('/api/examples')
def examples():
    """Example videos chosen by the team (data/examples.json: {"videos": [ids]}). Visitors'
    own videos are never listed, so nobody sees what someone else analyzed."""
    ids = read_json(EXAMPLES).get('videos', []) if EXAMPLES.exists() else []
    out = []
    for vid in ids:
        path = VIDEOS / f'{vid}.json'
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) or not path.exists():
            continue
        d = read_json(path)
        if d.get('status') == 'done':
            out.append(dict(video_id=vid, title=d.get('title', ''), topic=d['topic'],
                            duration_seconds=d.get('duration_seconds'), claims=len(d.get('claims', []))))
    return out


@app.get('/api/set')
def video_set(ids: str = ''):
    """The visitor's set (video IDs kept in their browser): each finished video with its claims.
    Sets are small (up to 20 videos per topic), so the page aggregates them itself."""
    videos, missing = [], []
    for vid in list(dict.fromkeys(x for x in ids.split(',') if x))[:100]:  # up to 20 per topic
        path = VIDEOS / f'{vid}.json'
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) or not path.exists():
            missing.append(vid)
            continue
        d = read_json(path)
        if d.get('status') != 'done':
            missing.append(vid)
            continue
        videos.append(dict(
            video_id=vid, title=d.get('title', ''), topic=d['topic'], url=d.get('url'),
            duration_seconds=d.get('duration_seconds'),
            claims=[dict(idx=c['index'], claim=c['claim'], aspect=c.get('aspect'),
                         stance=c.get('stance'), start_time=c.get('start_time'),
                         **{k: c.get(k) for k in AXIS_KEYS}) for c in d.get('claims', [])]))
    return dict(videos=videos, missing=missing)


# ---------------------------------------------------------------- live jobs

class AnalyzeRequest(BaseModel):
    url: str
    topic: str = 'auto'


def active_job_for(video_id):
    """A queued or running live job for this video, if any."""
    for p in JOBS.glob('*.json'):
        try:
            other = read_json(p)
        except Exception:
            continue
        if other.get('video_id') == video_id and other.get('state') in ('queued', 'running'):
            return other['job_id']
    return None


def active_jobs():
    """Waiting or running jobs whose runner is alive (a crashed runner does not hold a slot).
    A job that is no longer active loses its requester's IP here, in case its runner ended
    without recording a final state (the runner drops it itself when it finishes normally)."""
    out = []
    for p in JOBS.glob('*.json'):
        try:
            other = read_json(p)
        except Exception:
            continue
        if other.get('state') in ('queued', 'running') and (
                runner_pid(other['job_id'], other) is not None or job_age(other) <= 30):
            out.append(other)
        elif 'visitor' in other:
            other.pop('visitor')
            save_json(p, other)
    return out


def job_age(data):
    try:
        from datetime import datetime, timezone
        return (datetime.now(timezone.utc) - datetime.fromisoformat(data['created_at'])).total_seconds()
    except (KeyError, ValueError):
        return 0


@app.post('/api/analyze')
def analyze(req: AnalyzeRequest, request: Request):
    try:
        video_id = parse_video_id(req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if req.topic not in ('auto',) + TOPICS:
        raise HTTPException(400, 'Unknown topic')
    # Duplicate: the same video (any link form: watch?v=, youtu.be, shorts, &t=...) was already
    # analyzed, live or by the collection run. Its saved result is shown; nothing is rerun.
    saved = VIDEOS / f'{video_id}.json'
    if saved.exists():
        data = read_json(saved)
        if data.get('status') == 'done':
            return dict(duplicate=True, video_id=video_id, title=data.get('title', ''),
                        topic=data['topic'], claims=len(data.get('claims', [])),
                        in_collection=store.in_collection(video_id))
    # The same video is being analyzed right now: follow that run instead of starting another.
    running = active_job_for(video_id)
    if running:
        return dict(job_id=running, already_running=True, video_id=video_id)
    # Caps, so a few visitors cannot tie up the shared GPU (analyses run one at a time).
    active = active_jobs()
    who = visitor(request)
    if sum(1 for j in active if j.get('visitor') == who) >= MAX_ACTIVE_PER_VISITOR:
        raise HTTPException(429, f'You already have {MAX_ACTIVE_PER_VISITOR} videos waiting or being '
                                 'analyzed; add more when some are done.')
    if len(active) >= MAX_ACTIVE_JOBS:
        raise HTTPException(429, 'The demo is busy right now. Please try again in a few minutes, or '
                                 'open one of the example videos.')
    job_id = uuid.uuid4().hex[:12]
    JOBS.mkdir(parents=True, exist_ok=True)
    save_json(JOBS / f'{job_id}.json', dict(job_id=job_id, url=req.url, topic_choice=req.topic,
                                            video_id=video_id, state='queued', created_at=now(),
                                            visitor=who, steps=[]))
    log = (ROOT / 'data' / 'jobs' / f'{job_id}.log').open('w')
    JOB_PROCS[job_id] = subprocess.Popen(
        [sys.executable, '-m', 'pipeline.run_video', req.url, '--topic', req.topic, '--job', job_id],
        cwd=ROOT, stdout=log, stderr=log, start_new_session=True)
    return dict(job_id=job_id, video_id=video_id)


JOB_PROCS = {}  # job id -> runner process started by this server


def runner_pid(job_id, data):
    """The live runner process of this job, checked by its command line, or None."""
    proc = JOB_PROCS.get(job_id)
    candidates = ([proc.pid] if proc is not None and proc.poll() is None else []) + \
        ([data['pid']] if data.get('pid') else [])
    for pid in candidates:
        try:
            cmd = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if b'pipeline.run_video' in cmd and job_id.encode() in cmd:
            return pid
    return None


@app.post('/api/jobs/{job_id}/cancel')
def cancel_job(job_id: str):
    """Stop button: the runner records "cancelled", ends its child processes and exits."""
    path = JOBS / f'{job_id}.json'
    if not re.fullmatch(r'[0-9a-f]{12}', job_id) or not path.exists():
        raise HTTPException(404, 'Unknown job')
    data = read_json(path)
    if data.get('state') not in ('queued', 'running'):
        return dict(ok=True, state=data.get('state'))
    pid = runner_pid(job_id, data)
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):  # up to 5 s for the runner to record it
                time.sleep(0.1)
                if read_json(path).get('state') not in ('queued', 'running'):
                    break
        except ProcessLookupError:
            pass
    data = read_json(path)
    if data.get('state') in ('queued', 'running'):  # the runner was already gone
        data.update(state='cancelled', error='Stopped by the visitor.', finished_at=now())
        for s in data.get('steps', []):
            if s.get('status') == 'running':
                s['status'] = 'stopped'
        save_json(path, data)
    JOB_PROCS.pop(job_id, None)
    return dict(ok=True, state='cancelled')


@app.get('/api/jobs/{job_id}')
def job(job_id: str):
    if not re.fullmatch(r'[0-9a-f]{12}', job_id) or not (JOBS / f'{job_id}.json').exists():
        raise HTTPException(404, 'Unknown job')
    data = read_json(JOBS / f'{job_id}.json')
    # A runner that died without recording an outcome (a crash, a server reboot) would leave
    # the page waiting forever; after a short grace period such a job is marked failed.
    if data.get('state') in ('queued', 'running') and runner_pid(job_id, data) is None:
        try:
            from datetime import datetime, timezone
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(data['created_at'])).total_seconds()
        except (KeyError, ValueError):
            age = 0
        if age > 30:
            data.update(state='failed', error='The analysis stopped unexpectedly. Please try again.',
                        finished_at=now())
            for s in data.get('steps', []):
                if s.get('status') == 'running':
                    s['status'] = 'failed'
            save_json(JOBS / f'{job_id}.json', data)
    if data.get('state') == 'queued':
        ahead = 0
        for p in JOBS.glob('*.json'):
            try:
                other = read_json(p)
            except Exception:
                continue
            if other.get('state') in ('queued', 'running') and other.get('created_at', '') < data['created_at']:
                ahead += 1
        data['ahead'] = ahead
    data = {k: v for k, v in data.items() if k not in ('visitor', 'pid')}  # private details
    return JSONResponse(data, headers={'Cache-Control': 'no-store'})
