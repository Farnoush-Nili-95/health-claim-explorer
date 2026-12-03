"""Labeling, as in the paper (Section 5.3, Appendix 10.9).

- Aspect + stance: Prompt 1, claims in chronological batches of 8, with the aspect
  definitions and keywords and a one-sentence reasoning per claim ("Batch + CoT", Table 7).
  The prompt text is the team's file prompts/aspect/<topic>.py.
- Six axes: Prompt 2 with the heuristic rules, one claim per call, with the 2 claims before
  and after it as context and no chain of thought ("Local +-2 + heuristics", Table 8).
  The prompt text is the team's TRT script (~/Category_Experiments/TRT_Categories_BaseLine.py),
  copied verbatim to prompts/six_axis.txt. Its few-shot examples are the TRT ones; they are
  used for every topic until per-topic examples exist.

Outputs are limited by a JSON schema to the labels each prompt lists, then normalized to
the canonical spelling of Table 10.
"""
import json
from concurrent.futures import ThreadPoolExecutor

from .common import PROMPTS, Truncated, ask_json, digest
from .taxonomy import (AXES, aspect_module, axis_schema, normalize_aspect, normalize_axis,
                       normalize_stance)

SYSTEM = 'Return only a valid JSON object.'
SIX_AXIS = (PROMPTS / 'six_axis.txt').read_text(encoding='utf-8')
# The TRT script's own topic line; the other topics use their aspect prompt's TOPIC.
SIX_AXIS_TOPIC = {'TRT': 'Testosterone Replacement Therapy (TRT), Anabolic Steroids, and '
                         'Hormone Optimization.'}


def prompt_hashes():
    files = {t: (PROMPTS / 'aspect' / f'{t.lower()}.py').read_text(encoding='utf-8')
             for t in ('Ozempic', 'TRT', 'Collagen', 'Fasting')}
    return dict(aspect=digest(files), six_axis=digest(SIX_AXIS))


# ---------------------------------------------------------------- aspect and stance

def _aspect_schema(module, n):
    item = {'type': 'object', 'additionalProperties': False,
            'required': ['claim_id', 'reasoning', 'aspect_label', 'stance'],
            'properties': {'claim_id': {'type': 'integer'},
                           'reasoning': {'type': 'string'},
                           'aspect_label': {'type': 'string', 'enum': list(module.VALID_ASPECTS)},
                           'stance': {'type': 'string', 'enum': list(module.VALID_STANCES)}}}
    return {'type': 'object', 'additionalProperties': False, 'required': ['classified_claims'],
            'properties': {'classified_claims': {'type': 'array', 'items': item,
                                                 'minItems': n, 'maxItems': n}}}


def _aspect_batch(c, topic, texts):
    module = aspect_module(topic)
    items = [{'claim_id': i, 'claim_text': t} for i, t in enumerate(texts)]
    prompt = module.PROMPT_TEMPLATE_CoT.format(
        TOPIC=module.TOPIC, claims_list_json=json.dumps(items, indent=2, ensure_ascii=False))

    def validate(value):
        out = {}
        for row in value['classified_claims']:
            i = row.get('claim_id')
            aspect = normalize_aspect(topic, row.get('aspect_label'))
            stance = normalize_stance(row.get('stance'))
            if not isinstance(i, int) or not 0 <= i < len(texts) or i in out or not aspect or not stance:
                raise ValueError(f'Invalid classified claim: {row!r}'[:200])
            out[i] = dict(aspect=aspect, stance=stance, aspect_reasoning=str(row.get('reasoning', '')))
        if len(out) != len(texts):
            raise ValueError('Not every claim was classified.')
        return [out[i] for i in range(len(texts))]

    try:
        result, _ = ask_json(c, prompt, c['aspect_max_tokens'], schema=_aspect_schema(module, len(texts)),
                             system=SYSTEM, validate=validate, name='classified_claims')
        return result
    except Truncated:
        if len(texts) == 1:
            raise
        half = len(texts) // 2
        return _aspect_batch(c, topic, texts[:half]) + _aspect_batch(c, topic, texts[half:])


def label_aspects(c, topic, claims, workers=1, progress=None):
    """Adds aspect, stance and aspect_reasoning to each claim dict (in place)."""
    size = c['aspect_batch_size']
    batches = [claims[i:i + size] for i in range(0, len(claims), size)]

    def run(batch):
        try:
            labels = _aspect_batch(c, topic, [x['claim'] for x in batch])
        except Exception as exc:  # keep the video; mark the claims
            labels = [dict(aspect=None, stance=None, aspect_reasoning='',
                           label_error=f'aspect: {type(exc).__name__}: {str(exc)[:200]}')] * len(batch)
        for claim, label in zip(batch, labels):
            claim.update(label)
        if progress:
            progress(len(batch))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(run, batches))
    return claims


# ---------------------------------------------------------------- six axes

def _context(texts, index, width):
    target = texts[index]
    around = texts[max(0, index - width):index] + texts[index + 1:index + 1 + width]
    lines = [f'- {t}' for t in around if t != target]
    return '\n'.join(lines) if lines else 'No surrounding claims available.'


def _axes_one(c, topic, texts, index):
    prompt = SIX_AXIS.format(
        TOPIC=SIX_AXIS_TOPIC.get(topic, aspect_module(topic).TOPIC),
        surrounding_context=_context(texts, index, c['axes_context_claims']),
        target_claim=texts[index])

    def validate(value):
        out = {}
        for key, field, _, _ in AXES:
            label = normalize_axis(key, value.get(field))
            if not label:
                raise ValueError(f'Invalid {field}: {value.get(field)!r}')
            out[key] = label
        return out

    result, _ = ask_json(c, prompt, c['axes_max_tokens'], schema=axis_schema(),
                         validate=validate, name='six_axes')
    return result


def label_axes(c, topic, claims, workers=1, progress=None):
    """Adds the six axis labels to each claim dict (in place)."""
    texts = [x['claim'] for x in claims]

    def run(index):
        try:
            claims[index].update(_axes_one(c, topic, texts, index))
        except Exception as exc:
            claims[index].update({k: None for k in [a[0] for a in AXES]})
            previous = claims[index].get('label_error')
            message = f'axes: {type(exc).__name__}: {str(exc)[:200]}'
            claims[index]['label_error'] = f'{previous}; {message}' if previous else message
        if progress:
            progress(1)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(run, range(len(claims))))
    return claims
