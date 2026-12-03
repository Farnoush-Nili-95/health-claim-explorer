"""Atomic claims with Dense X propositions (Chen et al.), adapted to speech.

Settings chosen by tuning on held-out transcripts:
prompt P2 (prompts/densex.txt), windows of up to 80 sentences, 5 earlier sentences as context,
no check-and-repair step, thinking off. Each claim cites the sentence numbers it came from,
which give its source text and its start/end time in the video.
"""
import html
import json
import math
import re
from string import Template

from .common import PROMPTS, Truncated, ask_json, digest

TEMPLATE = (PROMPTS / 'densex.txt').read_text(encoding='utf-8')
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['propositions'],
          'properties': {'propositions': {'type': 'array', 'items': {
              'type': 'object', 'additionalProperties': False, 'required': ['sentences', 'text'],
              'properties': {'sentences': {'type': 'array', 'items': {'type': 'integer'}},
                             'text': {'type': 'string'}}}}}}


def prompt_hash():
    return digest(TEMPLATE)


def windows(n, size):
    """Split n sentences into nearly equal consecutive windows of at most `size`."""
    if n == 0:
        return []
    k = math.ceil(n / size)
    bounds = [round(i * n / k) for i in range(k + 1)]
    return list(zip(bounds, bounds[1:]))


def build_passage(title, texts, first, last, context):
    """Dense X input ("Title: ... Section: ... Content: ..."), with numbered Content sentences."""
    title = re.sub(r'\s+', ' ', html.unescape(title or '')).strip()
    parts = [f'Title: {title}. Section: .']
    earlier = texts[max(0, first - context):first]
    if earlier:
        parts.append('Earlier sentences: ' + ' '.join(earlier))
    parts.append('Content: ' + ' '.join(f'[{i + 1}] {t}' for i, t in enumerate(texts[first:last])))
    return ' '.join(parts)


def parse_propositions(value, n):
    items = value['propositions']
    if not isinstance(items, list):
        raise ValueError('propositions is not a list')
    out = []
    for item in items:
        text = re.sub(r'\s+', ' ', str(item.get('text', ''))).strip()
        numbers = sorted({x for x in item.get('sentences') or []
                          if isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= n})
        if text and numbers:  # claims citing no sentence of this window are dropped
            out.append((numbers, text))
    return out


def extract_claims(c, title, sentences, progress=None):
    """sentences: [{text, start, end}] -> claims [{index, claim, sentences, source_statement,
    start_time, end_time}] in transcript order."""
    texts = [s['text'] for s in sentences]
    found = []

    def window(first, last):
        prompt = Template(TEMPLATE).substitute(
            PASSAGE=build_passage(title, texts, first, last, c['densex_context_sentences']))
        try:
            props, _ = ask_json(c, prompt, c['densex_max_tokens'], schema=SCHEMA,
                                validate=lambda v: parse_propositions(v, last - first),
                                name='propositions')
        except Truncated:
            if last - first < 4:
                raise RuntimeError(f'Output cut off even for sentences {first}-{last - 1}.')
            middle = (first + last) // 2
            window(first, middle)
            window(middle, last)
            return
        found.extend(([first + n - 1 for n in numbers], text) for numbers, text in props)
        if progress:
            progress([(sentences[i[0]].get('start'), t) for i, t in sorted(found, key=lambda x: x[0][0])])

    for first, last in windows(len(texts), c['densex_window_sentences']):
        window(first, last)
    found.sort(key=lambda x: (x[0][0], x[0][-1]))  # stable: keeps the model's order within a sentence
    claims = []
    for indices, text in found:
        a, b = sentences[indices[0]], sentences[indices[-1]]
        claims.append(dict(index=len(claims), claim=text, sentences=indices,
                           source_statement=' '.join(texts[i] for i in indices),
                           start_time=a.get('start'), end_time=b.get('end')))
    return claims
