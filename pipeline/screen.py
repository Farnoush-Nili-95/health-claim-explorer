"""Topic routing and the paper's screening (Appendix 10.4, as implemented in our
data-collection pipeline): usable text, English, on-topic.

The screening code below is the same as in that pipeline (v1.6.0), so the demo screens a live
video exactly as the collection was screened. Topic routing is new: a live video comes
without a topic, so one call picks the topic first (or says none).
"""
import html
import json
import re
from string import Template

from .common import PROMPTS, ask_json, read_json
from .taxonomy import TOPICS

SYSTEM = (PROMPTS / 'screening_system.txt').read_text(encoding='utf-8')
REVIEW = (PROMPTS / 'screening_review.txt').read_text(encoding='utf-8')
TOPIC_TEXT = read_json(PROMPTS / 'screening_topics.json')
DETECT = (PROMPTS / 'topic_detect.txt').read_text(encoding='utf-8')


def detect_topic(c, title, text):
    """(topic or None, reason)."""
    prompt = Template(DETECT).substitute(TITLE=html.unescape(title or ''), TRANSCRIPT=text[:4000])
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['topic', 'reason'],
              'properties': {'topic': {'type': 'string', 'enum': list(TOPICS) + ['none']},
                             'reason': {'type': 'string'}}}
    value, _ = ask_json(c, prompt, 300, schema=schema, system='Return only a valid JSON object.',
                        name='topic')
    topic = value.get('topic')
    return (topic if topic in TOPICS else None), str(value.get('reason', ''))


# ---------------------------------------------------------------- copied from extractor.py

def text_chunks(text, size, overlap):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(' ', start + size // 2, end)
            if boundary > start:
                end = boundary
        yield {'start_char': start, 'end_char': end, 'text': text[start:end]}
        if end == len(text):
            break
        start = end - overlap


def _quote_words(value):
    return ' '.join(re.sub(r'[^\w\s]', ' ', value.lower()).split())


def evidence_in_text(evidence, text):
    if evidence in text:
        return True
    passages = [p for p in (_quote_words(x) for x in re.split(r'\.\.\.|…', evidence)) if p]
    haystack = f' {_quote_words(text)} '
    return bool(passages) and all(f' {p} ' in haystack for p in passages)


def validate_answer(answer, text):
    expected = {'has_usable_text', 'is_english', 'is_relevant', 'reason', 'evidence'}
    if not isinstance(answer, dict) or set(answer) != expected:
        raise ValueError('Invalid LLM JSON keys')
    for k in ('has_usable_text', 'is_english', 'is_relevant'):
        if answer[k] not in ('yes', 'no', 'uncertain'):
            raise ValueError(f'Invalid tri-state field: {k}')
    if not isinstance(answer['reason'], str) or not isinstance(answer['evidence'], str):
        raise ValueError('Reason and evidence must be strings')
    if answer['is_relevant'] == 'yes' and (not answer['evidence'].strip()
                                            or not evidence_in_text(answer['evidence'], text)):
        raise ValueError('Relevance evidence is not a transcript quote')
    return answer


def aggregate(answers):
    if not answers:
        return 'no_usable_transcript', 'Full transcription contains no linguistic text.'
    if all(a['has_usable_text'] == 'no' for a in answers):
        return 'no_usable_transcript', 'All transcript chunks were judged unusable.'
    usable = [a for a in answers if a['has_usable_text'] != 'no']
    if any(a['has_usable_text'] == 'uncertain' for a in usable):
        return 'needs_review', 'Uncertain transcript usability.'
    languages = {a['is_english'] for a in usable}
    if languages == {'no'}:
        return 'rejected_non_english', 'All usable chunks were judged predominantly non-English.'
    if languages != {'yes'}:
        return 'needs_review', 'Mixed or uncertain text language across chunks.'
    if any(a['is_relevant'] == 'yes' for a in usable):
        return 'kept', 'At least one usable English chunk contains substantive topic discussion.'
    if all(a['is_relevant'] == 'no' for a in usable):
        return 'rejected_off_topic', 'Every usable chunk was checked; none discusses the topic.'
    return 'needs_review', 'Topic relevance remains uncertain.'

# ----------------------------------------------------------------


def screen(c, topic, title, text, language):
    """(status, reason, answers). status 'kept' means the video goes on."""
    if not any(ch.isalnum() for ch in text):
        return 'no_usable_transcript', 'The transcription produced no text.', []
    if c['required_language'] and language and language != c['required_language']:
        return 'rejected_non_english', f'Whisper detected the language "{language}".', []
    parts = list(text_chunks(text, c['screening_chunk_characters'], c['screening_chunk_overlap']))
    answers = []
    for index, part in enumerate(parts):
        inp = dict(title=html.unescape(title or ''), transcript=part['text'],
                   chunk_index=index + 1, total_chunks=len(parts))
        prompt = Template(REVIEW).substitute(TOPIC=TOPIC_TEXT[topic],
                                             INPUT_JSON=json.dumps(inp, ensure_ascii=False))
        answer, _ = ask_json(c, prompt, c['screening_max_tokens'], system=SYSTEM,
                             validate=lambda a, t=part['text']: validate_answer(a, t))
        answers.append(answer)
    status, reason = aggregate(answers)
    return status, reason, answers
