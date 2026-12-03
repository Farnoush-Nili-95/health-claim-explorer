"""The collection: one JSON file per video (data/videos/<id>.json) plus a SQLite index
(data/collection.sqlite3) that the website queries. The JSON files are the record; the
index can be rebuilt from them at any time (`python -m pipeline.store rebuild`).

Adding a video only inserts that video's rows. Nothing else is recomputed: the aspect lists
are fixed per topic and the six axes are the same for every topic.
"""
import json
import sqlite3
import sys
from pathlib import Path
from contextlib import closing

from .common import DATA, VIDEOS, now, read_json, save_json
from .taxonomy import AXIS_KEYS

DB = DATA / 'collection.sqlite3'
SCHEMA = f'''
CREATE TABLE IF NOT EXISTS videos(
    video_id TEXT PRIMARY KEY, topic TEXT NOT NULL, title TEXT, url TEXT, channel_id TEXT,
    published_at TEXT, duration_seconds REAL, n_claims INTEGER, origin TEXT, added_at TEXT);
CREATE TABLE IF NOT EXISTS claims(
    video_id TEXT NOT NULL, idx INTEGER NOT NULL, topic TEXT NOT NULL, claim TEXT NOT NULL,
    aspect TEXT, stance TEXT, {", ".join(f"{k} TEXT" for k in AXIS_KEYS)},
    start_time REAL, end_time REAL, PRIMARY KEY(video_id, idx));
CREATE INDEX IF NOT EXISTS claims_topic_aspect ON claims(topic, aspect);
CREATE INDEX IF NOT EXISTS videos_topic ON videos(topic, added_at);
'''


def connect(readonly=False):
    DATA.mkdir(parents=True, exist_ok=True)
    if readonly:
        if not DB.exists():
            init()
        db = sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True, timeout=30,
                             check_same_thread=False)
    else:
        db = sqlite3.connect(DB, timeout=30, check_same_thread=False)
        db.execute('PRAGMA journal_mode=WAL')
    db.row_factory = sqlite3.Row
    return db


def init():
    with closing(connect()) as db, db:
        db.executescript(SCHEMA)


def add_video(video, origin=None):
    """Insert or replace one finished video (a video JSON dict)."""
    init()
    origin = origin or video.get('origin', 'collection')
    claims = [c for c in video['claims']]
    with closing(connect()) as db, db:
        db.execute('DELETE FROM claims WHERE video_id=?', (video['video_id'],))
        db.execute('INSERT OR REPLACE INTO videos VALUES(?,?,?,?,?,?,?,?,?,?)', (
            video['video_id'], video['topic'], video.get('title'), video.get('url'),
            video.get('channel_id'), video.get('published_at'), video.get('duration_seconds'),
            len(claims), origin, video.get('added_at') or now()))
        db.executemany(
            f'INSERT INTO claims VALUES(?,?,?,?,?,?,{",".join("?" * len(AXIS_KEYS))},?,?)',
            [(video['video_id'], c['index'], video['topic'], c['claim'], c.get('aspect'),
              c.get('stance'), *[c.get(k) for k in AXIS_KEYS], c.get('start_time'),
              c.get('end_time')) for c in claims])


def complete(video):
    """A video counts as fully analyzed: finished, with claims, and every claim fully labeled."""
    claims = video.get('claims') or []
    return (video.get('status') == 'done' and bool(claims)
            and all(c.get('aspect') and c.get('stance') and all(c.get(k) for k in AXIS_KEYS) for c in claims))


def benchmark_ids(c):
    path = Path(c['excluded_ids_file']) if c.get('excluded_ids_file') else None
    if not path or not path.is_file():
        return set()
    return {line.split('#', 1)[0].strip() for line in path.read_text(encoding='utf-8').splitlines()
            if line.split('#', 1)[0].strip()}


def auto_add(c, video, path):
    """Add a finished live video to the collection (every fully analyzed video joins it).
    Videos listed in excluded_ids_file (the evaluation benchmark) stay out. Returns True when added."""
    if video.get('in_collection') or not complete(video) or video['video_id'] in benchmark_ids(c):
        return False
    video.update(in_collection=True, added_at=now())
    save_json(path, video)
    add_video(video, origin=video.get('origin', 'live'))
    return True


def remove_video(video_id):
    init()
    with closing(connect()) as db, db:
        db.execute('DELETE FROM claims WHERE video_id=?', (video_id,))
        db.execute('DELETE FROM videos WHERE video_id=?', (video_id,))


def in_collection(video_id):
    init()
    with closing(connect(readonly=True)) as db:
        return db.execute('SELECT 1 FROM videos WHERE video_id=?', (video_id,)).fetchone() is not None


def rebuild():
    """Rebuild the index from data/videos/*.json (finished collection videos only)."""
    if DB.exists():
        DB.unlink()
    init()
    n = 0
    for path in sorted(VIDEOS.glob('*.json')):
        video = read_json(path)
        if video.get('status') == 'done' and video.get('in_collection'):
            add_video(video)
            n += 1
    print(f'{n} videos indexed into {DB}')


if __name__ == '__main__':
    if sys.argv[1:] == ['rebuild']:
        rebuild()
    else:
        print('usage: python -m pipeline.store rebuild')
