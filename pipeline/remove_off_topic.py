"""Remove from the demo the videos the data pipeline no longer keeps.

The data pipeline's screening (<extractor_output_dir>/<topic>/status.sqlite3) is the record
of which videos belong to a topic. When it re-labels a video, this script:
- removes the video from the collection index (data/collection.sqlite3),
- moves its result file to data/removed_off_topic/ (kept for reference, never shown),
- drops it from data/examples.json.
Videos the pipeline never saw (submitted live by visitors) are left alone; they went through
the live screening.

    python -m pipeline.remove_off_topic [--dry-run]
"""
import argparse
import json
import shutil
import sqlite3
from pathlib import Path

from .common import DATA, VIDEOS, load_config, log, read_json, save_json
from .store import remove_video
from .taxonomy import TOPICS

REMOVED = DATA / 'removed_off_topic'
# Screening outcomes that take a video out (anything not yet screened, e.g. 'pending', stays).
REJECTED = {'rejected_off_topic', 'needs_review', 'rejected_non_english', 'no_usable_transcript'}


def pipeline_status(c):
    """{video_id: (topic, status)} from the pipeline's screening records (read-only)."""
    out = {}
    if not c.get('extractor_output_dir'):
        return out
    for topic in TOPICS:
        path = Path(c['extractor_output_dir']) / topic / 'status.sqlite3'
        if not path.exists():
            continue
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
        try:
            for (data,) in db.execute('SELECT data FROM videos'):
                row = json.loads(data)
                out.setdefault(row['video_id'], {})[topic] = (row.get('status'), row.get('reason', ''))
        finally:
            db.close()
    return out


def kept_ids(c, topic):
    path = Path(c['extractor_output_dir']) / topic / 'status.sqlite3'
    if not c.get('extractor_output_dir') or not path.exists():
        return set()
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
    try:
        return {json.loads(d)['video_id'] for (d,) in db.execute('SELECT data FROM videos')
                if json.loads(d).get('status') == 'kept'}
    finally:
        db.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args()
    c = load_config()
    status = pipeline_status(c)
    removed = []
    for path in sorted(VIDEOS.glob('*.json')):
        video = read_json(path)
        vid, topic = video['video_id'], video.get('topic')
        rec = status.get(vid, {}).get(topic)
        if rec is None or rec[0] not in REJECTED:
            continue  # unknown to the pipeline, still kept, or not screened yet (pending)
        removed.append((vid, topic, rec[0], rec[1][:160], video.get('title', '')[:70]))
        if not args.dry_run:
            remove_video(vid)
            REMOVED.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(REMOVED / path.name))
    ex_path = DATA / 'examples.json'
    if ex_path.exists() and removed and not args.dry_run:
        ex = read_json(ex_path)
        gone = {r[0] for r in removed}
        dropped = [v for v in ex.get('videos', []) if v in gone]
        if dropped:
            ex['videos'] = [v for v in ex['videos'] if v not in gone]
            save_json(ex_path, ex)
            log(f'examples.json: dropped {dropped}')
    for r in removed:
        log(f'{"would remove" if args.dry_run else "removed"} {r[1]} {r[0]} ({r[2]}): {r[4]} | {r[3]}')
    log(f'{len(removed)} videos {"would be " if args.dry_run else ""}removed from the demo')


if __name__ == '__main__':
    main()
