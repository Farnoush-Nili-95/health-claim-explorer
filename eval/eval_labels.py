"""Score the demo's labelers against the 60 human-labeled benchmark videos.

The benchmark's own atomic claims are labeled (as in the paper, Section 6): aspect + stance
with Prompt 1 in batches of 8, the six axes with Prompt 2 and +-2 claims of context. Results
are cached per video, so an interrupted run resumes.

    python -m eval.eval_labels run  [--name NAME] [--workers 2] [--topics TRT ...]
                                    [--trt-wording modified|original]
    python -m eval.eval_labels score [--name NAME]

Run from the repository root. The benchmark files go in benchmark/ (not included).
"""
import argparse
import io
import json
import sys
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from pipeline.common import BACKGROUND, ROOT, log, now, read_json, save_json, load_config, Timer
from pipeline.label import label_aspects, label_axes, prompt_hashes
from pipeline.taxonomy import AXES, TOPICS, normalize_aspect, normalize_axis, normalize_stance

BENCH = ROOT / 'benchmark'
OUT = ROOT / 'eval' / 'results'
GT_AXES = {'logical': 'Logical', 'verifiability': 'Verifiability', 'evidence': 'Evidence Basis',
           'certainty': 'Certainty', 'temporality': 'Temporality', 'focus': 'Claim Focus'}


# TRT's benchmark file has the claims rewritten "to be similar to actual sentences" (for the
# claim-extraction experiments); the labels were given to the original wording, which is in
# GT_Claims_TRT_original_wording.zip (a copy of Category_Experiments/GT_Claims_TRT_splitted_empty
# .zip, the input of the paper's TRT labeling runs). Rows align one to one (same source
# statements). One video, Ypa-v94QTPk, has no original wording there.
TRT_ORIGINAL = 'TRT/GT_Claims_TRT_original_wording.zip'


def original_trt_claims():
    """{video_id: [original claim text or None, per row]}"""
    z = zipfile.ZipFile(BENCH / TRT_ORIGINAL)
    out = {}
    for name in z.namelist():
        if '__MACOSX' in name or not name.endswith('_CLAIMS.csv'):
            continue
        df = pd.read_csv(io.BytesIO(z.read(name)), encoding='utf-8', encoding_errors='replace')
        df.columns = df.columns.str.strip()
        out[Path(name).name.split('_CLAIMS')[0]] = (
            [c.strip() if isinstance(c, str) and c.strip() else None for c in df['claim']],
            [str(x).strip() for x in df['source_statement']])
    return out


def load_benchmark(trt_wording='modified'):
    """{topic: {video_id: [gold claim dicts in order]}}. trt_wording='original' labels TRT's
    original claim texts and leaves out the video that has none."""
    originals = original_trt_claims() if trt_wording == 'original' else {}
    zips = {'Collagen': 'Collagen/Collagen_GT.zip', 'Fasting': 'Fasting/Fasting_GT.zip',
            'Ozempic': 'Ozempic/Ozempic_GT.zip',
            'TRT': 'TRT/New GT_claims modified to be similar to actual sentences.zip'}
    out = {}
    for topic, rel in zips.items():
        z = zipfile.ZipFile(BENCH / rel)
        videos = {}
        for name in sorted(z.namelist()):
            if '_AGREED' not in name or name.endswith('/'):
                continue
            raw = z.read(name)
            df = pd.read_excel(io.BytesIO(raw)) if name.endswith('.xlsx') else \
                pd.read_csv(io.BytesIO(raw), encoding='utf-8', encoding_errors='replace')
            df.columns = df.columns.str.strip()
            vid = Path(name).name.split('_AGREED')[0]
            original = originals.get(vid) if topic == 'TRT' and trt_wording == 'original' else None
            if topic == 'TRT' and trt_wording == 'original':
                texts, sources = original or ([], [])
                if not any(texts) or len(texts) != len(df):
                    continue  # no original wording for this video
                assert sources == [str(x).strip() for x in df['source_statement']], vid
            rows = []
            for i, (_, r) in enumerate(df.iterrows()):
                claim = r.get('claim')
                if not isinstance(claim, str) or not claim.strip():
                    continue
                if original:
                    if not original[0][i]:
                        continue
                    claim = original[0][i]
                gold = dict(aspect=normalize_aspect(topic, r.get('Aspect')) if isinstance(r.get('Aspect'), str) else None,
                            aspect_raw=r.get('Aspect') if isinstance(r.get('Aspect'), str) else None,
                            stance=normalize_stance(r.get('Stance')) if isinstance(r.get('Stance'), str) else None)
                for key, col in GT_AXES.items():
                    v = r.get(col)
                    gold[key] = normalize_axis(key, v) if isinstance(v, str) else None
                rows.append(dict(claim=claim.strip(), gold=gold))
            videos[vid] = rows
        out[topic] = videos
    return out


def run(args):
    BACKGROUND.set()  # visitors' live analyses go first (pipeline.common.yield_to_live)
    c = load_config()
    bench = load_benchmark(args.trt_wording)
    root = OUT / args.name
    save_json(root / 'run.json', dict(started_at=now(), config=c, prompts=prompt_hashes(),
                                      note='Benchmark claims labeled with the demo labelers.'))
    jobs = [(t, v, rows) for t in args.topics for v, rows in bench[t].items()]
    log(f'{len(jobs)} videos, {sum(len(r) for _, _, r in jobs)} claims -> {root}')

    def one(job):
        topic, vid, rows = job
        path = root / topic / f'{vid}.json'
        if path.exists():
            return
        timer = Timer()
        claims = [dict(claim=r['claim']) for r in rows]
        label_aspects(load_config(), topic, claims)
        label_axes(load_config(), topic, claims, workers=args.axis_workers)
        for claim, r in zip(claims, rows):
            claim['gold'] = r['gold']
        save_json(path, dict(topic=topic, video_id=vid, seconds=timer.seconds(), claims=claims))
        log(f'{topic} {vid}: {len(claims)} claims in {timer.seconds()} s')

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for _ in pool.map(one, jobs):
            pass
    log('done')


def kappa(pairs):
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def score(args):
    root = OUT / args.name
    files = sorted(root.glob('*/*.json'))
    by_topic = {}
    for f in files:
        d = read_json(f)
        by_topic.setdefault(d['topic'], []).extend(d['claims'])
    fields = ['aspect', 'stance'] + [a[0] for a in AXES]
    names = {'aspect': 'Aspect', 'stance': 'Stance', **{a[0]: a[2] for a in AXES}}
    lines = [f'# Labeler scores on the benchmark ({args.name})', '',
             'Accuracy % / Cohen\'s kappa against the human labels. Claims without a gold label '
             'for a field are left out of that field; failed calls count as wrong.', '']
    header = '| Field | ' + ' | '.join(f'{t} (n)' for t in TOPICS if t in by_topic) + ' | All |'
    lines += [header, '|' + '---|' * (header.count('|') - 1)]
    summary = {}
    for field in fields:
        cells, all_pairs = [], []
        for topic in TOPICS:
            if topic not in by_topic:
                continue
            pairs = [(x['gold'][field], x.get(field) or 'FAILED') for x in by_topic[topic]
                     if x['gold'].get(field)]
            all_pairs += pairs
            acc = 100 * sum(a == b for a, b in pairs) / len(pairs) if pairs else 0
            k = kappa(pairs)
            cells.append(f'{acc:.1f} / {k:.2f} ({len(pairs)})' if k is not None else f'{acc:.1f} ({len(pairs)})')
            summary.setdefault(topic, {})[field] = dict(acc=acc, kappa=k, n=len(pairs))
        acc = 100 * sum(a == b for a, b in all_pairs) / len(all_pairs)
        k = kappa(all_pairs)
        summary.setdefault('All', {})[field] = dict(acc=acc, kappa=k, n=len(all_pairs))
        lines.append(f'| {names[field]} | ' + ' | '.join(cells) + f' | {acc:.1f} / {k:.2f} ({len(all_pairs)}) |')
    axis_keys = [a[0] for a in AXES]
    for topic in list(summary):
        accs = [summary[topic][k]['acc'] for k in axis_keys]
        ks = [summary[topic][k]['kappa'] or 0 for k in axis_keys]
        summary[topic]['six_axis_mean'] = dict(acc=sum(accs) / 6, kappa=sum(ks) / 6)
    lines.append('| **Six-axis mean** | ' + ' | '.join(
        f"{summary[t]['six_axis_mean']['acc']:.1f} / {summary[t]['six_axis_mean']['kappa']:.2f}"
        for t in TOPICS if t in by_topic) + f" | {summary['All']['six_axis_mean']['acc']:.1f} / "
        f"{summary['All']['six_axis_mean']['kappa']:.2f} |")
    failed = sum(1 for cl in by_topic.values() for x in cl if x.get('label_error'))
    total = sum(len(cl) for cl in by_topic.values())
    lines += ['', f'{len(files)} videos, {total} claims, {failed} claims with a failed call.']
    text = '\n'.join(lines) + '\n'
    (root / 'summary.md').write_text(text, encoding='utf-8')
    save_json(root / 'summary.json', summary)
    print(text)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--name', default='qwen36_paper_prompts')
    r.add_argument('--workers', type=int, default=1)
    r.add_argument('--axis-workers', type=int, default=2)
    r.add_argument('--topics', nargs='+', default=list(TOPICS), choices=TOPICS)
    r.add_argument('--trt-wording', default='original', choices=['original', 'modified'])
    s = sub.add_parser('score')
    s.add_argument('--name', default='qwen36_paper_prompts')
    args = p.parse_args()
    run(args) if args.cmd == 'run' else score(args)


if __name__ == '__main__':
    sys.exit(main())
