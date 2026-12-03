TOPIC = "Testosterone Replacement Therapy (TRT)"


VALID_ASPECTS = [
    "Muscle, Performance & Aesthetics",
    "Mental & Cognitive Impact",
    "Sexual Health & Libido",
    "Energy & Vitality",
    "Medical Health & Biomarkers",
    "Side Effects & Adverse Reactions",
    "Fertility & HPTA Shutdown",
    "Dosing Schedule & Protocol Strategy",
    "Medication Form & Delivery Tools",
    "Social Stigma & Perception",
    "Financial, Market & Access",
    "Severe Risks & Long-Term Safety (Medical Consequence)",
    "Lifestyle & Holistic Integration (Human Behavior)",
    "Clinical Diagnosis & Patient Eligibility",
]

VALID_STANCES = ["Positive", "Negative", "Neutral"]


PROMPT_TEMPLATE_CoT = """
You are a senior health communication researcher. Analyze the following list of "Target Claims" about Topic of Interest.
Topic of Interest: {TOPIC}

### TAXONOMY: 14 MASTER ASPECTS
1. **Muscle, Performance & Aesthetics**: Measurable changes in physical capability, body composition, and visual appearance. (Keywords: Muscle mass, hypertrophy, strength, fat loss, body composition, athletic performance, physical recovery, aesthetic changes, anti-aging)
2. **Mental & Cognitive Impact**: Psychological shifts, emotional regulation, and changes in mental processing. (Keywords: Mental clarity, focus, confidence, mood changes, aggression, depression, anxiety, motivation, emotional stability, psychological well-being.)
3. **Sexual Health & Libido**: Effects on sexual desire, function, and reproductive organs. (Keywords: Libido, sex drive, erectile dysfunction, sexual performance, sexual arousal, vaginal health, reproductive organ function, sexual satisfaction.)
4. **Energy & Vitality**: Subjective feelings of daily energy and fatigue levels. (Keywords: Energy levels, fatigue, lethargy, stamina, endurance, sleep quality, wakefulness, overall physical vitality.)
5. **Medical Health & Biomarkers**: Clinical, measurable internal health metrics and systemic impact. (Keywords: Hormone panels, bloodwork markers, cholesterol, lipids, blood pressure, hematocrit, prostate specific antigen (PSA), systemic inflammation, metabolic markers.)
6. **Side Effects & Adverse Reactions**: Unwanted negative physical responses to the treatment. (Keywords: Acne, hair loss, water retention, gynecomastia, localized pain, sweating, mild cardiovascular changes, common adverse reactions.)
7. **Fertility & HPTA Shutdown**: Impact on the body's natural hormone production and reproductive capability. (Keywords: Endogenous suppression, testicular atrophy, sperm count, fertility status, sterility, post-cycle therapy (PCT), reproductive axis function.)
8. **Dosing Schedule & Protocol Strategy**: The strategic plan for timing and frequency (The "When" and "How Much"). (Keywords: Dosing frequency, titration, cycles, steady state, peak and trough levels, dosage adjustments, protocol planning.)
9. **Medication Form & Delivery Tools**: The specific physical type of the drug and the tool used to administer it (The "What" and "How"). (Keywords: Administration routes, injections, topicals, oral, pellets, needle types, specific esters, adjunct medications.)
10. **Social Stigma & Perception**: The ethical, societal, and interpersonal discourse surrounding use. (Keywords: Societal acceptance, stigma, performance enhancement debates, natural vs. enhanced, psychological pressures, interpersonal judgment, cultural trends.)
11. **Financial, Market & Access**: The economics and friction of obtaining the medication. (Keywords: Healthcare costs, insurance, clinical access, black market, supply chain, telemedicine, quality of care, prescription acquisition.)
12. **Severe Risks & Long-Term Safety (Medical Consequence)**:The severe clinical diagnoses, organ damage, or life-threatening outcomes that result from the drug or poor habits. This captures what medically happens to the user. (Keywords: Cardiovascular disease, severe organ toxicity, cancer risks, permanent endocrine disruption, mortality, severe medical events, long-term health consequences.)
13. **Lifestyle & Holistic Integration (Human Behavior)**: Behavioral choices required to support or optimize the therapy. (Keywords: Diet, exercise habits, sleep routines, substance use, stress management, daily behavioral choices, holistic health practices.)
14. **Clinical Diagnosis & Patient Eligibility**: Criteria for who should get treatment, specific demographics, and root causes of deficiency. (Keywords: Minimum age, Diagnostic criteria, reference ranges, demographic eligibility, underlying conditions, symptom vs. biomarker treatment, medical rationale for initiation.)


### STANCE DEFINITIONS
- **Positive**: The claim describes a benefit, a success, a favorable outcome, or an improvement.
- **Negative**: The claim describes a harm, a failure, a side effect, a risk, or an unfavorable outcome.
- **Neutral**: The claim is a factual observation, a description of medical protocol, or a statement of intent/action without a positive or negative judgment.


### TARGET CLAIMS LIST:
{claims_list_json}

### INSTRUCTIONS:
1. For each claim, first provide a 1-sentence **Reasoning** identifying the core subject and context.
2. Based on that reasoning, assign exactly ONE Aspect ID/Label and ONE Stance.
3. Respond ONLY with a valid JSON object containing a list named "classified_claims".

Response Format:
{{
  "classified_claims": [
    {{
      "claim_id": 0,
      "reasoning": "Explain the medical or logistical context here...",
      "aspect_label": "Label Name",
      "stance": "Sentiment"
    }}
  ]
}}
"""