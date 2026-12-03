"""Topics, aspects, stance and the six pragmatic axes (paper Tables 10 and 18).

Labels are stored in the canonical spelling of Table 10. The prompts and the benchmark use
slightly different spellings ("Factual (Clinical / Biological)", "Non_logical", "None"),
so every label goes through normalize_axis()/normalize_aspect() first.
"""
import importlib.util
import re

from .common import PROMPTS

TOPICS = ('Ozempic', 'TRT', 'Collagen', 'Fasting')
TOPIC_NAMES = {
    'Ozempic': 'Ozempic & GLP-1 drugs',
    'TRT': 'Testosterone replacement therapy (TRT)',
    'Collagen': 'Collagen supplements',
    'Fasting': 'Intermittent fasting',
}
TOPIC_SHORT = {'Ozempic': 'Ozempic', 'TRT': 'TRT', 'Collagen': 'Collagen', 'Fasting': 'Fasting'}
STANCES = ('Positive', 'Negative', 'Neutral')

# key, output key in the six-axis prompt, display name, [(canonical label, code, prompt spelling)]
AXES = [
    ('logical', 'Logical', 'Logical relationship', [
        ('Causal', 'Cau', 'Causal'),
        ('Correlational', 'Cor', 'Correlational'),
        ('Comparative', 'Cmp', 'Comparative'),
        ('Conditional', 'Con', 'Conditional'),
        ('None_Logical', 'Non', 'None_logical')]),
    ('verifiability', 'Verifiability', 'Verifiability & intent', [
        ('Factual (Clinical/Biological)', 'FaC', 'Factual (Clinical / Biological)'),
        ('Factual (Logistical/Contextual)', 'FaL', 'Factual (Logistical / Contextual)'),
        ('Value (Subjective)', 'Val', 'Value (Subjective)'),
        ('Policy (Prescriptive)', 'Pol', 'Policy (Prescriptive)'),
        ('Speculative/Rumor', 'Spe', 'Speculative / Rumor')]),
    ('evidence', 'Evidence Basis', 'Evidence basis', [
        ('Scientific (Statistical)', 'SSt', 'Scientific (Statistical)'),
        ('Scientific (Expert/Authority)', 'SEx', 'Scientific (Expert / Authority)'),
        ('Scientific (General/Vague)', 'SGe', 'Scientific (General / Vague)'),
        ('External Reference (Media/Cultural)', 'Ext', 'External Reference (Media / Cultural)'),
        ('Anecdotal/Personal', 'Ane', 'Anecdotal / Personal'),
        ('Visual/Observable', 'Vis', 'Visual / Observable'),
        ('General Knowledge/Common Sense', 'Gen', 'General Knowledge/Common Sense'),
        ('Commercial', 'Com', 'Commercial')]),
    ('certainty', 'Certainty', 'Certainty', [
        ('Absolute/Imperative', 'Abs', 'Absolute/Imperative'),
        ('Hedged (Probabilistic)', 'Hed', 'Hedged (Probabilistic)'),
        ('Attributed/Distanced', 'Att', 'Attributed / Distanced')]),
    ('temporality', 'Temporality', 'Temporality', [
        ('Current/Past', 'Cur', 'Current/Past'),
        ('Counterfactual', 'Cfx', 'Counterfactual'),
        ('Future/Predictive', 'Fut', 'Future/Predictive'),
        ('Sequential', 'Seq', 'Sequential'),
        ('Timeless', 'Tml', 'Timeless')]),
    ('focus', 'Claim Focus', 'Claim focus', [
        ('Explanatory/Argumentative', 'Exp', 'Explanatory / Argumentative'),
        ('Descriptive/Definitional', 'Des', 'Descriptive / Definitional'),
        ('Narrative/Sequential', 'Nar', 'Narrative/Sequential'),
        ('Evaluative', 'Eva', 'Evaluative'),
        ('Promotional/Commercial', 'Pro', 'Promotional / Commercial')]),
]
AXIS_KEYS = [a[0] for a in AXES]


def _key(text):
    return re.sub(r'[^a-z]', '', str(text).lower())


_AXIS_LOOKUP = {}
for _axis, _out, _name, _labels in AXES:
    table = {}
    for canonical, code, spelled in _labels:
        table[_key(canonical)] = canonical
        table[_key(spelled)] = canonical
        table[_key(code)] = canonical
    if _axis == 'logical':
        for alias in ('None', 'Non_logical', 'Nonlogical', 'No logical'):
            table[_key(alias)] = 'None_Logical'
    _AXIS_LOOKUP[_axis] = table

CODES = {axis: {canonical: code for canonical, code, _ in labels} for axis, _, _, labels in AXES}


def normalize_axis(axis, value):
    """Canonical label, or None when the value is missing or unknown."""
    if value is None:
        return None
    return _AXIS_LOOKUP[axis].get(_key(value))


def axis_schema():
    """JSON schema that limits each axis to the labels the prompt lists."""
    props = {out: {'type': 'string', 'enum': [spelled for _, _, spelled in labels]}
             for _, out, _, labels in AXES}
    return {'type': 'object', 'additionalProperties': False,
            'properties': props, 'required': list(props)}


# Aspect labels: the prompts' spelling is stored; the display drops the long qualifiers
# the paper also drops in Table 18 (it keeps "(Non-Weight)").
ASPECT_DISPLAY = {
    'Severe Risks & Long-Term Safety (Medical Consequence)': 'Severe Risks & Long-Term Safety',
    'Lifestyle & Holistic Integration (Human Behavior)': 'Lifestyle & Holistic Integration',
    'Appetite & Satiety (Subjective Mechanism)': 'Appetite & Satiety',
}


def aspect_display(label):
    return ASPECT_DISPLAY.get(label, label)


_MODULES = {}


def aspect_module(topic):
    """The team's aspect/stance prompt file for a topic (prompts/aspect/<topic>.py)."""
    if topic not in _MODULES:
        path = PROMPTS / 'aspect' / f'{topic.lower()}.py'
        spec = importlib.util.spec_from_file_location(f'aspect_{topic.lower()}', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULES[topic] = module
    return _MODULES[topic]


def aspects(topic):
    return list(aspect_module(topic).VALID_ASPECTS)


def normalize_aspect(topic, value):
    if value is None:
        return None
    table = {_key(a): a for a in aspects(topic)}
    for raw, shown in ASPECT_DISPLAY.items():
        if raw in table.values():
            table[_key(shown)] = raw
    return table.get(_key(value))


def normalize_stance(value):
    return {_key(s): s for s in STANCES}.get(_key(value)) if value is not None else None
