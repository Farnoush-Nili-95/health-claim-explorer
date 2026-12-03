"""Analyze one YouTube video live: download -> Whisper -> topic + screening -> denoise ->
Dense X claims -> aspect/stance -> six axes. Steps the data-collection pipeline already did
for this video (transcript, screening decision, denoised sentences) are reused, not redone
(pipeline/reuse.py). Progress goes to data/jobs/<job>.json, which the
website polls; the result goes to data/videos/<id>.json (not yet in the collection: the
visitor adds it with "Add to collection").

    python -m pipeline.run_video URL [--topic auto|Ozempic|TRT|Collagen|Fasting] [--job ID]

Only one live job runs at a time; later ones wait in the queue.
"""
import argparse
import fcntl
import os
import signal
import sys
import tempfile
import threading
import uuid

from .build import build_video
from .common import (DATA, JOBS, LIVE_DIR, VIDEOS, Timer, load_config, log, now, read_json,
                     save_json)
from .denoise import denoise
from .media import (VideoRejected, YouTubeBlocked, cleanup, download, kill_children,
                    parse_video_id, transcribe)
from .screen import detect_topic, screen
from . import reuse
from .store import auto_add
from .taxonomy import TOPIC_NAMES, TOPICS

STEPS = [
    ('download', 'Download audio'),
    ('transcribe', 'Transcribe'),
    ('screen', 'Screen'),
    ('denoise', 'Denoise'),
    ('extract', 'Extract atomic claims'),
    ('aspect', 'Aspect and stance'),
    ('axes', 'Six pragmatic axes'),
]
SCREEN_REASONS = {
    'rejected_off_topic': 'The video is not about the selected topic.',
    'rejected_non_english': 'The video is not in English.',
    'no_usable_transcript': 'The video has no usable speech.',
    'needs_review': 'The screening could not decide whether this video is on topic.',
}


CURRENT = {'job': None, 'work': None, 'marker': None}


class Job:
    def __init__(self, job_id, url, topic_choice):
        self.path = JOBS / f'{job_id}.json'
        self.lock = threading.Lock()
        self.cancelled = False
        self.data = read_json(self.path) if self.path.exists() else {}
        try:
            video_id = self.data.get('video_id') or parse_video_id(url)
        except ValueError:
            video_id = None
        self.data.update(job_id=job_id, url=url, topic_choice=topic_choice,
                         state=self.data.get('state', 'queued'),
                         created_at=self.data.get('created_at', now()),
                         steps=[dict(key=k, name=n, status='waiting', detail='') for k, n in STEPS],
                         claims_so_far=[], error='', video_id=video_id, title='', topic=None)
        self.save()

    def save(self):
        with self.lock:
            if self.cancelled and self.data.get('state') != 'cancelled':
                return  # a labeling thread must not overwrite the final "stopped" state
            self.data['updated_at'] = now()
            if self.data.get('state') not in ('queued', 'running'):
                # The requester's IP is only needed to cap concurrent jobs per visitor; it is
                # dropped as soon as the job ends (privacy).
                self.data.pop('visitor', None)
            save_json(self.path, self.data)


    def step(self, key, status=None, detail=None, seconds=None):
        for s in self.data['steps']:
            if s['key'] == key:
                if status:
                    s['status'] = status
                if detail is not None:
                    s['detail'] = detail
                if seconds is not None:
                    s['seconds'] = seconds
        self.save()

    def finish(self, state, error=''):
        self.data.update(state=state, error=error, finished_at=now())
        for s in self.data['steps']:
            if s['status'] == 'running':
                s['status'] = 'failed' if state == 'failed' else 'stopped'
        self.save()


def stop_requested(signum, frame):
    """SIGTERM from the website's Stop button: record it, end child processes, exit at once.
    In-flight model requests are dropped with the process."""
    job = CURRENT['job']
    if job is not None:
        job.lock.acquire(timeout=5)
        job.cancelled = True
        job.data.update(state='cancelled', error='Stopped by the visitor.', finished_at=now())
        for s in job.data.get('steps', []):
            if s['status'] in ('running',):
                s['status'] = 'stopped'
        job.data['updated_at'] = now()
        save_json(job.path, job.data)
    kill_children()
    if CURRENT['work']:
        cleanup(CURRENT['work'])
    if CURRENT['marker']:
        CURRENT['marker'].unlink(missing_ok=True)
    os._exit(0)


def analyze(c, job, url, topic_choice):
    video_id = parse_video_id(url)
    job.data['video_id'] = video_id
    job.save()

    # Checked again here (the website checks on submit) because the collection run or another
    # job may have finished this video while this job waited in the queue.
    cached = VIDEOS / f'{video_id}.json'
    if cached.exists() and read_json(cached).get('status') == 'done':
        video = read_json(cached)
        job.data.update(title=video.get('title', ''), topic=video['topic'], duplicate=True)
        for key, _ in STEPS:
            job.step(key, 'done', 'already analyzed earlier')
        return 'done'

    # Whatever the dataset pipeline already has for this video is used as is (pipeline/reuse.py).
    rows = reuse.records(c, video_id)
    result, meta = reuse.transcript(rows)
    reused = job.data['reused'] = []  # what was taken from the dataset pipeline
    if result is not None:
        limit = int(c['max_video_seconds'])
        if (meta.get('duration_seconds') or 0) > limit:
            raise VideoRejected(f'The demo analyzes videos up to {limit // 60} minutes; this one is '
                                f'{int(meta["duration_seconds"]) // 60} minutes long.')
        job.data['title'] = meta['title']
        segments = result['segments']
        job.step('download', 'done', 'not needed: our dataset pipeline already has this video', 0)
        job.step('transcribe', 'done', f'Whisper {c["whisper_model"]} transcript from our dataset pipeline · '
                 f'{len(segments)} segments · language: {result.get("language", "?")}', 0)
        reused.append('transcript')
    else:
        work = tempfile.mkdtemp(prefix='naacl_demo_')
        CURRENT['work'] = work
        try:
            t = Timer()
            job.step('download', 'running', 'yt-dlp')
            wav, meta = download(c, video_id, work)
            job.data['title'] = meta['title']
            minutes = int((meta.get('duration_seconds') or 0) // 60)
            seconds = int((meta.get('duration_seconds') or 0) % 60)
            job.step('download', 'done', f'yt-dlp · {minutes}:{seconds:02d} of audio', t.seconds())

            t = Timer()
            job.step('transcribe', 'running', f'Whisper {c["whisper_model"]}')
            result = transcribe(c, wav)
            segments = result.get('segments') or []
            job.step('transcribe', 'done', f'Whisper {c["whisper_model"]} · {len(segments)} segments · '
                     f'language: {result.get("language", "?")}', t.seconds())
        finally:
            cleanup(work)
            CURRENT['work'] = None

    t = Timer()
    job.step('screen', 'running', 'checking topic, language and content')
    text = result.get('text', '')
    kept = reuse.kept_topics(rows)
    if topic_choice in TOPICS:
        topic, why = topic_choice, 'chosen by the visitor'
    elif len(kept) == 1:
        topic, why = kept[0], 'kept for this topic by the dataset pipeline\'s screening'
    else:
        topic, why = detect_topic(c, meta['title'], text)
    if topic is None:
        job.step('screen', 'failed', f'Not one of the four topics ({why})', t.seconds())
        job.data['rejected_reason'] = ('This video does not seem to be about Ozempic/GLP-1 drugs, TRT, '
                                       'collagen or intermittent fasting.')
        return 'rejected'
    job.data['topic'] = topic
    status, reason = reuse.decision(rows, topic)
    if status:
        reused.append('screening')
        source = ' (the dataset pipeline\'s screening)'
    else:
        status, reason, _ = screen(c, topic, meta['title'], text, result.get('language'))
        source = ''
    if status != 'kept':
        job.step('screen', 'failed', f'{TOPIC_NAMES[topic]} · {SCREEN_REASONS.get(status, reason)}{source}',
                 t.seconds())
        job.data['rejected_reason'] = SCREEN_REASONS.get(status, reason)
        return 'rejected'
    job.step('screen', 'done', f'Topic: {TOPIC_NAMES[topic]} · English · on topic{source}', t.seconds())

    t = Timer()
    cleaned = reuse.denoised(c, topic, video_id)
    if cleaned:
        reused.append('denoising')
        job.step('denoise', 'done', f'{len(cleaned["sentences"])} sentences with timestamps, '
                 f'denoised earlier by our dataset pipeline', 0)
    else:
        job.step('denoise', 'running', 'fixing spelling, medical terms and punctuation')
        cleaned = denoise(c, topic, segments,
                          progress=lambda i, n: job.step('denoise', detail=f'chunk {i} of {n}'))
        job.step('denoise', 'done', f'{len(cleaned["sentences"])} sentences with timestamps', t.seconds())
    job.save()

    video = dict(video_id=video_id, topic=topic, title=meta['title'], url=meta['url'],
                 channel=meta.get('channel', ''), channel_id=meta.get('channel_id', ''),
                 published_at=meta.get('published_at', ''),
                 duration_seconds=meta.get('duration_seconds') or result.get('duration_seconds'),
                 language=result.get('language', ''), origin='live', in_collection=False,
                 sentences=cleaned['sentences'], status='running',
                 provenance=dict(source='live demo run', whisper_model=c['whisper_model'],
                                 denoise_status=cleaned['status'], topic_reason=why,
                                 reused_from_dataset_pipeline=reused,
                                 transcript_file=meta.get('transcript_file'),
                                 denoised_file=cleaned.get('file')))
    timers = {}

    def progress(stage, done, total, preview=None):
        if stage not in timers:
            timers[stage] = Timer()
            job.step(stage, 'running')
        if stage == 'extract':
            if preview is not None:
                job.data['claims_so_far'] = [dict(claim=text, start_time=start) for start, text in preview]
            job.step('extract', detail=f'Dense X propositions · {done} so far')
            if total is not None:
                job.data['claims_so_far'] = [dict(claim=x['claim'], start_time=x['start_time'])
                                             for x in video.get('claims', [])]
                job.step('extract', 'done', f'Dense X propositions · {done} claims',
                         timers['extract'].seconds())
        else:
            detail = {'aspect': 'Aspect list for the topic · 8 claims per call',
                      'axes': 'Each claim with the 2 claims before and after it'}[stage]
            job.step(stage, detail=f'{detail} · {done} of {total}')
            if done == total:
                job.step(stage, 'done', f'{detail} · {total} claims', timers[stage].seconds())

    build_video(c, video, progress=progress, label_workers=3)
    for key in ('extract', 'aspect', 'axes'):  # a video with no claims never reports these
        job.step(key, 'done')
    video['analyzed_at'] = now()
    save_json(VIDEOS / f'{video_id}.json', video)
    if auto_add(c, video, VIDEOS / f'{video_id}.json'):
        log(f'{video_id}: added to the {topic} collection')
    return 'done'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('url')
    p.add_argument('--topic', default='auto', choices=['auto'] + list(TOPICS))
    p.add_argument('--job', default=None)
    args = p.parse_args()
    c = load_config()
    JOBS.mkdir(parents=True, exist_ok=True)
    job = Job(args.job or uuid.uuid4().hex[:12], args.url, args.topic)
    if job.data.get('state') == 'cancelled':  # stopped before it even started
        return
    job.data['pid'] = os.getpid()
    job.save()
    CURRENT['job'] = job
    signal.signal(signal.SIGTERM, stop_requested)
    # While this job waits or runs, background work (the collection build, the re-screening)
    # pauses before its model calls: see common.live_active().
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    marker = CURRENT['marker'] = LIVE_DIR / job.data['job_id']
    marker.write_text(str(os.getpid()))
    try:
        with (DATA / '.live.lock').open('a+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # one live video at a time; others wait here
            job.data['state'] = 'running'
            job.data['started_at'] = now()
            job.save()
            try:
                state = analyze(c, job, args.url, args.topic)
                job.finish(state)
            except (VideoRejected, YouTubeBlocked, ValueError) as exc:
                job.data['rejected_reason'] = str(exc)
                job.finish('rejected' if not isinstance(exc, YouTubeBlocked) else 'failed', str(exc))
            except Exception as exc:
                log(f'job {job.data["job_id"]} failed: {type(exc).__name__}: {exc}')
                job.finish('failed', f'{type(exc).__name__}: {str(exc)[:300]}')
    finally:
        marker.unlink(missing_ok=True)
    print(job.path)


if __name__ == '__main__':
    sys.exit(main())
