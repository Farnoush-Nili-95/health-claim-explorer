"""End-to-end check of the demo pipeline on the benchmark.

The labeling evaluation (eval_labels.py) labels the HUMAN claims. The demo labels its OWN
extracted claims. This script measures what a visitor actually gets:
  1. take the demo extractor's claims for each benchmark video (Dense X P2/80, run on the
     benchmark's denoised text; folder --extracted with claims/<id>.json and judge/<id>.json);
  2. label them with the demo labelers, exactly as a live run does (aspect/stance batches of 8,
     six axes with +-2 extracted claims of context);
  3. for every human claim, take the extracted claim the judge matched to it (judge v1, field
     "best") and compare its labels with the human labels.
Reported next to it: the demo labelers on the human claims themselves (run qwen36_paper_prompts,
same reworded TRT wording as the extraction gold), on the same human claims.

    python -m eval.end_to_end run --extracted DIR    # labels, resumable (results/e2e_densex/<topic>/<id>.json)
    python -m eval.end_to_end score --extracted DIR  # writes results/e2e_densex/summary.md
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pipeline.common import BACKGROUND, log, read_json, save_json, load_config, Timer
from pipeline.label import label_aspects, label_axes
from pipeline.taxonomy import AXES
from eval.eval_labels import load_benchmark, OUT

ROOT = OUT / 'e2e_densex'
ON_GOLD = OUT / 'qwen36_paper_prompts'
FIELDS = ['aspect', 'stance'] + [a[0] for a in AXES]
NAMES = {'aspect': 'Aspect', 'stance': 'Stance', **{a[0]: a[2] for a in AXES}}


def run(args):
    BACKGROUND.set()  # visitors' live analyses go first
    bench = load_benchmark('modified')
    jobs = [(t, vid) for t in bench for vid in bench[t]]

    def one(job):
        topic, vid = job
        path = ROOT / topic / f'{vid}.json'
        if path.exists():
            return
        src = Path(args.extracted) / 'claims' / f'{vid}.json'
        if not src.exists():
            log(f'{vid}: no extracted claims, skipped')
            return
        timer = Timer()
        claims = [dict(claim=x['claim'], sentences=x.get('sentences')) for x in read_json(src)['claims']]
        label_aspects(load_config(), topic, claims)
        label_axes(load_config(), topic, claims, workers=args.axis_workers)
        save_json(path, dict(topic=topic, video_id=vid, seconds=timer.seconds(), claims=claims))
        log(f'{topic} {vid}: {len(claims)} extracted claims labeled in {timer.seconds()} s')

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(one, jobs))
    log('done')


def score(args):
    bench = load_benchmark('modified')
    pairs = {f: dict(e2e=[], gold=[]) for f in FIELDS}
    n_gold = n_found = videos = 0
    for topic, vids in bench.items():
        for vid, rows in vids.items():
            path, judge = ROOT / topic / f'{vid}.json', Path(args.extracted) / 'judge' / f'{vid}.json'
            on_gold = ON_GOLD / topic / f'{vid}.json'
            if not (path.exists() and judge.exists() and on_gold.exists()):
                continue
            videos += 1
            extracted = read_json(path)['claims']
            entries = read_json(judge)
            labeled_gold = read_json(on_gold)['claims']
            assert len(entries) == len(rows) == len(labeled_gold), vid
            for row, entry, lg in zip(rows, entries, labeled_gold):
                n_gold += 1
                best = entry.get('best') or 0
                if best:
                    n_found += 1
                for f in FIELDS:
                    g = row['gold'].get(f)
                    if not g:
                        continue
                    # end to end: a human claim with no matching extracted claim counts as wrong
                    pred = extracted[best - 1].get(f) if best else None
                    pairs[f]['e2e'].append((g, pred or 'MISSING', bool(best)))
                    pairs[f]['gold'].append((g, lg.get(f) or 'FAILED', bool(best)))

    def acc(ps, matched_only):
        ps = [(a, b) for a, b, m in ps if m or not matched_only]
        return 100 * sum(a == b for a, b in ps) / max(len(ps), 1), len(ps)

    lines = ['# End to end: demo labels on its own extracted claims vs the human labels', '',
             f'{videos} videos, {n_gold} human claims, {n_found} ({100 * n_found / max(n_gold, 1):.1f}%) '
             'with a matching extracted claim (judge v1).', '',
             '- **On human claims:** the demo labelers applied to the human claims (qwen36_paper_prompts).',
             '- **End to end, matched:** labels of the extracted claim matched to each human claim, over '
             'the human claims that have a match.',
             '- **End to end, all:** the same over all human claims; an unmatched claim counts as wrong.', '',
             '| Field | On human claims (matched subset) | End to end, matched | End to end, all | n matched |',
             '|---|---|---|---|---|']
    six = dict(g=[], m=[], a=[])
    for f in FIELDS:
        g, n = acc(pairs[f]['gold'], True)
        m, _ = acc(pairs[f]['e2e'], True)
        a, _ = acc(pairs[f]['e2e'], False)
        if f not in ('aspect', 'stance'):
            six['g'].append(g), six['m'].append(m), six['a'].append(a)
        lines.append(f'| {NAMES[f]} | {g:.1f} | {m:.1f} | {a:.1f} | {n} |')
    lines.append(f"| **Six-axis mean** | {sum(six['g']) / 6:.1f} | {sum(six['m']) / 6:.1f} | "
                 f"{sum(six['a']) / 6:.1f} | |")
    text = '\n'.join(lines) + '\n'
    (ROOT / 'summary.md').write_text(text, encoding='utf-8')
    print(text)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--workers', type=int, default=1)
    r.add_argument('--axis-workers', type=int, default=2)
    r.add_argument('--extracted', required=True, help='folder with claims/<id>.json and judge/<id>.json')
    s = sub.add_parser('score')
    s.add_argument('--extracted', required=True)
    args = ap.parse_args()
    {'run': run, 'score': score}[args.cmd](args)


if __name__ == '__main__':
    main()
