"""Build the collection from the videos that are already transcribed, screened and denoised
(collection_denoised_dir in config.json, made by our data-collection pipeline). Each video gets Dense X claims and the paper's labels,
is saved to data/videos/<id>.json and is added to the collection index.

Videos are taken in a fixed random order, round-robin over the four topics, so whatever is
finished at any moment is a balanced random sample. The run resumes where it stopped.

    python -m pipeline.run_collection run [--per-topic N] [--workers 2]
    python -m pipeline.run_collection status

Ctrl+C stops after the videos in progress (a second Ctrl+C stops at once).
"""
import argparse
import itertools
import random
import signal
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .build import build_video
from .common import (BACKGROUND, DATA, STOP, VIDEOS, Stopped, Timer, load_config, log, now,
                     read_json, save_json)
from .store import add_video
from .taxonomy import TOPICS

ERRORS = DATA / 'collection_errors.jsonl'


def excluded_ids(c):
    ids = set()
    path = Path(c['excluded_ids_file']) if c.get('excluded_ids_file') else None
    if not path or not path.is_file():
        return ids
    for line in path.read_text(encoding='utf-8').splitlines():
        value = line.split('#', 1)[0].strip()
        if value:
            ids.add(value)
    return ids


def sources(c):
    """Denoised videos per topic that the pipeline's screening still keeps, in a fixed
    random order. (A video re-labeled off-topic later is left out even if its denoised file
    still exists.) Needs collection_denoised_dir and extractor_output_dir in config.json."""
    from .remove_off_topic import kept_ids
    skip = excluded_ids(c)
    if not c.get('collection_denoised_dir') or not c.get('extractor_output_dir'):
        raise SystemExit('Set collection_denoised_dir and extractor_output_dir in config.json.')
    root = Path(c['collection_denoised_dir'])
    out = {}
    for topic in TOPICS:
        kept = kept_ids(c, topic)
        files = sorted(p for p in (root / topic).glob('*.json') if p.stem not in skip and p.stem in kept)
        random.Random(f'naacl-demo-{topic}').shuffle(files)
        out[topic] = files
    return out


def done_ids():
    return {p.stem for p in VIDEOS.glob('*.json')}


def from_denoised(path, topic):
    d = read_json(path)
    return dict(video_id=d['video_id'], topic=topic, title=d.get('title', ''),
                url=d.get('url') or f'https://www.youtube.com/watch?v={d["video_id"]}',
                channel_id=d.get('channel_id', ''), published_at=d.get('published_at', ''),
                duration_seconds=d.get('duration_seconds'), language=d.get('whisper_language', ''),
                origin='collection', in_collection=True,
                sentences=[dict(index=s['index'], text=s['text'], start=s['start'], end=s['end'])
                           for s in d.get('sentences', [])],
                provenance=dict(source='data-collection pipeline (Whisper base, screening, denoising)',
                                denoised_file=str(path), denoiser=d.get('provenance', {}),
                                denoise_status=d.get('status')))


def run(args):
    BACKGROUND.set()  # yield to visitors' live analyses (common.yield_to_live)
    c = load_config()
    by_topic = sources(c)
    finished = done_ids()
    queue = []
    for topic in TOPICS:
        todo = [p for p in by_topic[topic] if p.stem not in finished]
        have = sum(1 for p in by_topic[topic] if p.stem in finished)
        if args.per_topic:
            todo = todo[:max(0, args.per_topic - have)]
        queue.append([(topic, p) for p in todo])
    queue = [x for batch in itertools.zip_longest(*queue) for x in batch if x]
    log(f'{len(queue)} videos to process ({len(finished)} already done), {args.workers} workers')

    def one(item):
        topic, path = item
        if STOP.is_set():
            return 'stopped'
        # Duplicates: a video may have been finished since the queue was built (analyzed live,
        # or listed under a second topic; 17 of the 8,052 denoised videos are). Never redo it.
        saved = VIDEOS / f'{path.stem}.json'
        if saved.exists():
            video = read_json(saved)
            if video.get('status') == 'done' and not video.get('in_collection') and video['topic'] == topic:
                video.update(in_collection=True, added_at=now())
                save_json(saved, video)
                add_video(video)
                log(f'{topic} {path.stem}: already analyzed live; added that result')
                return 'reused'
            return 'duplicate'
        timer = Timer()
        seen = set()

        def stage(name, done, total, preview=None):
            if name not in seen:
                seen.add(name)
                log(f'{topic} {path.stem}: {name} ({timer.seconds()} s)')

        try:
            video = from_denoised(path, topic)
            if not video['sentences']:
                raise ValueError('No sentences.')
            log(f'{topic} {path.stem}: start, {len(video["sentences"])} sentences')
            build_video(c, video, progress=stage)
            video['added_at'] = now()
            save_json(VIDEOS / f'{video["video_id"]}.json', video)
            add_video(video)
            s = video['stats']
            log(f'{topic} {video["video_id"]}: {s["claims"]} claims, {s["failed_labels"]} failed '
                f'labels, {timer.seconds()} s')
            return 'ok'
        except Stopped:
            return 'stopped'
        except Exception as exc:
            message = f'{type(exc).__name__}: {str(exc)[:500]}'
            log(f'{topic} {path.stem}: ERROR {message}')
            with ERRORS.open('a', encoding='utf-8') as f:
                import json
                f.write(json.dumps(dict(at=now(), video_id=path.stem, topic=topic, error=message)) + '\n')
            return 'error'

    def interrupt(signum, frame):
        if STOP.is_set():
            raise KeyboardInterrupt
        log('Stopping after the videos in progress (Ctrl+C again to stop now).')
        STOP.set()

    signal.signal(signal.SIGINT, interrupt)
    counts = Counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for outcome in pool.map(one, queue):
            counts[outcome] += 1
    log(f'finished: {dict(counts)}')


def status(args):
    c = load_config()
    by_topic = sources(c)
    finished = done_ids()
    for topic in TOPICS:
        n = sum(1 for p in by_topic[topic] if p.stem in finished)
        print(f'{topic:9s} {n:5d} done of {len(by_topic[topic]):5d} denoised')
    if ERRORS.exists():
        print(f'errors logged: {sum(1 for _ in ERRORS.open())} ({ERRORS})')


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--per-topic', type=int, default=0, help='stop at N videos per topic (0 = all)')
    r.add_argument('--workers', type=int, default=None)
    sub.add_parser('status')
    args = p.parse_args()
    if args.cmd == 'run':
        args.workers = args.workers or load_config()['collection_workers']
        run(args)
    else:
        status(args)


if __name__ == '__main__':
    sys.exit(main())
