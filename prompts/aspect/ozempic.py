

TOPIC = "GLP-1 Agonists (e.g., Ozempic, Wegovy, Mounjaro) focused on Ozempic."


VALID_ASPECTS = [
    "Weight Loss Effectiveness",
    "Medical Health Benefits (Non-Weight)",
    "Appetite & Satiety (Subjective Mechanism)",
    "Gastrointestinal & Acute Side Effects",
    "Mental & Emotional Impact",
    "Aesthetic & Physical Transformation",
    "Financial & Insurance",
    "Logistics & Supply Chain",
    "Medical Regimen & Dosing",
    "Dietary & Lifestyle Changes",
    "Long-term Safety & Risks",
    "Social Stigma & Perception",
    "Product Comparisons & Alternatives",
]

VALID_STANCES = ["Positive", "Negative", "Neutral"]



# --- 3. The Comprehensive CoT Batch Prompt ---
PROMPT_TEMPLATE_CoT = """
You are a senior health communication researcher. Analyze the following list of "Target Claims" about Topic of Interest.
Topic of Interest: {TOPIC}

### TAXONOMY: 13 MASTER ASPECTS
1. **Weight Loss Effectiveness**: Measurable success/failure regarding body weight. (Keywords: lbs/kg lost, speed, plateauing, maintenance, rebound).
2. **Medical Health Benefits (Non-Weight)**: Clinical improvements independent of the scale. (Keywords: A1C, diabetes reversal, blood pressure, PCOS, inflammation, addiction recovery).
3. **Appetite & Satiety (Subjective Mechanism)**: Internal feelings of hunger and "food noise." (Keywords: Not hungry, feeling full fast, forgetting to eat, loss of cravings).
4. **Gastrointestinal & Acute Side Effects**: Immediate, common physical reactions. (Keywords: Nausea, vomiting, diarrhea, constipation, sulfur burps, stomach pain, fatigue).
5. **Mental & Emotional Impact**: Psychological shifts (Mood & Mindset). (Keywords: Anxiety, depression, anhedonia, confidence, mental clarity, brain fog).
6. **Aesthetic & Physical Transformation**: Visible changes to the body surface (External). (Keywords: Loose skin, "Ozempic face," hair loss, muscle gauntness, aged look).
7. **Financial & Insurance**: Economic barriers and costs. (Keywords: Price, insurance denials, prior authorizations, out-of-pocket, savings cards).
8. **Logistics & Supply Chain**: Friction of obtaining the physical product. (Keywords: Shortages, backorders, shipping delays, cold chain/ice packs, pen jamming).
9. **Medical Regimen & Dosing**: Technical protocol of taking the medication. (Keywords: Starting/stopping, frequency, dosage titration, injection site, adherence).
10. **Dietary & Lifestyle Changes**: Behavioral choices made to support the drug. (Keywords: Protein, water, exercise/gym, alcohol restriction, willpower, "clean eating").
11. **Long-term Safety & Risks**: Serious medical fears or permanent damage. (Keywords: Thyroid cancer, pancreatitis, gastroparesis/paralysis, tumors, pregnancy risks).
12. **Social Stigma & Perception**: Ethical and societal discourse. (Keywords: "Cheating," "taking the easy way out," judgment, fat phobia, body positivity, celebrity gossip).
13. **Product Comparisons & Alternatives**: Market landscape and consumer choice. (Keywords: Mounjaro vs. Wegovy vs. Ozempic, generic/compounded, "Nature's Ozempic").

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