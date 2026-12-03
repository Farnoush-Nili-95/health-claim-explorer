"""What an offline data-collection pipeline already has for a video, so a live analysis can
skip those steps. Optional: with extractor_output_dir and collection_denoised_dir empty in
config.json, nothing is reused.

- The Whisper transcript (<extractor_output_dir>/<topic>/transcripts/<id>.json): same
  model (Whisper base) and format as a live run, so download and transcription are skipped.
- The screening decision per topic (status.sqlite3). A final decision for the video's topic
  is used as is.
- The denoised sentences (<collection_denoised_dir>/<topic>/<id>.json), made with the same prompt and
  settings as pipeline/denoise.py. Only used for the same topic, because the denoising prompt
  names the topic's terms.

Everything here is read-only.
"""
import json
import sqlite3
from pathlib import Path

from .common import read_json
from .taxonomy import TOPICS

# Screening outcomes that are a decision about the video (others, such as 'pending', 'error'
# or 'llm_no_valid_response', mean the pipeline has not decided).
DECIDED = {'kept', 'rejected_off_topic', 'rejected_non_english', 'no_usable_transcript',
           'needs_review'}


def records(c, video_id):
    """{topic: status row} for every topic whose pipeline has seen this video."""
    out = {}
    if not c.get('extractor_output_dir'):
        return out
    for topic in TOPICS:
        path = Path(c['extractor_output_dir']) / topic / 'status.sqlite3'
        if not path.exists():
            continue
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
        try:
            row = db.execute('SELECT data FROM videos WHERE id=?', (video_id,)).fetchone()
        finally:
            db.close()
        if row:
            out[topic] = json.loads(row[0])
    return out


def transcript(rows):
    """(Whisper result, metadata) from the first topic that has a transcript, or (None, None).
    The result has the keys a live transcription has: text, segments, language,
    duration_seconds."""
    for topic, row in rows.items():
        path = row.get('transcript_json')
        if not path or not Path(path).exists():
            continue
        result = read_json(Path(path))
        if not result.get('segments'):
            continue
        duration = row.get('duration_seconds') or (result.get('source') or {}).get('duration_seconds')
        result['duration_seconds'] = duration
        result.setdefault('language', row.get('language', ''))
        m = row.get('metadata') or {}
        meta = dict(title=m.get('title', ''), url=m.get('url') or f'https://www.youtube.com/watch?v={row["video_id"]}',
                    channel='', channel_id=m.get('channel_id', ''), published_at=m.get('published_at', ''),
                    duration_seconds=duration, transcript_file=path, transcript_topic=topic)
        return result, meta
    return None, None


def kept_topics(rows):
    return [t for t, row in rows.items() if row.get('status') == 'kept']


def decision(rows, topic):
    """(status, reason) of the pipeline's screening for this topic, or (None, None)."""
    row = rows.get(topic)
    if row and row.get('status') in DECIDED:
        return row['status'], row.get('reason', '')
    return None, None


def denoised(c, topic, video_id):
    """The denoised sentences for this topic, or None."""
    if not c.get('collection_denoised_dir'):
        return None
    path = Path(c['collection_denoised_dir']) / topic / f'{video_id}.json'
    if not path.exists():
        return None
    d = read_json(path)
    sentences = [dict(index=s['index'], text=s['text'], start=s['start'], end=s['end'])
                 for s in d.get('sentences', [])]
    if not sentences:
        return None
    return dict(sentences=sentences, status=d.get('status'), file=str(path))
