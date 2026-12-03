"""From denoised sentences to a finished video record: claims, labels and summary numbers.
Used by both the collection run and the live single-video run."""
import threading
from collections import Counter

from .common import Timer, now
from .extract import extract_claims, prompt_hash as densex_hash
from .label import label_aspects, label_axes, prompt_hashes
from .taxonomy import AXIS_KEYS

PIPELINE_VERSION = '1.0.0'


def summarize(video):
    claims = video['claims']
    minutes = (video.get('duration_seconds') or 0) / 60
    return dict(
        claims=len(claims),
        claims_per_minute=round(len(claims) / minutes, 2) if minutes else None,
        aspects_used=len({c['aspect'] for c in claims if c.get('aspect')}),
        stance=dict(Counter(c.get('stance') or 'Unlabeled' for c in claims)),
        failed_labels=sum(1 for c in claims if c.get('label_error')))


def build_video(c, video, progress=None, label_workers=1):
    """video: dict with video_id, topic, title, duration_seconds, sentences[...].
    Adds claims (with labels), stats and provenance. progress(stage, done, total) is optional."""
    say = progress or (lambda *a, **k: None)
    times = video.setdefault('stage_seconds', {})

    t = Timer()
    say('extract', 0, None)
    claims = extract_claims(c, video.get('title', ''), video['sentences'],
                            progress=lambda found: say('extract', len(found), None, preview=found))
    times['extract'] = t.seconds()
    video['claims'] = claims
    say('extract', len(claims), len(claims))

    t = Timer()
    done = [0]
    lock = threading.Lock()

    def step(name, total):
        def inc(n):
            with lock:
                done[0] += n
                say(name, done[0], total)
        return inc

    say('aspect', 0, len(claims))
    label_aspects(c, video['topic'], claims, workers=label_workers,
                  progress=step('aspect', len(claims)))
    times['aspect'] = t.seconds()

    t = Timer()
    done[0] = 0
    say('axes', 0, len(claims))
    label_axes(c, video['topic'], claims, workers=label_workers, progress=step('axes', len(claims)))
    times['axes'] = t.seconds()

    for claim in claims:
        for key in AXIS_KEYS:
            claim.setdefault(key, None)
    video['stats'] = summarize(video)
    video['status'] = 'done'
    video['finished_at'] = now()
    video.setdefault('provenance', {}).update(
        pipeline_version=PIPELINE_VERSION, llm_model=c['llm_model'],
        enable_thinking=c['enable_thinking'], densex_prompt=densex_hash(),
        densex_window_sentences=c['densex_window_sentences'],
        densex_context_sentences=c['densex_context_sentences'],
        aspect_batch_size=c['aspect_batch_size'], axes_context_claims=c['axes_context_claims'],
        label_prompts=prompt_hashes())
    return video
