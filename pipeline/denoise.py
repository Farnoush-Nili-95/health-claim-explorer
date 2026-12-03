"""Orthographic denoising (paper Appendix 10.6), the same code (v1.1.0) as
our data-collection pipeline, so a live video is cleaned exactly like the collection: ~3,000-character chunks,
local Qwen with thinking off, and a chunk keeps its raw text when the output differs too much
from it (similarity < 0.90) or is cut off. Output: timestamped sentences."""
import difflib
import re
from string import Template

from .common import PROMPTS, Truncated, ask_json, read_json

TEMPLATE = (PROMPTS / 'denoise.txt').read_text(encoding='utf-8')
TOPICS = read_json(PROMPTS / 'denoise_topics.json')
SYSTEM = 'Return only a valid JSON object.'
SCHEMA = {'type': 'object', 'additionalProperties': False,
          'properties': {'denoised_transcript': {'type': 'string'}},
          'required': ['denoised_transcript']}
ABBREVIATIONS = {'dr.', 'mr.', 'mrs.', 'ms.', 'st.', 'vs.', 'v.', 'e.g.', 'i.e.', 'approx.',
                 'no.', 'u.s.', 'jr.', 'sr.', 'prof.', 'inc.', 'co.', 'mt.', 'fig.', 'al.'}
CLOSERS = '"\'”’)]'
OPENERS = '"\'“‘(['


def timed_words(segments):
    words = []
    for segment in segments:
        text = (segment.get('text') or '').strip()
        start = float(segment['start'])
        end = max(float(segment['end']), start)
        size = max(len(text), 1)
        for m in re.finditer(r'\S+', text):
            words.append(dict(word=m.group(), start=start + (end - start) * m.start() / size,
                              end=start + (end - start) * m.end() / size))
    return words


def chunk_ranges(segments, size):
    ranges, first, position, length = [], 0, 0, 0
    for segment in segments:
        tokens = (segment.get('text') or '').split()
        if not tokens:
            continue
        seg_length = sum(len(t) + 1 for t in tokens)
        if position > first and length + seg_length > size:
            ranges.append((first, position))
            first, length = position, 0
        position += len(tokens)
        length += seg_length
        if length >= size // 2 and re.search(r'[.!?][' + re.escape(CLOSERS) + r']*$', tokens[-1]):
            ranges.append((first, position))
            first, length = position, 0
    if position > first:
        ranges.append((first, position))
    return ranges


def norm(token):
    return re.sub(r'[^\w]', '', token.lower())


def text_similarity(raw, denoised):
    a = ' '.join(filter(None, map(norm, raw)))
    b = ' '.join(filter(None, map(norm, denoised)))
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def align(raw, denoised):
    a, b = [norm(t) for t in raw], [norm(t) for t in denoised]
    mapping = [0] * len(b)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        for j in range(j1, j2):
            if tag == 'equal':
                i = i1 + (j - j1)
            elif tag == 'replace':
                i = i1 + (j - j1) * (i2 - i1) // (j2 - j1)
            else:
                i = i1 - 1
            mapping[j] = min(max(i, 0), len(a) - 1)
    return mapping


def sentence_spans(tokens):
    spans, start = [], 0
    for k, token in enumerate(tokens):
        last = k == len(tokens) - 1
        core = token.rstrip(CLOSERS)
        ends = (bool(re.search(r'[.!?]$', core)) and core.lower() not in ABBREVIATIONS
                and not re.fullmatch(r'[A-Z]\.', core))
        if ends and not last:
            following = tokens[k + 1].lstrip(OPENERS)
            ends = bool(following) and not following[0].islower()
        if ends or last:
            spans.append((start, k + 1))
            start = k + 1
    return spans


def denoise(c, topic, segments, progress=None):
    """Whisper segments -> dict(sentences=[{index,text,start,end}], chunks=[...], status)."""
    words = timed_words(segments)
    if not words:
        raise ValueError('The transcript has no words.')
    ranges = chunk_ranges(segments, c['denoise_chunk_characters'])
    info = TOPICS[topic]
    chunks, sentences = [], []
    for index, (w0, w1) in enumerate(ranges):
        raw_tokens = [w['word'] for w in words[w0:w1]]
        raw_text = ' '.join(raw_tokens)
        part = (f'This is part {index + 1} of {len(ranges)} of one video transcript; '
                'edit only this part.') if len(ranges) > 1 else ''
        prompt = Template(TEMPLATE).substitute(TOPIC=info['name'], KEYWORDS=', '.join(info['keywords']),
                                               PART_NOTE=part, TRANSCRIPT=raw_text)
        try:
            value, _ = ask_json(c, prompt, c['denoise_max_tokens'], schema=SCHEMA, system=SYSTEM,
                                name='denoised')
            output = str(value.get('denoised_transcript') or '').strip() or None
        except Truncated:
            output = None
        if output is None:
            similarity, accepted, tokens = None, False, raw_tokens
        else:
            out_tokens = output.split()
            similarity = text_similarity(raw_tokens, out_tokens)
            accepted = similarity >= c['denoise_min_similarity']
            tokens = out_tokens if accepted else raw_tokens
        chunks.append(dict(index=index, used='denoised' if accepted else 'raw',
                           similarity=None if similarity is None else round(similarity, 4)))
        mapping = align(raw_tokens, tokens)
        for s0, s1 in sentence_spans(tokens):
            first, last = words[w0 + mapping[s0]], words[w0 + mapping[s1 - 1]]
            sentences.append(dict(index=len(sentences), text=' '.join(tokens[s0:s1]),
                                  start=round(first['start'], 2),
                                  end=round(max(last['end'], first['start']), 2)))
        if progress:
            progress(index + 1, len(ranges))
    return dict(sentences=sentences, chunks=chunks,
                status='ok' if all(ch['used'] == 'denoised' for ch in chunks) else 'partial')
